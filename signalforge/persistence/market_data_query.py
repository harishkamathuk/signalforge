"""Fictional read-only diagnostic catalogue and query port (SF-512 / S3).

Implements the SF-505/SF-506 CatalogueAndQueryPort boundary for Phase 1:
- Strict read-only discovery (``list_datasets``) and index-backed range retrieval
  (``read_candles``) over PostgreSQL ``market_datasets`` and ``market_candles``.
- Pure in-memory admission before any DB I/O: fictional classification only,
  ``DIAGNOSTIC_READ`` purpose only, and unconditional rejection of every
  ``as_of_utc`` point-in-time request regardless of ``availability_kind``.
- Metadata admission on ``market_datasets`` (plus disposable DB marker verification)
  strictly BEFORE any ``market_candles`` read.
- Exact numeric-vs-text ``Decimal`` fidelity verification on every returned bar
  and stage-level query timings.

Separate from ADR-012 research projections; no execution, replay, or live authority.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any

from signalforge.domain.ids import InstrumentId
from signalforge.domain.market import CandleQuality
from signalforge.domain.money import Price
from signalforge.domain.time import CandleInterval, require_aware, to_utc
from signalforge.persistence.market_data import _PRICE_NAMES, Connection, MarketDataError
from signalforge.persistence.market_data_cli import _require_database_marker
from signalforge.research.historical_bars import HistoricalBar

_ONE_MINUTE = timedelta(minutes=1)
_CANDLE_COLUMNS = (
    "bucket_start, open, open_text, high, high_text, low, low_text, "
    "close, close_text, volume, quality, source_record_count, "
    "provider_timestamp_raw, provider_timestamp_interpreted"
)


class QueryPurpose(StrEnum):
    """Declared consumer purpose; Phase 1 admits DIAGNOSTIC_READ only."""

    DIAGNOSTIC_READ = "DIAGNOSTIC_READ"
    EXECUTION_VALID = "EXECUTION_VALID"
    PROTECTED_REPLAY = "PROTECTED_REPLAY"
    LIVE_TRADING = "LIVE_TRADING"


class QueryStatus(StrEnum):
    """Fail-closed query outcomes aligned with SF-505/SF-506."""

    OK = "OK"
    ABSENT_COVERAGE = "ABSENT_COVERAGE"
    ACCESS_DENIED = "ACCESS_DENIED"
    QUALIFICATION_FAILED = "QUALIFICATION_FAILED"
    UNSUPPORTED_CHRONOLOGY = "UNSUPPORTED_CHRONOLOGY"
    INTEGRITY_FAILED = "INTEGRITY_FAILED"
    VALIDATION_FAILED = "VALIDATION_FAILED"


@dataclass(frozen=True, slots=True)
class DatasetCatalogueEntry:
    """Typed read-only catalogue metadata for one persisted dataset."""

    storage_key: str
    instrument_id: str
    kind: str
    interval_minutes: int
    coverage_start: datetime
    coverage_end: datetime
    row_count: int
    classification: str
    qualification_status: str
    price_unit: str
    volume_unit: str
    execution_valid: bool


@dataclass(frozen=True, slots=True)
class CandleQueryRequest:
    """Typed read-only range query request for one persisted dataset."""

    storage_key: str
    start: datetime
    end: datetime
    expected_classification: str = "FICTIONAL"
    permitted_purpose: QueryPurpose = QueryPurpose.DIAGNOSTIC_READ
    required_qualification_status: str = "FICTIONAL"
    expected_instrument_id: str | None = None
    as_of_utc: datetime | None = None
    availability_kind: str = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class CandleQueryResult:
    """Typed read-only range query result with stage-level timings."""

    status: QueryStatus
    dataset: DatasetCatalogueEntry | None
    candles: tuple[HistoricalBar, ...]
    row_count: int
    timings_ms: dict[str, float]
    error_code: str | None = None
    error_detail: str | None = None


class _QueryDenied(ValueError):
    def __init__(self, status: QueryStatus, code: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


def _is_sha256_hex(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def _row_to_entry(row: dict[str, Any]) -> DatasetCatalogueEntry:
    return DatasetCatalogueEntry(
        storage_key=str(row["storage_key"]),
        instrument_id=str(row["instrument_id"]),
        kind=str(row["kind"]),
        interval_minutes=int(row["interval_minutes"]),
        coverage_start=row["coverage_start"].astimezone(UTC),
        coverage_end=row["coverage_end"].astimezone(UTC),
        row_count=int(row["row_count"]),
        classification=str(row["classification"]),
        qualification_status=str(row["qualification_status"]),
        price_unit=str(row["price_unit"]),
        volume_unit=str(row["volume_unit"]),
        execution_valid=bool(row["execution_valid"]),
    )


class CatalogueAndQueryPort:
    """Read-only fictional diagnostic catalogue and index-backed candle query port."""

    @staticmethod
    def _admit_common(
        *,
        expected_classification: str,
        permitted_purpose: QueryPurpose,
        as_of_utc: datetime | None,
    ) -> None:
        # Reject every point-in-time request regardless of availability_kind (#506 REV04).
        if as_of_utc is not None:
            raise _QueryDenied(
                QueryStatus.UNSUPPORTED_CHRONOLOGY,
                "AS_OF_UNSUPPORTED",
                "Phase 1 CatalogueAndQueryPort rejects all as_of_utc chronology requests",
            )
        if permitted_purpose != QueryPurpose.DIAGNOSTIC_READ:
            raise _QueryDenied(
                QueryStatus.ACCESS_DENIED,
                "PURPOSE_DENIED",
                f"Phase 1 admits DIAGNOSTIC_READ only, not {permitted_purpose.value}",
            )
        if expected_classification != "FICTIONAL":
            raise _QueryDenied(
                QueryStatus.ACCESS_DENIED,
                "CLASSIFICATION_DENIED",
                "Phase 1 CatalogueAndQueryPort supports FICTIONAL classification only",
            )

    def list_datasets(
        self,
        conn: Connection,
        *,
        expected_classification: str = "FICTIONAL",
        permitted_purpose: QueryPurpose = QueryPurpose.DIAGNOSTIC_READ,
        instrument_id: str | None = None,
        as_of_utc: datetime | None = None,
    ) -> tuple[DatasetCatalogueEntry, ...]:
        """List admitted fictional datasets from the disposable PostgreSQL store."""
        self._admit_common(
            expected_classification=expected_classification,
            permitted_purpose=permitted_purpose,
            as_of_utc=as_of_utc,
        )
        _require_database_marker(conn, authentic=False)
        if instrument_id is not None:
            rows = conn.execute(
                "SELECT storage_key, instrument_id, kind, interval_minutes, coverage_start, "
                "coverage_end, row_count, classification, qualification_status, price_unit, "
                "volume_unit, execution_valid "
                "FROM market_datasets "
                "WHERE classification='FICTIONAL' AND execution_valid=false "
                "AND instrument_id=%s "
                "ORDER BY instrument_id, interval_minutes, coverage_start, storage_key",
                (instrument_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT storage_key, instrument_id, kind, interval_minutes, coverage_start, "
                "coverage_end, row_count, classification, qualification_status, price_unit, "
                "volume_unit, execution_valid "
                "FROM market_datasets "
                "WHERE classification='FICTIONAL' AND execution_valid=false "
                "ORDER BY instrument_id, interval_minutes, coverage_start, storage_key"
            ).fetchall()
        return tuple(_row_to_entry(row) for row in rows)

    def read_candles(self, conn: Connection, request: CandleQueryRequest) -> CandleQueryResult:
        """Validate admission & metadata before reading an index-backed candle range."""
        t0 = time.perf_counter()
        try:
            # Phase A: Pure in-memory admission (zero DB I/O).
            self._admit_common(
                expected_classification=request.expected_classification,
                permitted_purpose=request.permitted_purpose,
                as_of_utc=request.as_of_utc,
            )
            if request.required_qualification_status not in {
                "FICTIONAL",
                "UNQUALIFIED_HISTORICAL_METADATA",
            }:
                raise _QueryDenied(
                    QueryStatus.QUALIFICATION_FAILED,
                    "QUALIFICATION_UNSUPPORTED",
                    f"Qualification {request.required_qualification_status!r} is not admitted",
                )
            if not _is_sha256_hex(request.storage_key):
                raise _QueryDenied(
                    QueryStatus.VALIDATION_FAILED,
                    "INVALID_STORAGE_KEY",
                    "storage_key must be a 64-character lowercase hex digest",
                )
            try:
                require_aware(request.start)
                require_aware(request.end)
            except ValueError as exc:
                raise _QueryDenied(
                    QueryStatus.VALIDATION_FAILED,
                    "NAIVE_TIMESTAMP",
                    "Query start and end must be timezone-aware",
                ) from exc
            start_utc = to_utc(request.start)
            end_utc = to_utc(request.end)
            if end_utc <= start_utc or any(
                ts.second or ts.microsecond for ts in (start_utc, end_utc)
            ):
                raise _QueryDenied(
                    QueryStatus.VALIDATION_FAILED,
                    "INVALID_RANGE",
                    "Query bounds must be minute-aligned with start < end",
                )
            t_admit = time.perf_counter()

            # Phase B: Disposable DB marker + metadata admission BEFORE any candle reads.
            try:
                _require_database_marker(conn, authentic=False)
            except MarketDataError as exc:
                raise _QueryDenied(
                    QueryStatus.ACCESS_DENIED,
                    "DATABASE_MARKER_DENIED",
                    str(exc),
                ) from exc

            meta_row = conn.execute(
                "SELECT storage_key, instrument_id, kind, interval_minutes, coverage_start, "
                "coverage_end, row_count, classification, qualification_status, price_unit, "
                "volume_unit, execution_valid, manifest "
                "FROM market_datasets WHERE storage_key=%s",
                (request.storage_key,),
            ).fetchone()
            if meta_row is None:
                raise _QueryDenied(
                    QueryStatus.ABSENT_COVERAGE,
                    "DATASET_NOT_FOUND",
                    "Requested dataset storage_key does not exist",
                )
            entry = _row_to_entry(meta_row)
            if entry.classification != request.expected_classification or entry.execution_valid:
                raise _QueryDenied(
                    QueryStatus.ACCESS_DENIED,
                    "DATASET_CLASSIFICATION_DENIED",
                    "Stored dataset classification or execution_valid flag is not admitted",
                )
            manifest: dict[str, Any] = meta_row["manifest"]
            limitations = manifest.get("limitations") or []
            expected_status = (
                "UNQUALIFIED_HISTORICAL_METADATA"
                if "UNQUALIFIED_HISTORICAL_METADATA" in limitations
                else "FICTIONAL"
            )
            if entry.qualification_status != expected_status:
                raise _QueryDenied(
                    QueryStatus.INTEGRITY_FAILED,
                    "QUALIFICATION_LIMITATION_MISMATCH",
                    "Stored qualification_status contradicts manifest limitations",
                )
            if entry.qualification_status != request.required_qualification_status:
                raise _QueryDenied(
                    QueryStatus.QUALIFICATION_FAILED,
                    "QUALIFICATION_MISMATCH",
                    "Stored dataset qualification_status does not match required status",
                )
            if (
                request.expected_instrument_id is not None
                and entry.instrument_id != request.expected_instrument_id
            ):
                raise _QueryDenied(
                    QueryStatus.ACCESS_DENIED,
                    "INSTRUMENT_MISMATCH",
                    "Stored dataset instrument_id does not match requested instrument",
                )
            if not (entry.coverage_start <= start_utc and end_utc <= entry.coverage_end):
                raise _QueryDenied(
                    QueryStatus.ABSENT_COVERAGE,
                    "RANGE_OUTSIDE_COVERAGE",
                    "Requested range is not completely contained within dataset coverage",
                )
            t_meta = time.perf_counter()

            # Phase C: Index-backed range retrieval on (storage_key, bucket_start) PK.
            provider = str(manifest["provider"])
            canon_version = str(manifest["canonicalisation_version"])
            inst_id = InstrumentId(entry.instrument_id)

            rows = conn.execute(
                f"SELECT {_CANDLE_COLUMNS} FROM market_candles "
                "WHERE storage_key=%s AND bucket_start >= %s AND bucket_start < %s "
                "ORDER BY bucket_start",
                (request.storage_key, start_utc, end_utc),
            ).fetchall()
            if not rows:
                raise _QueryDenied(
                    QueryStatus.ABSENT_COVERAGE,
                    "NO_CANDLES_IN_RANGE",
                    "No persisted candles exist in the requested range",
                )

            candles: list[HistoricalBar] = []
            for row in rows:
                bucket_start = row["bucket_start"].astimezone(UTC)
                prices = {name: Price(Decimal(row[f"{name}_text"])) for name in _PRICE_NAMES}
                if any(prices[name].value != row[name] for name in _PRICE_NAMES):
                    raise _QueryDenied(
                        QueryStatus.INTEGRITY_FAILED,
                        "PRICE_FIDELITY_MISMATCH",
                        "Stored numeric price differs from exact canonical text",
                    )
                candles.append(
                    HistoricalBar(
                        instrument_id=inst_id,
                        interval=CandleInterval(bucket_start, bucket_start + _ONE_MINUTE),
                        open=prices["open"],
                        high=prices["high"],
                        low=prices["low"],
                        close=prices["close"],
                        volume=int(row["volume"]),
                        quality=CandleQuality(row["quality"]),
                        source_provider=provider,
                        source_record_count=int(row["source_record_count"]),
                        provider_timestamp_raw=row["provider_timestamp_raw"],
                        provider_timestamp_interpreted=row["provider_timestamp_interpreted"],
                        canonicalisation_version=canon_version,
                    )
                )
            expected_minutes = int((end_utc - start_utc) / _ONE_MINUTE)
            expected_grid = {start_utc + i * _ONE_MINUTE for i in range(expected_minutes)}
            observed_starts = {c.interval.start for c in candles}
            if len(candles) != expected_minutes or observed_starts != expected_grid:
                raise _QueryDenied(
                    QueryStatus.ABSENT_COVERAGE,
                    "INCOMPLETE_COVERAGE_GRID",
                    "Persisted candles do not form a complete minute grid for the requested range",
                )
            t_end = time.perf_counter()
            return CandleQueryResult(
                status=QueryStatus.OK,
                dataset=entry,
                candles=tuple(candles),
                row_count=len(candles),
                timings_ms={
                    "admission_ms": round((t_admit - t0) * 1000.0, 3),
                    "metadata_ms": round((t_meta - t_admit) * 1000.0, 3),
                    "query_ms": round((t_end - t_meta) * 1000.0, 3),
                    "total_ms": round((t_end - t0) * 1000.0, 3),
                },
            )
        except _QueryDenied as denied:
            t_end = time.perf_counter()
            return CandleQueryResult(
                status=denied.status,
                dataset=None,
                candles=(),
                row_count=0,
                timings_ms={"total_ms": round((t_end - t0) * 1000.0, 3)},
                error_code=denied.code,
                error_detail=denied.detail,
            )
