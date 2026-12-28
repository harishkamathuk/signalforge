"""Fictional-only batch publication of canonical historical market data."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Context, Decimal, Inexact, localcontext
from typing import Any

import psycopg
from psycopg.pq import TransactionStatus
from psycopg.types.json import Jsonb

from signalforge.domain.instruments import Instrument
from signalforge.domain.market import CandleQuality
from signalforge.domain.money import Price
from signalforge.domain.time import CandleInterval
from signalforge.research.historical_bars import (
    HistoricalBar,
    HistoricalBarDataset,
    historical_content_hash,
    parse_historical_manifest,
)
from signalforge.research.historical_dataset_store import (
    historical_bar_payload,
    historical_manifest_payload,
)

Connection = psycopg.Connection[dict[str, Any]]
_PRICE_NAMES = ("open", "high", "low", "close")
_COLUMNS = (
    "storage_key",
    "bucket_start",
    "open",
    "open_text",
    "high",
    "high_text",
    "low",
    "low_text",
    "close",
    "close_text",
    "volume",
    "quality",
    "source_record_count",
    "provider_timestamp_raw",
    "provider_timestamp_interpreted",
)
_COLUMN_SQL = ", ".join(_COLUMNS)
_HASH_CONTEXT = Context(prec=28, rounding=ROUND_HALF_EVEN)
_HASH_CONTEXT.traps[Inexact] = True
_MINUTE = timedelta(minutes=1)


class MarketDataError(ValueError):
    """Market data or its immutable identity is inconsistent or unsupported."""


def _json(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _semantic_digest(metadata: dict[str, object], bars: Iterable[HistoricalBar]) -> str:
    with localcontext(_HASH_CONTEXT):
        return historical_content_hash(metadata, bars)


def _exact_digest(parent: dict[str, Any], bars: Iterable[HistoricalBar]) -> str:
    material = {
        k: v.isoformat() if isinstance(v, datetime) else v
        for k, v in parent.items()
        if k != "payload_sha256"
    }
    digest = hashlib.sha256(_json(material) + b"\n")
    for bar in bars:
        digest.update(_json(historical_bar_payload(bar)) + b"\n")
    return digest.hexdigest()


@dataclass(frozen=True)
class MarketBatch:
    """Validated fictional dataset plus its explicit catalog and storage lineage."""

    instrument: Instrument
    instrument_kind: str
    parent: dict[str, Any]
    bars: tuple[HistoricalBar, ...]


def require_fictional_manifest(manifest: Mapping[str, object]) -> None:
    """Reject non-fixture source metadata before a storage loader opens bars."""
    if (
        manifest.get("provider") != "fixture"
        or manifest.get("acquisition_adapter") != "repository-fixture"
    ):
        raise MarketDataError("Only repository fictional fixtures are supported")


def prepare_fictional_batch(
    dataset: HistoricalBarDataset,
    instrument: Instrument,
    instrument_kind: str,
    lineage: dict[str, object],
    *,
    price_unit: str = "UNKNOWN",
    volume_unit: str = "UNKNOWN",
    window: tuple[datetime, datetime] | None = None,
) -> MarketBatch:
    """Bind immutable canonical bars to a full or explicitly fictional bounded identity."""
    manifest = dataset.manifest
    stored_manifest = historical_manifest_payload(dataset)
    require_fictional_manifest(stored_manifest)
    if manifest.instrument_id != instrument.instrument_id or manifest.interval_minutes != 1:
        raise MarketDataError("Instrument or interval contradicts canonical manifest")
    if instrument_kind not in {
        "EQUITY",
        "PERPETUAL",
        "INDEX",
        "FUTURE",
        "OPTION",
        "OTHER",
        "UNKNOWN",
    }:
        raise MarketDataError("Unsupported instrument kind")
    source_digest = lineage.get("source_manifest_sha256")
    if (
        not isinstance(source_digest, str)
        or len(source_digest) != 64
        or any(c not in "0123456789abcdef" for c in source_digest)
    ):
        raise MarketDataError("Source manifest digest required")
    source_id = _semantic_digest(manifest.semantic_mapping(), dataset.bars)
    content_manifest = lineage.get("content_manifest")
    if content_manifest is not None and (
        not isinstance(content_manifest, dict) or content_manifest.get("dataset_id") != source_id
    ):
        raise MarketDataError("Source content manifest identity differs")
    bars = dataset.bars
    coverage_start, coverage_end = manifest.requested_start, manifest.requested_end
    kind = "FULL"
    storage_key = source_id
    if window is not None:
        start, end = window
        if start.tzinfo is None or end.tzinfo is None:
            raise MarketDataError("Bounded window requires timezone-aware bounds")
        start, end = start.astimezone(UTC), end.astimezone(UTC)
        if not coverage_start <= start < end <= coverage_end or any(
            at.second or at.microsecond for at in (start, end)
        ):
            raise MarketDataError("Bounded window outside source coverage or unaligned")
        coverage = [
            {"start": max(start, part.start).isoformat(), "end": min(end, part.end).isoformat()}
            for part in manifest.effective_grid.coverage
            if max(start, part.start) < min(end, part.end)
        ]
        bars = tuple(bar for bar in bars if start <= bar.interval.start < end)
        if not bars:
            raise MarketDataError("Bounded window has no observations")
        expected = sum(
            int((datetime.fromisoformat(p["end"]) - datetime.fromisoformat(p["start"])) / _MINUTE)
            for p in coverage
        )
        stored_manifest = {
            "contract": "market-bounded-v1",
            "source_dataset_id": source_id,
            "source_manifest_sha256": source_digest,
            "admission": "FICTIONAL",
            "instrument_id": str(manifest.instrument_id),
            "provider": manifest.provider,
            "canonicalisation_version": manifest.canonicalisation_version,
            "corporate_action_policy": manifest.corporate_action_policy.value,
            "price_basis": manifest.price_basis.value if manifest.price_basis else None,
            "limitations": list(manifest.limitations),
            "coverage": coverage,
            "coverage_start": start.isoformat(),
            "coverage_end": end.isoformat(),
            "row_count": len(bars),
            "missing_interval_count": expected - len(bars),
            "returned_start": bars[0].interval.start.isoformat(),
            "returned_end": bars[-1].interval.end.isoformat(),
        }
        storage_key = _semantic_digest(stored_manifest, bars)
        coverage_start, coverage_end = start, end
        kind = "BOUNDED"
    parent = {
        "storage_key": storage_key,
        "kind": kind,
        "source_dataset_id": source_id,
        "canonical_dataset_id": source_id if kind == "FULL" else None,
        "instrument_id": str(instrument.instrument_id),
        "interval_minutes": 1,
        "coverage_start": coverage_start,
        "coverage_end": coverage_end,
        "row_count": len(bars),
        "manifest": stored_manifest,
        "lineage": {
            **lineage,
            "instrument": {
                "exchange": instrument.exchange,
                "symbol": instrument.symbol,
                "instrument_kind": instrument_kind,
                "metadata_qualification_status": "FICTIONAL",
            },
        },
        "source_manifest_sha256": source_digest,
        "classification": "FICTIONAL",
        "qualification_status": (
            "UNQUALIFIED_HISTORICAL_METADATA"
            if "UNQUALIFIED_HISTORICAL_METADATA" in manifest.limitations
            else "FICTIONAL"
        ),
        "price_unit": price_unit,
        "volume_unit": volume_unit,
        "execution_valid": False,
    }
    parent["payload_sha256"] = _exact_digest(parent, bars)
    return MarketBatch(instrument, instrument_kind, parent, bars)


def _copy_row(key: str, bar: HistoricalBar) -> tuple[object, ...]:
    values: list[object] = [key, bar.interval.start]
    for name in _PRICE_NAMES:
        price = getattr(bar, name).value
        values.extend((str(price), str(price)))
    values.extend(
        (
            bar.volume,
            bar.quality.value,
            bar.source_record_count,
            bar.provider_timestamp_raw,
            bar.provider_timestamp_interpreted,
        )
    )
    return tuple(values)


def _read_bars(conn: Connection, parent: dict[str, Any]) -> Iterator[HistoricalBar]:
    from signalforge.domain.ids import InstrumentId

    with conn.cursor(name="market_data_read") as cursor:
        cursor.execute(
            f"SELECT {_COLUMN_SQL} FROM market_candles WHERE storage_key=%s ORDER BY bucket_start",
            (parent["storage_key"],),
        )
        for row in cursor:
            start = row["bucket_start"].astimezone(UTC)
            prices = {name: Price(Decimal(row[f"{name}_text"])) for name in _PRICE_NAMES}
            if any(prices[name].value != row[name] for name in _PRICE_NAMES):
                raise MarketDataError("Stored numeric price differs from exact text")
            yield HistoricalBar(
                instrument_id=InstrumentId(parent["instrument_id"]),
                interval=CandleInterval(start, start + _MINUTE),
                open=prices["open"],
                high=prices["high"],
                low=prices["low"],
                close=prices["close"],
                volume=row["volume"],
                quality=CandleQuality(row["quality"]),
                source_provider=parent["manifest"]["provider"],
                source_record_count=row["source_record_count"],
                provider_timestamp_raw=row["provider_timestamp_raw"],
                provider_timestamp_interpreted=row["provider_timestamp_interpreted"],
                canonicalisation_version=parent["manifest"]["canonicalisation_version"],
            )


def verify(conn: Connection, key: str) -> tuple[dict[str, Any], tuple[HistoricalBar, ...]]:
    """Verify stored fictional metadata and all ordered rows inside a transaction."""
    parent = conn.execute("SELECT * FROM market_datasets WHERE storage_key=%s", (key,)).fetchone()
    if parent is None or parent["classification"] != "FICTIONAL" or parent["execution_valid"]:
        raise MarketDataError("Dataset missing or outside fictional scope")
    parent.pop("ingested_at")
    for name in ("coverage_start", "coverage_end"):
        parent[name] = parent[name].astimezone(UTC)
    if (
        parent["interval_minutes"] != 1
        or parent["qualification_status"] not in {"FICTIONAL", "UNQUALIFIED_HISTORICAL_METADATA"}
        or parent["lineage"].get("source_manifest_sha256") != parent["source_manifest_sha256"]
        or parent["manifest"].get("instrument_id") != parent["instrument_id"]
    ):
        raise MarketDataError("Unsupported or inconsistent dataset metadata")
    catalog = conn.execute(
        "SELECT exchange, symbol, instrument_kind, metadata_qualification_status "
        "FROM market_instruments WHERE instrument_id=%s",
        (parent["instrument_id"],),
    ).fetchone()
    if (
        catalog is None
        or catalog["metadata_qualification_status"] != "FICTIONAL"
        or catalog != parent["lineage"].get("instrument")
    ):
        raise MarketDataError("Instrument classification differs")
    bars = tuple(_read_bars(conn, parent))
    if len(bars) != parent["row_count"] or _exact_digest(parent, bars) != parent["payload_sha256"]:
        raise MarketDataError("Stored payload differs")
    manifest = parent["manifest"]
    expected_status = (
        "UNQUALIFIED_HISTORICAL_METADATA"
        if "UNQUALIFIED_HISTORICAL_METADATA" in manifest["limitations"]
        else "FICTIONAL"
    )
    if parent["qualification_status"] != expected_status:
        raise MarketDataError("Dataset qualification differs from source limitations")
    content_manifest = parent["lineage"].get("content_manifest")
    if content_manifest is not None and (
        not isinstance(content_manifest, dict)
        or content_manifest.get("dataset_id") != parent["source_dataset_id"]
    ):
        raise MarketDataError("Source content manifest identity differs")
    if parent["kind"] == "FULL":
        dataset = HistoricalBarDataset.from_canonical_storage(
            parse_historical_manifest(manifest), bars
        )
        if (
            dataset.manifest.provider != "fixture"
            or dataset.manifest.acquisition_adapter != "repository-fixture"
            or dataset.manifest.requested_start != parent["coverage_start"]
            or dataset.manifest.requested_end != parent["coverage_end"]
            or _semantic_digest(dataset.manifest.semantic_mapping(), bars) != key
        ):
            raise MarketDataError("Canonical identity differs")
    elif parent["kind"] == "BOUNDED":
        intervals = [
            (datetime.fromisoformat(p["start"]), datetime.fromisoformat(p["end"]))
            for p in manifest["coverage"]
        ]
        expected = sum(int((end - start) / _MINUTE) for start, end in intervals)
        if (
            not bars
            or not intervals
            or any(
                not parent["coverage_start"] <= start < end <= parent["coverage_end"]
                for start, end in intervals
            )
            or any(
                left[1] > right[0] for left, right in zip(intervals, intervals[1:], strict=False)
            )
            or any(
                not any(start <= bar.interval.start < end for start, end in intervals)
                for bar in bars
            )
            or expected - len(bars) != manifest["missing_interval_count"]
            or len(bars) != manifest["row_count"]
            or bars[0].interval.start.isoformat() != manifest["returned_start"]
            or bars[-1].interval.end.isoformat() != manifest["returned_end"]
        ):
            raise MarketDataError("Bounded grid or counts differ")
        if (
            manifest["contract"] != "market-bounded-v1"
            or manifest["coverage_start"] != parent["coverage_start"].isoformat()
            or manifest["coverage_end"] != parent["coverage_end"].isoformat()
            or manifest["admission"] != "FICTIONAL"
            or manifest["source_dataset_id"] != parent["source_dataset_id"]
            or manifest["source_manifest_sha256"] != parent["source_manifest_sha256"]
            or _semantic_digest(manifest, bars) != key
        ):
            raise MarketDataError("Bounded identity differs")
    else:
        raise MarketDataError("Unexpected storage identity kind")
    return parent, bars


def lock_publication_identity(conn: Connection, batch: MarketBatch) -> None:
    """Serialize a publication or reconciliation against its catalog and dataset keys.

    READ COMMITTED is necessary: the query after a lock wait must see the
    transaction that just resolved, rather than a pre-wait snapshot.
    """
    if conn.info.transaction_status != TransactionStatus.INTRANS:
        raise MarketDataError("Publication identity locks require an active transaction")
    if conn.execute("SHOW transaction_isolation").fetchone() != {
        "transaction_isolation": "read committed"
    }:
        raise MarketDataError("Publication requires READ COMMITTED isolation")
    instrument = batch.instrument
    if str(instrument.instrument_id) != batch.parent["instrument_id"]:
        raise MarketDataError("Instrument binding differs")
    for lock_key in sorted(
        (
            f"market:id:{instrument.instrument_id}",
            f"market:alias:{_json([instrument.exchange, instrument.symbol]).decode()}",
            f"market:dataset:{batch.parent['storage_key']}",
        )
    ):
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (lock_key,))


def publish(conn: Connection, batch: MarketBatch) -> str:
    """Own a top-level publication transaction on an idle autocommit connection.

    A successful return means the transaction committed (or an already
    committed, exact dataset was verified). Outer transactions are rejected
    before any reads or writes to avoid reporting savepoint success as durable.
    """
    if not conn.autocommit or conn.info.transaction_status != TransactionStatus.IDLE:
        raise MarketDataError("Publication requires an idle autocommit connection")
    parent = batch.parent
    key = parent["storage_key"]
    if (
        parent["classification"] != "FICTIONAL"
        or parent["execution_valid"]
        or parent["interval_minutes"] != 1
        or parent["manifest"]["provider"] != "fixture"
    ):
        raise MarketDataError("Outside fictional ingestion scope")
    with conn.transaction():
        lock_publication_identity(conn, batch)
        instrument = batch.instrument
        record = (
            str(instrument.instrument_id),
            instrument.exchange,
            instrument.symbol,
            batch.instrument_kind,
            "FICTIONAL",
        )
        existing = conn.execute(
            "SELECT instrument_id, exchange, symbol, instrument_kind, "
            "metadata_qualification_status "
            "FROM market_instruments WHERE instrument_id=%s OR (exchange=%s AND symbol=%s)",
            record[:3],
        ).fetchall()
        if existing and (len(existing) != 1 or tuple(existing[0].values()) != record):
            raise MarketDataError("Instrument catalog conflict")
        if not existing:
            conn.execute(
                "INSERT INTO market_instruments (instrument_id,exchange,symbol,"
                "instrument_kind,metadata_qualification_status) VALUES (%s,%s,%s,%s,%s)",
                record,
            )
        if conn.execute("SELECT 1 FROM market_datasets WHERE storage_key=%s", (key,)).fetchone():
            current, bars = verify(conn, key)
            if current != parent or bars != batch.bars:
                raise MarketDataError("Immutable dataset conflict")
            return "ALREADY_INGESTED"
        conn.execute(
            "CREATE TEMP TABLE market_stage (LIKE market_candles INCLUDING CONSTRAINTS "
            "INCLUDING INDEXES) ON COMMIT DROP"
        )
        with (
            conn.cursor() as cursor,
            cursor.copy(f"COPY market_stage ({_COLUMN_SQL}) FROM STDIN") as copy,
        ):
            for bar in batch.bars:
                copy.write_row(_copy_row(key, bar))
        columns = (
            "storage_key",
            "kind",
            "source_dataset_id",
            "canonical_dataset_id",
            "instrument_id",
            "interval_minutes",
            "coverage_start",
            "coverage_end",
            "row_count",
            "manifest",
            "lineage",
            "source_manifest_sha256",
            "payload_sha256",
            "classification",
            "qualification_status",
            "price_unit",
            "volume_unit",
            "execution_valid",
        )
        if set(parent) != set(columns):
            raise MarketDataError("Unexpected dataset metadata fields")
        values = [Jsonb(parent[c]) if c in {"manifest", "lineage"} else parent[c] for c in columns]
        placeholders = ", ".join(["%s"] * len(columns))
        conn.execute(
            f"INSERT INTO market_datasets ({', '.join(columns)}) VALUES ({placeholders})", values
        )
        conn.execute(
            f"INSERT INTO market_candles ({_COLUMN_SQL}) SELECT {_COLUMN_SQL} FROM market_stage"
        )
        current, bars = verify(conn, key)
        if current != parent or bars != batch.bars:
            raise MarketDataError("Published data differs from staged input")
        conn.execute("DROP TABLE market_stage")
    return "INGESTED"
