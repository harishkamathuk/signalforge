"""Provider-independent immutable local storage for canonical historical datasets.

Legacy fixture/small-sample datasets retain the existing canonical JSON representation.
Year-scale datasets use a provider-neutral Parquet representation behind the same save/load
boundary. Neither representation contacts a provider.
"""
from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Mapping
from dataclasses import fields
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

try:
    import pyarrow as pa  # type: ignore[import-untyped]
    import pyarrow.parquet as pq  # type: ignore[import-untyped]
except ModuleNotFoundError:
    pa = None
    pq = None

from signalforge.domain.ids import DatasetId
from signalforge.research.historical_bars import (
    HistoricalBar,
    HistoricalBarDataset,
    parse_historical_bar_fixture_json,
    parse_historical_bar_storage_payload,
)

_PARQUET_MIN_ROWS = 100_000
_PARQUET_REPRESENTATION = "historical-bars-parquet-v1"
_PARQUET_SCHEMA_VERSION = "historical-bars-schema-v1"
_LEGACY_ADMISSION_VERSION = "historical-legacy-admission-v1"
ManifestAdmission = Callable[[Mapping[str, object]], None]


class HistoricalDatasetStoreError(ValueError):
    """A requested frozen dataset is unavailable or invalid."""


def _serialize(value: object) -> object:
    if isinstance(value, datetime | date):
        return value.isoformat()
    if hasattr(value, "value"):
        return str(value.value)
    if isinstance(value, tuple):
        return [_serialize(item) for item in value]
    return value


def historical_manifest_payload(dataset: HistoricalBarDataset) -> dict[str, object]:
    manifest = {
        field.name: _serialize(getattr(dataset.manifest, field.name))
        for field in fields(dataset.manifest)
        if field.name not in {"grid", "price_basis", "acquisition_evidence"}
    }
    if dataset.manifest.acquisition_evidence:
        manifest["acquisition_evidence"] = list(dataset.manifest.acquisition_evidence)
    if dataset.manifest.grid is not None:
        manifest["grid"] = dataset.manifest.grid.semantic_mapping()
    if dataset.manifest.price_basis is not None:
        manifest["price_basis"] = dataset.manifest.price_basis.value
    return manifest


def historical_bar_payload(bar: HistoricalBar) -> dict[str, object]:
    """Serialize one validated canonical bar using the existing storage representation."""
    return {
        "bucket_start": bar.interval.start.isoformat(),
        "open": str(bar.open.value),
        "high": str(bar.high.value),
        "low": str(bar.low.value),
        "close": str(bar.close.value),
        "volume": bar.volume,
        "quality": bar.quality.value,
        "source_provider": bar.source_provider,
        "source_record_count": bar.source_record_count,
        "provider_timestamp_raw": bar.provider_timestamp_raw,
        "provider_timestamp_interpreted": (
            bar.provider_timestamp_interpreted.isoformat()
            if bar.provider_timestamp_interpreted is not None else None
        ),
        "canonicalisation_version": bar.canonicalisation_version,
    }


def _bar_payloads(dataset: HistoricalBarDataset) -> list[dict[str, object]]:
    return [historical_bar_payload(bar) for bar in dataset.bars]


def _payload(dataset: HistoricalBarDataset) -> bytes:
    return (
        json.dumps(
            {"manifest": historical_manifest_payload(dataset), "bars": _bar_payloads(dataset)},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        )
        + "\n"
    ).encode()


def _require_pyarrow() -> tuple[Any, Any]:
    if pa is None or pq is None:
        raise HistoricalDatasetStoreError(
            "Parquet historical storage requires the SignalForge research extra: "
            "pip install -e '.[research]'"
        )
    return pa, pq


def _decimal_type(values: list[Decimal]) -> Any:
    arrow, _ = _require_pyarrow()
    max_scale = 0
    max_integer_digits = 1
    for value in values:
        if not value.is_finite():
            raise HistoricalDatasetStoreError("Parquet price must be finite")
        exponent = value.as_tuple().exponent
        if not isinstance(exponent, int):
            raise HistoricalDatasetStoreError("Parquet price exponent must be integral")
        scale = max(0, -exponent)
        integer_digits = max(1, value.adjusted() + 1) if value != 0 else 1
        max_scale = max(max_scale, scale)
        max_integer_digits = max(max_integer_digits, integer_digits)
    precision = max_integer_digits + max_scale
    if precision > 38:
        raise HistoricalDatasetStoreError(
            "Parquet decimal128 cannot losslessly represent historical price precision"
        )
    return arrow.decimal128(precision, max_scale)


def _parquet_table(dataset: HistoricalBarDataset) -> Any:
    arrow, _ = _require_pyarrow()
    opens = [bar.open.value for bar in dataset.bars]
    highs = [bar.high.value for bar in dataset.bars]
    lows = [bar.low.value for bar in dataset.bars]
    closes = [bar.close.value for bar in dataset.bars]
    decimal_type = _decimal_type(opens + highs + lows + closes)

    arrays = [
        arrow.array(
            [bar.interval.start for bar in dataset.bars],
            type=arrow.timestamp("us", tz="UTC"),
        ),
        arrow.array(opens, type=decimal_type),
        arrow.array(highs, type=decimal_type),
        arrow.array(lows, type=decimal_type),
        arrow.array(closes, type=decimal_type),
        arrow.array([bar.volume for bar in dataset.bars], type=arrow.int64()),
        arrow.array([bar.quality.value for bar in dataset.bars], type=arrow.string()),
        arrow.array([bar.source_provider for bar in dataset.bars], type=arrow.string()),
        arrow.array([bar.source_record_count for bar in dataset.bars], type=arrow.int32()),
        arrow.array([bar.provider_timestamp_raw for bar in dataset.bars], type=arrow.string()),
        arrow.array(
            [bar.provider_timestamp_interpreted for bar in dataset.bars],
            type=arrow.timestamp("us", tz="UTC"),
        ),
        arrow.array([bar.canonicalisation_version for bar in dataset.bars], type=arrow.string()),
    ]
    names = [
        "bucket_start",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "quality",
        "source_provider",
        "source_record_count",
        "provider_timestamp_raw",
        "provider_timestamp_interpreted",
        "canonicalisation_version",
    ]
    return arrow.Table.from_arrays(arrays, names=names)


def _schema_fingerprint(schema: Any) -> str:
    material = json.dumps(
        {
            "schema_version": _PARQUET_SCHEMA_VERSION,
            "fields": [
                {
                    "name": field.name,
                    "type": str(field.type),
                    "nullable": field.nullable,
                }
                for field in schema
            ],
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("ascii")
    return hashlib.sha256(material).hexdigest()


def _parquet_bytes(dataset: HistoricalBarDataset) -> tuple[bytes, str]:
    arrow, parquet = _require_pyarrow()
    table = _parquet_table(dataset)
    sink = arrow.BufferOutputStream()
    parquet.write_table(
        table,
        sink,
        compression="zstd",
        version="2.6",
        use_dictionary=True,
        write_statistics=True,
    )
    return sink.getvalue().to_pybytes(), _schema_fingerprint(table.schema)


def _component_record(content: bytes) -> dict[str, object]:
    return {
        "sha256": hashlib.sha256(content).hexdigest(),
        "size_bytes": len(content),
    }


def _write_exclusive(path: Path, content: bytes) -> None:
    with path.open("xb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())


def _fsync_directory(path: Path) -> None:
    if hasattr(os, "O_DIRECTORY"):
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


class LocalHistoricalDatasetStore:
    """Content-addressed local store; no implicit acquisition or mutation."""

    def __init__(self, root: Path, *, parquet_min_rows: int = _PARQUET_MIN_ROWS) -> None:
        if parquet_min_rows <= 0:
            raise ValueError("parquet_min_rows must be positive")
        self.root = Path(root)
        self.parquet_min_rows = parquet_min_rows

    def _legacy_path(self, dataset_id: DatasetId) -> Path:
        value = str(dataset_id)
        if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise HistoricalDatasetStoreError("invalid canonical dataset identifier")
        return self.root / (value + ".json")

    def _parquet_path(self, dataset_id: DatasetId) -> Path:
        value = str(dataset_id)
        if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise HistoricalDatasetStoreError("invalid canonical dataset identifier")
        return self.root / value

    def load(self, dataset_id: DatasetId) -> HistoricalBarDataset:
        return self.load_with_lineage(dataset_id)[0]

    def load_with_lineage(
        self, dataset_id: DatasetId, *, admit_manifest: ManifestAdmission | None = None
    ) -> tuple[HistoricalBarDataset, dict[str, object]]:
        """Return validated bars and verified storage lineage.

        An optional admission check runs against detached, bound metadata before
        any bar payload is opened. Combined legacy JSON requires a separately
        staged admission manifest for this mode; ordinary readers are unchanged.
        """
        legacy_path = self._legacy_path(dataset_id)
        parquet_path = self._parquet_path(dataset_id)
        if legacy_path.exists() or legacy_path.with_suffix(".sha256").exists():
            if parquet_path.exists():
                raise HistoricalDatasetStoreError(
                    "dataset identity exists in conflicting storage representations"
                )
            return self._load_legacy_with_lineage(dataset_id, admit_manifest=admit_manifest)
        if parquet_path.exists():
            return self._load_parquet_with_lineage(dataset_id, admit_manifest=admit_manifest)
        raise HistoricalDatasetStoreError(
            f"frozen dataset unavailable or invalid: {dataset_id}"
        )

    def _load_legacy_with_lineage(
        self, dataset_id: DatasetId, *, admit_manifest: ManifestAdmission | None = None
    ) -> tuple[HistoricalBarDataset, dict[str, object]]:
        path = self._legacy_path(dataset_id)
        try:
            # Old JSON stores have bars before the embedded manifest. An explicit
            # detached admission record binds metadata to the existing byte digest.
            digest = path.with_suffix(".sha256").read_text(encoding="ascii")
            admitted_manifest = None
            if admit_manifest is not None:
                admission = json.loads(
                    path.with_suffix(".manifest.json").read_text(encoding="utf-8")
                )
                if (
                    not isinstance(admission, dict)
                    or admission.get("contract") != _LEGACY_ADMISSION_VERSION
                    or admission.get("dataset_id") != str(dataset_id)
                    or admission.get("source_manifest_sha256") != digest.rstrip("\n")
                    or not isinstance(admission.get("manifest"), dict)
                ):
                    raise HistoricalDatasetStoreError("Detached legacy admission differs")
                admitted_manifest = admission["manifest"]
                admit_manifest(admitted_manifest)
            blob = path.read_bytes()
            if digest != hashlib.sha256(blob).hexdigest() + "\n":
                raise HistoricalDatasetStoreError("stored bytes disagree with frozen digest")
            if admitted_manifest is not None:
                # The canonical legacy writer uses sorted keys and a final newline.
                # Check the embedded metadata against the admitted metadata before
                # decoding the bar array, including when a detached record is forged.
                manifest_suffix = (
                    b',"manifest":'
                    + json.dumps(admitted_manifest, sort_keys=True, separators=(",", ":"),
                                 ensure_ascii=True).encode("utf-8")
                    + b"}\n"
                )
                if not blob.startswith(b'{"bars":[') or not blob.endswith(manifest_suffix):
                    raise HistoricalDatasetStoreError(
                        "Embedded legacy manifest differs from admission"
                    )
            dataset = parse_historical_bar_fixture_json(
                blob.decode("utf-8"), canonical_storage=True
            )
            if dataset.dataset_id != dataset_id:
                raise HistoricalDatasetStoreError("dataset semantic identity mismatch")
            return dataset, {
                "representation": "legacy-json",
                "source_manifest_sha256": hashlib.sha256(blob).hexdigest(),
            }
        except HistoricalDatasetStoreError:
            raise
        except (OSError, ValueError, TypeError, ArithmeticError) as exc:
            raise HistoricalDatasetStoreError(
                f"frozen dataset unavailable or invalid: {dataset_id}"
            ) from exc

    def _load_parquet_with_lineage(
        self, dataset_id: DatasetId, *, admit_manifest: ManifestAdmission | None = None
    ) -> tuple[HistoricalBarDataset, dict[str, object]]:
        directory = self._parquet_path(dataset_id)
        try:
            content_manifest_path = directory / "content-manifest.json"
            content_manifest_blob = content_manifest_path.read_bytes()
            manifest_digest = (directory / "content-manifest.sha256").read_text(
                encoding="ascii"
            )
            if manifest_digest != hashlib.sha256(content_manifest_blob).hexdigest() + "\n":
                raise HistoricalDatasetStoreError(
                    "stored Parquet content manifest disagrees with frozen digest"
                )
            content_manifest = json.loads(content_manifest_blob.decode("utf-8"))
            if not isinstance(content_manifest, dict):
                raise HistoricalDatasetStoreError("Parquet content manifest must be an object")
            if content_manifest.get("representation") != _PARQUET_REPRESENTATION:
                raise HistoricalDatasetStoreError("unsupported Parquet representation version")
            if content_manifest.get("dataset_id") != str(dataset_id):
                raise HistoricalDatasetStoreError("Parquet content manifest dataset mismatch")
            if content_manifest.get("schema_version") != _PARQUET_SCHEMA_VERSION:
                raise HistoricalDatasetStoreError("unsupported Parquet schema version")
            components = content_manifest.get("components")
            if not isinstance(components, dict):
                raise HistoricalDatasetStoreError("Parquet component manifest must be an object")

            manifest_blob = (directory / "manifest.json").read_bytes()
            self._verify_component(components, "manifest.json", manifest_blob)
            manifest = json.loads(manifest_blob.decode("utf-8"))
            if not isinstance(manifest, dict):
                raise HistoricalDatasetStoreError("stored historical manifest must be an object")
            if admit_manifest is not None:
                admit_manifest(manifest)
            parquet_blob = (directory / "bars.parquet").read_bytes()
            self._verify_component(components, "bars.parquet", parquet_blob)

            arrow, parquet = _require_pyarrow()
            try:
                table = parquet.read_table(arrow.BufferReader(parquet_blob))
            except Exception as exc:
                raise HistoricalDatasetStoreError("stored Parquet bytes are unreadable") from exc
            expected_schema = content_manifest.get("schema_sha256")
            if not isinstance(expected_schema, str) or (
                _schema_fingerprint(table.schema) != expected_schema
            ):
                raise HistoricalDatasetStoreError("Parquet schema fingerprint mismatch")

            rows = self._rows_from_parquet(table)
            dataset = parse_historical_bar_storage_payload(
                {"manifest": manifest, "bars": rows},
                canonical_storage=True,
            )
            if dataset.dataset_id != dataset_id:
                raise HistoricalDatasetStoreError("dataset semantic identity mismatch")
            return dataset, {
                "representation": _PARQUET_REPRESENTATION,
                "source_manifest_sha256": hashlib.sha256(content_manifest_blob).hexdigest(),
                "content_manifest": content_manifest,
            }
        except HistoricalDatasetStoreError:
            raise
        except (OSError, ValueError, TypeError, ArithmeticError) as exc:
            raise HistoricalDatasetStoreError(
                f"frozen dataset unavailable or invalid: {dataset_id}"
            ) from exc

    @staticmethod
    def _verify_component(
        components: dict[str, Any],
        name: str,
        content: bytes,
    ) -> None:
        record = components.get(name)
        if not isinstance(record, dict):
            raise HistoricalDatasetStoreError(f"missing frozen component record: {name}")
        expected_sha = record.get("sha256")
        expected_size = record.get("size_bytes")
        if expected_sha != hashlib.sha256(content).hexdigest():
            raise HistoricalDatasetStoreError(f"stored component digest mismatch: {name}")
        if expected_size != len(content):
            raise HistoricalDatasetStoreError(f"stored component size mismatch: {name}")

    @staticmethod
    def _rows_from_parquet(table: Any) -> list[dict[str, object]]:
        rows: list[dict[str, object]] = []
        for row in table.to_pylist():
            bucket_start = row["bucket_start"]
            provider_time = row["provider_timestamp_interpreted"]
            if not isinstance(bucket_start, datetime):
                raise HistoricalDatasetStoreError("Parquet bucket_start must be datetime")
            if provider_time is not None and not isinstance(provider_time, datetime):
                raise HistoricalDatasetStoreError(
                    "Parquet provider_timestamp_interpreted must be datetime or null"
                )
            rows.append(
                {
                    "bucket_start": bucket_start.isoformat(),
                    "open": str(row["open"]),
                    "high": str(row["high"]),
                    "low": str(row["low"]),
                    "close": str(row["close"]),
                    "volume": row["volume"],
                    "quality": row["quality"],
                    "source_provider": row["source_provider"],
                    "source_record_count": row["source_record_count"],
                    "provider_timestamp_raw": row["provider_timestamp_raw"],
                    "provider_timestamp_interpreted": (
                        provider_time.isoformat() if provider_time is not None else None
                    ),
                    "canonicalisation_version": row["canonicalisation_version"],
                }
            )
        return rows

    def save(self, dataset: HistoricalBarDataset, *, detached_manifest: bool = False) -> DatasetId:
        """Save canonical data; optionally stage legacy metadata for gated readers.

        Existing datasets and normal readers retain their original format. The
        explicit option writes a separate manifest bound to the verified legacy
        payload digest using the already-materialized trusted input dataset.
        """
        dataset_id = dataset.dataset_id
        legacy_path = self._legacy_path(dataset_id)
        parquet_path = self._parquet_path(dataset_id)
        if (
            legacy_path.exists()
            or legacy_path.with_suffix(".sha256").exists()
            or parquet_path.exists()
        ):
            loaded = self.load(dataset_id)
            if loaded.manifest != dataset.manifest or loaded.bars != dataset.bars:
                raise HistoricalDatasetStoreError("existing frozen dataset differs")
            if detached_manifest and legacy_path.exists():
                self._stage_legacy_manifest(dataset_id, loaded)
            return dataset_id
        if len(dataset.bars) >= self.parquet_min_rows:
            return self._save_parquet(dataset)
        result = self._save_legacy(dataset)
        if detached_manifest:
            self._stage_legacy_manifest(result, dataset)
        return result

    def _stage_legacy_manifest(self, dataset_id: DatasetId, dataset: HistoricalBarDataset) -> None:
        path = self._legacy_path(dataset_id)
        digest = hashlib.sha256(_payload(dataset)).hexdigest()
        if path.with_suffix(".sha256").read_text(encoding="ascii") != digest + "\n":
            raise HistoricalDatasetStoreError("Legacy admission requires exact canonical bytes")
        record = {
            "contract": _LEGACY_ADMISSION_VERSION,
            "dataset_id": str(dataset_id),
            "source_manifest_sha256": digest,
            "manifest": historical_manifest_payload(dataset),
        }
        blob = (json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
                + "\n").encode("utf-8")
        admission_path = path.with_suffix(".manifest.json")
        try:
            _write_exclusive(admission_path, blob)
        except FileExistsError:
            if admission_path.read_bytes() != blob:
                raise HistoricalDatasetStoreError(
                    "Existing detached legacy admission differs"
                ) from None
        _fsync_directory(self.root)

    def _save_legacy(self, dataset: HistoricalBarDataset) -> DatasetId:
        dataset_id = dataset.dataset_id
        path = self._legacy_path(dataset_id)
        blob = _payload(dataset)
        digest_path = path.with_suffix(".sha256")
        self._preflight_payload(dataset, blob)
        self.root.mkdir(parents=True, exist_ok=True)
        try:
            _write_exclusive(path, blob)
            with digest_path.open("x", encoding="ascii") as handle:
                handle.write(hashlib.sha256(blob).hexdigest() + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            _fsync_directory(self.root)
        except FileExistsError as exc:
            raise HistoricalDatasetStoreError("concurrent/conflicting dataset write") from exc
        return dataset_id

    def _save_parquet(self, dataset: HistoricalBarDataset) -> DatasetId:
        dataset_id = dataset.dataset_id
        directory = self._parquet_path(dataset_id)
        manifest_blob = (
            json.dumps(
                historical_manifest_payload(dataset),
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=True,
            )
            + "\n"
        ).encode("utf-8")
        parquet_blob, schema_sha256 = _parquet_bytes(dataset)
        self.root.mkdir(parents=True, exist_ok=True)
        try:
            directory.mkdir(exist_ok=False)
            _write_exclusive(directory / "manifest.json", manifest_blob)
            _write_exclusive(directory / "bars.parquet", parquet_blob)
            content_manifest = {
                "representation": _PARQUET_REPRESENTATION,
                "schema_version": _PARQUET_SCHEMA_VERSION,
                "dataset_id": str(dataset_id),
                "schema_sha256": schema_sha256,
                "components": {
                    "manifest.json": _component_record(manifest_blob),
                    "bars.parquet": _component_record(parquet_blob),
                },
            }
            content_manifest_blob = (
                json.dumps(
                    content_manifest,
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=True,
                )
                + "\n"
            ).encode("utf-8")
            _write_exclusive(directory / "content-manifest.json", content_manifest_blob)
            _write_exclusive(
                directory / "content-manifest.sha256",
                (hashlib.sha256(content_manifest_blob).hexdigest() + "\n").encode(
                    "ascii"
                ),
            )
            _fsync_directory(directory)
            _fsync_directory(self.root)
        except FileExistsError as exc:
            raise HistoricalDatasetStoreError("concurrent/conflicting dataset write") from exc

        restored, _ = self._load_parquet_with_lineage(dataset_id)
        if restored.manifest != dataset.manifest or restored.bars != dataset.bars:
            raise HistoricalDatasetStoreError("serialized Parquet dataset round-trip differs")
        return dataset_id

    @staticmethod
    def _preflight_payload(dataset: HistoricalBarDataset, blob: bytes) -> None:
        try:
            verified = parse_historical_bar_fixture_json(
                blob.decode("utf-8"), canonical_storage=True
            )
            if verified != dataset or verified.dataset_id != dataset.dataset_id:
                raise HistoricalDatasetStoreError("serialized dataset round-trip differs")
        except HistoricalDatasetStoreError:
            raise
        except (ValueError, TypeError, ArithmeticError) as exc:
            raise HistoricalDatasetStoreError(
                "dataset is not serializable for offline reuse"
            ) from exc
