"""Fictional unit tests for CatalogueAndQueryPort (SF-512 / S3)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest

from signalforge.persistence.market_data_query import (
    CandleQueryRequest,
    CatalogueAndQueryPort,
    QueryPurpose,
    QueryStatus,
)


class _SpyConn:
    """In-memory connection spy verifying metadata admission runs before candle reads."""

    def __init__(
        self,
        *,
        marker: str = "signalforge:disposable-migration-tests:v1",
        meta_row: dict[str, Any] | None = None,
        candle_rows: list[dict[str, Any]] | None = None,
        forbid_candle_read: bool = False,
    ) -> None:
        self._marker = marker
        self._meta_row = meta_row
        self._candle_rows = candle_rows or []
        self._forbid_candle_read = forbid_candle_read
        self.queries: list[str] = []

    def execute(self, query: str, _params: Any = None) -> Any:
        self.queries.append(query)
        if "FROM market_candles" in query and self._forbid_candle_read:
            pytest.fail("market_candles must not be queried when admission/metadata denies")
        marker = self._marker
        meta_row = self._meta_row
        candle_rows = self._candle_rows

        class _Res:
            def fetchone(self) -> dict[str, Any] | None:
                if "pg_shdescription" in query:
                    return {"description": marker}
                if "FROM market_datasets" in query:
                    return meta_row
                return None

            def fetchall(self) -> list[dict[str, Any]]:
                if "FROM market_candles" in query:
                    return candle_rows
                if "FROM market_datasets" in query:
                    return [meta_row] if meta_row is not None else []
                return []

        return _Res()


def _meta_row(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "storage_key": "a" * 64,
        "instrument_id": "SYNTH_DELTA:BTCUSD",
        "kind": "FULL",
        "interval_minutes": 1,
        "coverage_start": datetime(2025, 11, 1, 0, 0, tzinfo=UTC),
        "coverage_end": datetime(2025, 11, 1, 0, 10, tzinfo=UTC),
        "row_count": 10,
        "classification": "FICTIONAL",
        "qualification_status": "FICTIONAL",
        "price_unit": "USD",
        "volume_unit": "CONTRACT_COUNT",
        "execution_valid": False,
        "manifest": {
            "provider": "fixture",
            "canonicalisation_version": "fictional-orchestrator-v1",
        },
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize("availability_kind", ["UNKNOWN", "MODELLED", "OBSERVED"])
def test_rejects_every_as_of_utc_request_irrespective_of_availability_kind(
    availability_kind: str,
) -> None:
    conn = _SpyConn(forbid_candle_read=True)
    port = CatalogueAndQueryPort()
    res = port.read_candles(
        conn,  # type: ignore[arg-type]
        CandleQueryRequest(
            storage_key="a" * 64,
            start=datetime(2025, 11, 1, 0, 0, tzinfo=UTC),
            end=datetime(2025, 11, 1, 0, 5, tzinfo=UTC),
            as_of_utc=datetime(2025, 11, 1, 0, 6, tzinfo=UTC),
            availability_kind=availability_kind,
        ),
    )
    assert res.status == QueryStatus.UNSUPPORTED_CHRONOLOGY
    assert res.error_code == "AS_OF_UNSUPPORTED"
    assert conn.queries == []  # Zero DB I/O


@pytest.mark.parametrize(
    ("overrides", "expected_status"),
    [
        ({"permitted_purpose": QueryPurpose.EXECUTION_VALID}, QueryStatus.ACCESS_DENIED),
        ({"permitted_purpose": QueryPurpose.PROTECTED_REPLAY}, QueryStatus.ACCESS_DENIED),
        ({"permitted_purpose": QueryPurpose.LIVE_TRADING}, QueryStatus.ACCESS_DENIED),
        ({"expected_classification": "AUTHENTIC"}, QueryStatus.ACCESS_DENIED),
        ({"required_qualification_status": "EXECUTION_VALID"}, QueryStatus.QUALIFICATION_FAILED),
    ],
)
def test_pure_admission_denies_before_any_db_io(
    overrides: dict[str, Any], expected_status: QueryStatus
) -> None:
    conn = _SpyConn(forbid_candle_read=True)
    port = CatalogueAndQueryPort()
    req_kwargs: dict[str, Any] = {
        "storage_key": "a" * 64,
        "start": datetime(2025, 11, 1, 0, 0, tzinfo=UTC),
        "end": datetime(2025, 11, 1, 0, 5, tzinfo=UTC),
    }
    req_kwargs.update(overrides)
    res = port.read_candles(conn, CandleQueryRequest(**req_kwargs))  # type: ignore[arg-type]
    assert res.status == expected_status
    assert conn.queries == []


def test_metadata_denial_and_absent_coverage_never_read_candles() -> None:
    port = CatalogueAndQueryPort()
    base_req = CandleQueryRequest(
        storage_key="a" * 64,
        start=datetime(2025, 11, 1, 0, 0, tzinfo=UTC),
        end=datetime(2025, 11, 1, 0, 5, tzinfo=UTC),
    )

    # 1. Missing dataset -> ABSENT_COVERAGE before candle read
    conn_missing = _SpyConn(meta_row=None, forbid_candle_read=True)
    res_missing = port.read_candles(conn_missing, base_req)  # type: ignore[arg-type]
    assert res_missing.status == QueryStatus.ABSENT_COVERAGE

    # 2. Stored AUTHENTIC row -> ACCESS_DENIED before candle read
    conn_auth = _SpyConn(meta_row=_meta_row(classification="AUTHENTIC"), forbid_candle_read=True)
    res_auth = port.read_candles(conn_auth, base_req)  # type: ignore[arg-type]
    assert res_auth.status == QueryStatus.ACCESS_DENIED

    # 3. Range outside coverage -> ABSENT_COVERAGE before candle read
    conn_outside = _SpyConn(meta_row=_meta_row(), forbid_candle_read=True)
    res_out = port.read_candles(
        conn_outside,  # type: ignore[arg-type]
        CandleQueryRequest(
            storage_key="a" * 64,
            start=datetime(2025, 11, 2, 0, 0, tzinfo=UTC),
            end=datetime(2025, 11, 2, 0, 5, tzinfo=UTC),
        ),
    )
    assert res_out.status == QueryStatus.ABSENT_COVERAGE


def test_detects_numeric_vs_text_price_fidelity_mismatch() -> None:
    tampered_row = {
        "bucket_start": datetime(2025, 11, 1, 0, 0, tzinfo=UTC),
        "open": Decimal("100.00"),
        "open_text": "100.50",  # Mismatch
        "high": Decimal("101.00"),
        "high_text": "101.00",
        "low": Decimal("99.00"),
        "low_text": "99.00",
        "close": Decimal("100.50"),
        "close_text": "100.50",
        "volume": 10,
        "quality": "valid",
        "source_record_count": 1,
        "provider_timestamp_raw": "1761955200",
        "provider_timestamp_interpreted": datetime(2025, 11, 1, 0, 0, tzinfo=UTC),
    }
    conn = _SpyConn(meta_row=_meta_row(), candle_rows=[tampered_row])
    res = CatalogueAndQueryPort().read_candles(
        conn,  # type: ignore[arg-type]
        CandleQueryRequest(
            storage_key="a" * 64,
            start=datetime(2025, 11, 1, 0, 0, tzinfo=UTC),
            end=datetime(2025, 11, 1, 0, 5, tzinfo=UTC),
        ),
    )
    assert res.status == QueryStatus.INTEGRITY_FAILED
    assert res.error_code == "PRICE_FIDELITY_MISMATCH"


def test_rev01_rejects_boundary_crossing_and_interior_missing_minute() -> None:
    port = CatalogueAndQueryPort()

    # 1. Boundary-crossing range (starts inside, ends past coverage_end) denied before candle read
    conn_boundary = _SpyConn(meta_row=_meta_row(), forbid_candle_read=True)
    res_boundary = port.read_candles(
        conn_boundary,  # type: ignore[arg-type]
        CandleQueryRequest(
            storage_key="a" * 64,
            start=datetime(2025, 11, 1, 0, 5, tzinfo=UTC),
            end=datetime(2025, 11, 1, 0, 15, tzinfo=UTC),
        ),
    )
    assert res_boundary.status == QueryStatus.ABSENT_COVERAGE
    assert res_boundary.error_code == "RANGE_OUTSIDE_COVERAGE"

    # 2. Interior missing minute (3-minute request with minute 1 missing) fails closed
    rows = [
        {
            "bucket_start": datetime(2025, 11, 1, 0, m, tzinfo=UTC),
            "open": Decimal("100.00"),
            "open_text": "100.00",
            "high": Decimal("101.00"),
            "high_text": "101.00",
            "low": Decimal("99.00"),
            "low_text": "99.00",
            "close": Decimal("100.50"),
            "close_text": "100.50",
            "volume": 10,
            "quality": "valid",
            "source_record_count": 1,
            "provider_timestamp_raw": "1761955200",
            "provider_timestamp_interpreted": datetime(2025, 11, 1, 0, m, tzinfo=UTC),
        }
        for m in (0, 2)
    ]
    conn_gap = _SpyConn(meta_row=_meta_row(), candle_rows=rows)
    res_gap = port.read_candles(
        conn_gap,  # type: ignore[arg-type]
        CandleQueryRequest(
            storage_key="a" * 64,
            start=datetime(2025, 11, 1, 0, 0, tzinfo=UTC),
            end=datetime(2025, 11, 1, 0, 3, tzinfo=UTC),
        ),
    )
    assert res_gap.status == QueryStatus.ABSENT_COVERAGE
    assert res_gap.error_code == "INCOMPLETE_COVERAGE_GRID"


def test_rev02_validates_qualification_against_manifest_limitations_before_candle_read() -> None:
    port = CatalogueAndQueryPort()
    req = CandleQueryRequest(
        storage_key="a" * 64,
        start=datetime(2025, 11, 1, 0, 0, tzinfo=UTC),
        end=datetime(2025, 11, 1, 0, 5, tzinfo=UTC),
    )

    # 1. Stored FICTIONAL contradicts UNQUALIFIED_HISTORICAL_METADATA limitation -> INTEGRITY_FAILED
    bad_meta = _meta_row(
        qualification_status="FICTIONAL",
        manifest={
            "provider": "fixture",
            "canonicalisation_version": "fictional-orchestrator-v1",
            "limitations": ["UNQUALIFIED_HISTORICAL_METADATA"],
        },
    )
    conn_bad = _SpyConn(meta_row=bad_meta, forbid_candle_read=True)
    res_bad = port.read_candles(conn_bad, req)  # type: ignore[arg-type]
    assert res_bad.status == QueryStatus.INTEGRITY_FAILED
    assert res_bad.error_code == "QUALIFICATION_LIMITATION_MISMATCH"

    # 2. Stored UNQUALIFIED_HISTORICAL_METADATA with default FICTIONAL -> QUALIFICATION_FAILED
    unq_meta = _meta_row(
        qualification_status="UNQUALIFIED_HISTORICAL_METADATA",
        manifest={
            "provider": "fixture",
            "canonicalisation_version": "fictional-orchestrator-v1",
            "limitations": ["UNQUALIFIED_HISTORICAL_METADATA"],
        },
    )
    conn_unq = _SpyConn(meta_row=unq_meta, forbid_candle_read=True)
    res_unq = port.read_candles(conn_unq, req)  # type: ignore[arg-type]
    assert res_unq.status == QueryStatus.QUALIFICATION_FAILED
    assert res_unq.error_code == "QUALIFICATION_MISMATCH"
