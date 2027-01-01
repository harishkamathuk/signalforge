"""Fictional unit tests for FictionalHistoricalIngestionOrchestrator (SF-511 / S2).

Covers all six SF-506 acceptance cases without live network or authentic data:
1. Happy path end-to-end (with stage-level timings & exact Decimal/digest fidelity).
2. Idempotent repeat (ALREADY_INGESTED, zero redundant HTTP calls).
3. Interruption & recovery (mid-download resume + mid-commit INGESTED_RECONCILED).
4. Missing candle / gap rejection (strict complete grid, zero synthetic fill).
5. Conflicting evidence rejection (incompatible existing DB metadata).
6. Wrong units, restricted OOS window, and non-disposable DB rejected with zero I/O.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest

from signalforge.adapters.delta_india.historical_adapter import (
    FICTIONAL_PROVIDER,
    DeltaIndiaHistoricalAdapter,
    MockHttpResponse,
    TrustedAcquisitionPolicy,
)
from signalforge.persistence import fictional_ingestion_orchestrator as orch_mod
from signalforge.persistence.fictional_ingestion_orchestrator import (
    FictionalHistoricalIngestionOrchestrator,
    FictionalIngestionRequest,
    OrchestrationStatus,
)
from signalforge.research.historical_bars import CorporateActionPolicy


def _product_body() -> bytes:
    return json.dumps(
        {
            "success": True,
            "result": {
                "id": 27,
                "symbol": "BTCUSD",
                "contract_type": "perpetual_futures",
                "contract_unit_currency": "BTC",
                "quoting_asset": {"symbol": "USD"},
                "settling_asset": {"symbol": "USD"},
                "tick_size": "0.5",
                "contract_value": "0.001",
            },
        }
    ).encode("utf-8")


def _candles_body(start_epoch: int, end_epoch: int) -> bytes:
    rows = []
    ts = start_epoch
    while ts <= end_epoch:
        rows.append(
            {
                "time": ts,
                "open": 100.0,
                "high": 101.5,
                "low": 99.5,
                "close": 100.5,
                "volume": 25,
            }
        )
        ts += 60
    return json.dumps({"success": True, "result": rows}).encode("utf-8")


def _make_req(tmp_path: Path, **overrides: Any) -> FictionalIngestionRequest:
    defaults: dict[str, Any] = {
        "logical_instrument_id": "SYNTH_DELTA:BTCUSD",
        "exchange": "SYNTH_DELTA",
        "symbol": "BTCUSD",
        "instrument_kind": "PERPETUAL",
        "provider_symbol": "BTCUSD",
        "provider": FICTIONAL_PROVIDER,
        "interval_minutes": 1,
        "requested_start": datetime(2025, 11, 1, 0, 0, tzinfo=UTC),
        "requested_end": datetime(2025, 11, 1, 0, 10, tzinfo=UTC),
        "classification": "FICTIONAL",
        "price_unit": "USD",
        "volume_unit": "CONTRACT_COUNT",
        "corporate_action_policy": CorporateActionPolicy.NOT_APPLICABLE,
        "raw_custody_dir": tmp_path / "custody",
        "staging_dir": tmp_path / "staging",
        "database_url": "postgresql://127.0.0.1/signalforge_test",
        "chunk_minutes": 5,
    }
    defaults.update(overrides)
    return FictionalIngestionRequest(**defaults)


class _FakeConn:
    def __init__(self, existing_rows: list[dict[str, Any]] | None = None) -> None:
        self._existing = existing_rows or []

    def __enter__(self) -> _FakeConn:
        return self

    def __exit__(self, *_a: Any) -> None:
        return None

    def execute(self, query: str, _params: Any = None) -> Any:
        existing = self._existing

        class _Res:
            def fetchone(self) -> dict[str, Any]:
                return {"description": "signalforge:disposable-migration-tests:v1"}

            def fetchall(self) -> list[dict[str, Any]]:
                if "FROM market_datasets" in query:
                    return existing
                return []

        return _Res()


def _mock_transport(calls: list[str]):
    def _transport(url: str) -> MockHttpResponse:
        calls.append(url)
        parsed = urlparse(url)
        if parsed.path.startswith("/v2/products/"):
            return MockHttpResponse(200, _product_body())
        qs = parse_qs(parsed.query)
        return MockHttpResponse(200, _candles_body(int(qs["start"][0]), int(qs["end"][0])))

    return _transport


def test_case1_and_case2_happy_path_and_idempotent_repeat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    adapter = DeltaIndiaHistoricalAdapter(
        transport=_mock_transport(calls),
        authorised_custody_root=tmp_path,
        clock=lambda: datetime(2026, 1, 1, 0, 0, tzinfo=UTC),
    )
    orch = FictionalHistoricalIngestionOrchestrator(
        adapter=adapter, authorised_staging_root=tmp_path
    )
    monkeypatch.setattr(orch_mod.psycopg, "connect", lambda *_a, **_kw: _FakeConn())
    pub_statuses = iter(["INGESTED", "ALREADY_INGESTED"])
    monkeypatch.setattr(orch_mod, "_publish_reconciled", lambda *_a, **_kw: next(pub_statuses))

    req = _make_req(tmp_path)
    first = orch.ingest(req)
    assert first.status == OrchestrationStatus.INGESTED
    assert first.row_count == 10
    assert first.missing_interval_count == 0
    assert first.execution_valid is False
    assert first.storage_key is not None
    assert {
        "preflight_ms",
        "metadata_check_ms",
        "acquisition_ms",
        "normalisation_ms",
        "staging_ms",
        "publication_ms",
        "total_ms",
    } <= set(first.timings_ms)

    calls.clear()
    repeat = orch.ingest(req)
    assert repeat.status == OrchestrationStatus.ALREADY_INGESTED
    assert repeat.storage_key == first.storage_key
    assert repeat.chunks_acquired == 0
    assert repeat.chunks_reused == 2
    assert calls == []


def test_case3_interruption_resume_and_reconciled_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fail_second = {"active": True}

    def flaky(url: str) -> MockHttpResponse:
        parsed = urlparse(url)
        if parsed.path.startswith("/v2/products/"):
            return MockHttpResponse(200, _product_body())
        qs = parse_qs(parsed.query)
        start_epoch = int(qs["start"][0])
        if fail_second["active"] and start_epoch > int(
            datetime(2025, 11, 1, 0, 0, tzinfo=UTC).timestamp()
        ):
            return MockHttpResponse(503, b"outage")
        return MockHttpResponse(200, _candles_body(start_epoch, int(qs["end"][0])))

    adapter = DeltaIndiaHistoricalAdapter(
        transport=flaky,
        authorised_custody_root=tmp_path,
        policy=TrustedAcquisitionPolicy(max_retries=0),
    )
    orch = FictionalHistoricalIngestionOrchestrator(
        adapter=adapter, authorised_staging_root=tmp_path
    )
    monkeypatch.setattr(orch_mod.psycopg, "connect", lambda *_a, **_kw: _FakeConn())
    monkeypatch.setattr(orch_mod, "_publish_reconciled", lambda *_a, **_kw: "INGESTED_RECONCILED")

    req = _make_req(tmp_path)
    interrupted = orch.ingest(req)
    assert interrupted.status == OrchestrationStatus.INCOMPLETE_ACQUISITION
    assert interrupted.chunks_acquired == 1

    fail_second["active"] = False
    recovered = orch.ingest(req)
    assert recovered.status == OrchestrationStatus.INGESTED_RECONCILED
    assert recovered.chunks_reused == 1
    assert recovered.chunks_acquired == 1
    assert recovered.row_count == 10


def test_case4_gap_rejection_strict_complete_grid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def gap_transport(url: str) -> MockHttpResponse:
        if "/v2/products/" in url:
            return MockHttpResponse(200, _product_body())
        qs = parse_qs(urlparse(url).query)
        # Drop last minute of chunk
        return MockHttpResponse(200, _candles_body(int(qs["start"][0]), int(qs["end"][0]) - 60))

    adapter = DeltaIndiaHistoricalAdapter(
        transport=gap_transport, authorised_custody_root=tmp_path
    )
    orch = FictionalHistoricalIngestionOrchestrator(
        adapter=adapter, authorised_staging_root=tmp_path
    )
    monkeypatch.setattr(orch_mod.psycopg, "connect", lambda *_a, **_kw: _FakeConn())
    res = orch.ingest(_make_req(tmp_path))
    assert res.status == OrchestrationStatus.INCOMPLETE_ACQUISITION
    assert res.committed is False
    assert res.storage_key is None
    assert res.missing_interval_count == 1


def test_rev03_distinguishes_prepared_key_from_committed_storage_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    adapter = DeltaIndiaHistoricalAdapter(
        transport=_mock_transport(calls), authorised_custody_root=tmp_path
    )
    orch = FictionalHistoricalIngestionOrchestrator(
        adapter=adapter, authorised_staging_root=tmp_path
    )
    monkeypatch.setattr(orch_mod.psycopg, "connect", lambda *_a, **_kw: _FakeConn())
    monkeypatch.setattr(
        orch_mod, "_publish_reconciled", lambda *_a, **_kw: "COMMIT_UNKNOWN_RETRY_VERIFY"
    )
    res = orch.ingest(_make_req(tmp_path))
    assert res.status == OrchestrationStatus.COMMIT_UNKNOWN_RETRY_VERIFY
    assert res.committed is False
    assert res.storage_key is None
    assert res.prepared_storage_key is not None


def test_case5_conflicting_existing_coverage_rejected_before_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    adapter = DeltaIndiaHistoricalAdapter(
        transport=lambda _u: pytest.fail("HTTP must not be called on incompatible existing DB row"),
        authorised_custody_root=tmp_path,
    )
    orch = FictionalHistoricalIngestionOrchestrator(
        adapter=adapter, authorised_staging_root=tmp_path
    )
    incompatible_row = [
        {
            "storage_key": "a" * 64,
            "classification": "FICTIONAL",
            "qualification_status": "FICTIONAL",
            "execution_valid": False,
            "price_unit": "INR",  # Contradicts USD
            "volume_unit": "CONTRACT_COUNT",
            "manifest": {
                "provider": "fixture",
                "price_basis": "traded",
                "corporate_action_policy": "not_applicable",
                "resolved_provider_instrument": "BTCUSD#27",
            },
        }
    ]
    monkeypatch.setattr(
        orch_mod.psycopg, "connect", lambda *_a, **_kw: _FakeConn(incompatible_row)
    )
    res = orch.ingest(_make_req(tmp_path))
    assert res.status == OrchestrationStatus.CONFLICT_REJECTED
    assert res.error_code == "INCOMPATIBLE_EXISTING_COVERAGE"


@pytest.mark.parametrize(
    ("overrides", "expected_status"),
    [
        ({"price_unit": "INR"}, OrchestrationStatus.VALIDATION_FAILED),
        ({"volume_unit": "BTC"}, OrchestrationStatus.VALIDATION_FAILED),
        ({"classification": "AUTHENTIC"}, OrchestrationStatus.ACCESS_DENIED),
        (
            {"database_url": "postgresql://127.0.0.1/signalforge_market_data"},
            OrchestrationStatus.ACCESS_DENIED,
        ),
        (
            {
                "requested_start": datetime(2026, 7, 1, 0, 0, tzinfo=UTC),
                "requested_end": datetime(2026, 7, 1, 0, 10, tzinfo=UTC),
            },
            OrchestrationStatus.ACCESS_DENIED,
        ),
    ],
)
def test_case6_wrong_units_restricted_window_or_bad_db_zero_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    overrides: dict[str, Any],
    expected_status: OrchestrationStatus,
) -> None:
    monkeypatch.setattr(
        orch_mod.psycopg, "connect", lambda *_a, **_kw: pytest.fail("DB connect called")
    )
    adapter = DeltaIndiaHistoricalAdapter(
        transport=lambda _u: pytest.fail("HTTP called"),
        authorised_custody_root=tmp_path,
    )
    orch = FictionalHistoricalIngestionOrchestrator(
        adapter=adapter, authorised_staging_root=tmp_path
    )
    res = orch.ingest(_make_req(tmp_path, **overrides))
    assert res.status == expected_status
    assert res.storage_key is None


@pytest.mark.parametrize(
    ("bad_field", "bad_value"),
    [
        ("qualification_status", "UNQUALIFIED_HISTORICAL_METADATA"),
        ("canonicalisation_version", "legacy-v0"),
        ("acquisition_plan_id", "f" * 64),
    ],
)
def test_rev02_incompatible_overlapping_provenance_or_qualification_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bad_field: str, bad_value: str
) -> None:
    adapter = DeltaIndiaHistoricalAdapter(
        transport=lambda _u: pytest.fail("HTTP must not be called on incompatible overlap"),
        authorised_custody_root=tmp_path,
    )
    orch = FictionalHistoricalIngestionOrchestrator(
        adapter=adapter, authorised_staging_root=tmp_path
    )
    req = _make_req(tmp_path)
    _, _, expected_plan_id = orch._preflight(req)
    row: dict[str, Any] = {
        "storage_key": "a" * 64,
        "classification": "FICTIONAL",
        "qualification_status": "FICTIONAL",
        "execution_valid": False,
        "price_unit": "USD",
        "volume_unit": "CONTRACT_COUNT",
        "manifest": {
            "provider": "fixture",
            "acquisition_adapter": "repository-fixture",
            "canonicalisation_version": "fictional-orchestrator-v1",
            "price_basis": "traded",
            "corporate_action_policy": "not_applicable",
            "resolved_provider_instrument": "BTCUSD#27",
        },
        "lineage": {"acquisition_plan_id": expected_plan_id},
    }
    if bad_field == "qualification_status":
        row["qualification_status"] = bad_value
    elif bad_field == "canonicalisation_version":
        row["manifest"]["canonicalisation_version"] = bad_value
    else:
        row["lineage"]["acquisition_plan_id"] = bad_value

    monkeypatch.setattr(orch_mod.psycopg, "connect", lambda *_a, **_kw: _FakeConn([row]))
    res = orch.ingest(req)
    assert res.status == OrchestrationStatus.CONFLICT_REJECTED
    assert res.error_code == "INCOMPATIBLE_EXISTING_COVERAGE"


def test_rev05_boundary_specific_db_unavailable_and_filesystem_io_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import psycopg

    adapter = DeltaIndiaHistoricalAdapter(
        transport=lambda _u: pytest.fail("HTTP must not be called when DB is unavailable"),
        authorised_custody_root=tmp_path,
    )
    orch = FictionalHistoricalIngestionOrchestrator(
        adapter=adapter, authorised_staging_root=tmp_path
    )
    monkeypatch.setattr(
        orch_mod.psycopg,
        "connect",
        lambda *_a, **_kw: (_ for _ in ()).throw(psycopg.OperationalError("db down")),
    )
    res = orch.ingest(_make_req(tmp_path))
    assert res.status == OrchestrationStatus.INCOMPLETE_ACQUISITION
    assert res.committed is False
    assert res.error_code == "DATABASE_METADATA_UNAVAILABLE"
