"""Fictional mock-HTTP unit tests for DeltaIndiaHistoricalAdapter (SF-510 / S1)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest

from signalforge.adapters.delta_india.historical_adapter import (
    FICTIONAL_ADAPTER,
    FICTIONAL_PROVIDER,
    AcquisitionStatus,
    DeltaIndiaHistoricalAdapter,
    HistoricalAcquisitionRequest,
    MockHttpResponse,
    TrustedAcquisitionPolicy,
)


def _product_body(symbol: str = "BTCUSD") -> bytes:
    return json.dumps(
        {
            "success": True,
            "result": {
                "id": 27,
                "symbol": symbol,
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


def _make_request(
    custody_dir: Path,
    *,
    start: datetime = datetime(2025, 11, 1, 0, 0, tzinfo=UTC),
    end: datetime = datetime(2025, 11, 1, 0, 10, tzinfo=UTC),
    chunk_minutes: int = 5,
    classification: str = "FICTIONAL",
    provider: str = FICTIONAL_PROVIDER,
    logical_instrument_id: str = "SYNTH_DELTA:BTCUSD",
    refresh_reason: str | None = None,
    refresh_id: str | None = None,
) -> HistoricalAcquisitionRequest:
    return HistoricalAcquisitionRequest(
        logical_instrument_id=logical_instrument_id,
        provider_symbol="BTCUSD",
        provider=provider,
        interval_minutes=1,
        requested_start=start,
        requested_end=end,
        classification=classification,
        raw_custody_dir=custody_dir,
        chunk_minutes=chunk_minutes,
        refresh_reason=refresh_reason,
        refresh_id=refresh_id,
    )


def _mock_transport(calls: list[str]):
    def _transport(url: str) -> MockHttpResponse:
        calls.append(url)
        parsed = urlparse(url)
        if parsed.path.startswith("/v2/products/"):
            return MockHttpResponse(200, _product_body())
        qs = parse_qs(parsed.query)
        return MockHttpResponse(200, _candles_body(int(qs["start"][0]), int(qs["end"][0])))

    return _transport


def test_happy_path_and_idempotent_repeat_zero_http(tmp_path: Path) -> None:
    calls: list[str] = []
    adapter = DeltaIndiaHistoricalAdapter(
        transport=_mock_transport(calls),
        authorised_custody_root=tmp_path,
        clock=lambda: datetime(2026, 1, 1, 0, 0, tzinfo=UTC),
    )
    req = _make_request(tmp_path / "custody")

    first = adapter.acquire(req)
    assert first.status == AcquisitionStatus.ACQUIRED
    assert first.classification == "FICTIONAL"
    assert first.provider == FICTIONAL_PROVIDER
    assert first.adapter == FICTIONAL_ADAPTER
    assert first.chunks_total == 2
    assert first.chunks_acquired == 2
    assert first.chunks_reused == 0
    assert len(calls) == 3  # product + 2 chunks
    assert {"preflight_ms", "metadata_verify_ms", "fetch_ms", "total_ms"} <= set(first.timings_ms)

    # Exact repeat makes zero HTTP calls and reuses all chunks.
    calls.clear()
    repeat = adapter.acquire(req)
    assert repeat.status == AcquisitionStatus.ALREADY_ACQUIRED
    assert repeat.acquisition_plan_id == first.acquisition_plan_id
    assert repeat.chunks_acquired == 0
    assert repeat.chunks_reused == 2
    assert calls == []


@pytest.mark.parametrize(
    ("overrides", "expected_status"),
    [
        ({"classification": "AUTHENTIC"}, AcquisitionStatus.ACCESS_DENIED),
        ({"provider": "delta-india"}, AcquisitionStatus.ACCESS_DENIED),
        ({"logical_instrument_id": "DELTA_INDIA:BTCUSD"}, AcquisitionStatus.ACCESS_DENIED),
        (
            {
                "start": datetime(2026, 6, 30, 23, 55, tzinfo=UTC),
                "end": datetime(2026, 7, 1, 0, 5, tzinfo=UTC),
            },
            AcquisitionStatus.ACCESS_DENIED,
        ),
        (
            {
                "start": datetime(2026, 7, 1, 0, 0, tzinfo=UTC),
                "end": datetime(2026, 7, 1, 0, 10, tzinfo=UTC),
            },
            AcquisitionStatus.ACCESS_DENIED,
        ),
    ],
)
def test_zero_io_on_denied_preflight(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    overrides: dict[str, Any],
    expected_status: AcquisitionStatus,
) -> None:
    def fail_http(_url: str) -> MockHttpResponse:
        pytest.fail("HTTP transport must not be called when preflight denies request")

    def fail_mkdir(self: Path, *_a: Any, **_kw: Any) -> None:
        pytest.fail(f"Filesystem mkdir must not be called on denied preflight: {self}")

    monkeypatch.setattr(Path, "mkdir", fail_mkdir)
    adapter = DeltaIndiaHistoricalAdapter(
        transport=fail_http, authorised_custody_root=tmp_path
    )
    req = _make_request(tmp_path / "custody", **overrides)
    res = adapter.acquire(req)
    assert res.status == expected_status
    assert res.acquisition_plan_id is None
    assert res.custody_dir is None


def test_zero_io_on_protected_signalforge_data_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_http(_url: str) -> MockHttpResponse:
        pytest.fail("HTTP transport must not be called for protected custody path")

    monkeypatch.setattr(Path, "mkdir", lambda *_a, **_kw: pytest.fail("mkdir called"))
    adapter = DeltaIndiaHistoricalAdapter(
        transport=fail_http, authorised_custody_root=tmp_path
    )
    req = _make_request(tmp_path / ".signalforge-data" / "custody")
    res = adapter.acquire(req)
    assert res.status == AcquisitionStatus.ACCESS_DENIED
    assert res.error_code == "PROTECTED_CUSTODY_PATH"


def test_interruption_and_resumable_acquisition(tmp_path: Path) -> None:
    calls: list[str] = []
    fail_second_chunk = {"active": True}

    def flaky_transport(url: str) -> MockHttpResponse:
        calls.append(url)
        parsed = urlparse(url)
        if parsed.path.startswith("/v2/products/"):
            return MockHttpResponse(200, _product_body())
        qs = parse_qs(parsed.query)
        start_epoch = int(qs["start"][0])
        end_epoch = int(qs["end"][0])
        if fail_second_chunk["active"] and start_epoch > int(
            datetime(2025, 11, 1, 0, 0, tzinfo=UTC).timestamp()
        ):
            return MockHttpResponse(503, b"service unavailable")
        return MockHttpResponse(200, _candles_body(start_epoch, end_epoch))

    adapter = DeltaIndiaHistoricalAdapter(
        transport=flaky_transport,
        authorised_custody_root=tmp_path,
        policy=TrustedAcquisitionPolicy(max_retries=1),
    )
    req = _make_request(tmp_path / "custody")

    partial = adapter.acquire(req)
    assert partial.status == AcquisitionStatus.INCOMPLETE_ACQUISITION
    assert partial.chunks_acquired == 1
    assert partial.retries_performed == 1

    # Resume after outage: chunk 0 is reused, only chunk 1 is fetched.
    fail_second_chunk["active"] = False
    calls.clear()
    resumed = adapter.acquire(req)
    assert resumed.status == AcquisitionStatus.ACQUIRED
    assert resumed.chunks_reused == 1
    assert resumed.chunks_acquired == 1
    assert len(calls) == 1


def test_bounded_retry_on_429_and_fail_closed_on_401_and_schema_drift(tmp_path: Path) -> None:
    attempts = {"n": 0}
    sleeps: list[float] = []

    def retry_then_ok(url: str) -> MockHttpResponse:
        parsed = urlparse(url)
        if parsed.path.startswith("/v2/products/"):
            return MockHttpResponse(200, _product_body())
        attempts["n"] += 1
        if attempts["n"] <= 2:
            return MockHttpResponse(429, b"rate limited")
        qs = parse_qs(parsed.query)
        return MockHttpResponse(200, _candles_body(int(qs["start"][0]), int(qs["end"][0])))

    adapter = DeltaIndiaHistoricalAdapter(
        transport=retry_then_ok,
        authorised_custody_root=tmp_path,
        sleep_fn=sleeps.append,
    )
    res = adapter.acquire(
        _make_request(tmp_path / "c1", end=datetime(2025, 11, 1, 0, 5, tzinfo=UTC))
    )
    assert res.status == AcquisitionStatus.ACQUIRED
    assert res.retries_performed == 2
    assert len(sleeps) == 2

    # HTTP 401 fails closed immediately with 0 retries.
    auth_calls = {"n": 0}

    def auth_fail(_url: str) -> MockHttpResponse:
        auth_calls["n"] += 1
        return MockHttpResponse(401, b"unauthorized")

    denied = DeltaIndiaHistoricalAdapter(
        transport=auth_fail, authorised_custody_root=tmp_path
    ).acquire(_make_request(tmp_path / "c2"))
    assert denied.status == AcquisitionStatus.ACCESS_DENIED
    assert denied.retries_performed == 0
    assert auth_calls["n"] == 1

    # Schema drift fails closed with VALIDATION_FAILED.
    def bad_schema(url: str) -> MockHttpResponse:
        if "/v2/products/" in url:
            return MockHttpResponse(200, _product_body())
        return MockHttpResponse(200, b'{"success": true, "result": "not-a-list"}')

    drift = DeltaIndiaHistoricalAdapter(
        transport=bad_schema, authorised_custody_root=tmp_path
    ).acquire(_make_request(tmp_path / "c3"))
    assert drift.status == AcquisitionStatus.VALIDATION_FAILED
    assert drift.error_code == "CANDLE_SCHEMA_DRIFT"


def test_tamper_and_conflict_rejection_and_explicit_refresh(tmp_path: Path) -> None:
    calls: list[str] = []
    adapter = DeltaIndiaHistoricalAdapter(
        transport=_mock_transport(calls), authorised_custody_root=tmp_path
    )
    req = _make_request(tmp_path / "custody")

    first = adapter.acquire(req)
    assert first.status == AcquisitionStatus.ACQUIRED
    assert first.custody_dir is not None

    # Explicit refresh creates a brand-new custody directory without touching the original.
    refresh_req = _make_request(
        tmp_path / "custody",
        refresh_reason="provider restatement",
        refresh_id="r1",
    )
    refreshed = adapter.acquire(refresh_req)
    assert refreshed.status == AcquisitionStatus.ACQUIRED
    assert refreshed.custody_dir != first.custody_dir
    assert refreshed.custody_dir is not None and refreshed.custody_dir.exists()

    # Duplicate refresh_id with identical reason is idempotent (ALREADY_ACQUIRED).
    dup_refresh = adapter.acquire(refresh_req)
    assert dup_refresh.status == AcquisitionStatus.ALREADY_ACQUIRED

    # Duplicate refresh_id with conflicting refresh_reason fails closed (CONFLICT_REJECTED).
    conflicting_refresh = _make_request(
        tmp_path / "custody",
        refresh_reason="different reason",
        refresh_id="r1",
    )
    conflict = adapter.acquire(conflicting_refresh)
    assert conflict.status == AcquisitionStatus.CONFLICT_REJECTED
    assert conflict.error_code == "CONFLICTING_PLAN_FILE"

    # Tampering raw chunk bytes fails closed with INTEGRITY_FAILED.
    chunk0 = first.custody_dir / "chunk-000000.json"
    chunk0.write_bytes(chunk0.read_bytes() + b" ")
    tampered = adapter.acquire(req)
    assert tampered.status == AcquisitionStatus.INTEGRITY_FAILED
    assert tampered.error_code == "RAW_DIGEST_MISMATCH"


def test_rev01_non_overridable_fictional_policy_and_transport_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import socket

    with pytest.raises(ValueError, match="fictional-only"):
        TrustedAcquisitionPolicy(allowed_classification="AUTHENTIC")
    with pytest.raises(ValueError, match="fictional mock provider"):
        TrustedAcquisitionPolicy(allowed_provider="delta-india")
    with pytest.raises(ValueError, match="native 1m"):
        TrustedAcquisitionPolicy(allowed_interval_minutes=frozenset({5}))
    with pytest.raises(ValueError, match="sealed OOS"):
        TrustedAcquisitionPolicy(forbidden_windows=())
    with pytest.raises(ValueError, match="isolated base URL"):
        DeltaIndiaHistoricalAdapter(
            transport=lambda _u: MockHttpResponse(200, b"{}"),
            authorised_custody_root=tmp_path,
            api_base_url="https://api.india.delta.exchange",
        )
    # Prove offline fictional transport never touches live sockets.
    monkeypatch.setattr(
        socket, "create_connection", lambda *_a, **_kw: pytest.fail("live socket called")
    )
    calls: list[str] = []
    res = DeltaIndiaHistoricalAdapter(
        transport=_mock_transport(calls), authorised_custody_root=tmp_path
    ).acquire(_make_request(tmp_path / "offline"))
    assert res.status == AcquisitionStatus.ACQUIRED


def test_rev02_rejects_symlink_and_escape_outside_authorised_root(tmp_path: Path) -> None:
    authorised = tmp_path / "authorised_root"
    authorised.mkdir()
    outside = tmp_path / "outside_root"
    outside.mkdir()

    adapter = DeltaIndiaHistoricalAdapter(
        transport=lambda _u: pytest.fail("HTTP must not be called on custody escape"),
        authorised_custody_root=authorised,
    )
    escaped = adapter.acquire(_make_request(outside / "custody"))
    assert escaped.status == AcquisitionStatus.ACCESS_DENIED
    assert escaped.error_code == "CUSTODY_ESCAPE_DENIED"

    protected = tmp_path / ".signalforge-data" / "custody"
    protected.mkdir(parents=True)
    alias = authorised / "safe_alias"
    alias.symlink_to(protected)
    sym = adapter.acquire(_make_request(alias))
    assert sym.status == AcquisitionStatus.ACCESS_DENIED
    assert sym.error_code == "SYMLINK_CUSTODY_DENIED"


def test_rev03_rejects_sidecar_endpoint_or_naive_acquired_at_before_raw_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    adapter = DeltaIndiaHistoricalAdapter(
        transport=_mock_transport(calls), authorised_custody_root=tmp_path
    )
    req = _make_request(tmp_path / "custody")
    first = adapter.acquire(req)
    assert first.status == AcquisitionStatus.ACQUIRED
    assert first.custody_dir is not None

    meta_path = first.custody_dir / "chunk-000000.meta.json"
    raw_path = first.custody_dir / "chunk-000000.json"
    original_read_bytes = Path.read_bytes

    def fail_raw_read(self: Path) -> bytes:
        if self == raw_path:
            pytest.fail("Raw chunk bytes must not be read when sidecar fails validation")
        return original_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", fail_raw_read)

    # 1. Non-object JSON sidecar rejected before raw read.
    meta_path.write_text("[]", encoding="utf-8")
    bad_struct = adapter.acquire(req)
    assert bad_struct.status == AcquisitionStatus.INTEGRITY_FAILED
    assert bad_struct.error_code == "INVALID_SIDECAR_STRUCTURE"

    # 2. Naive acquired_at rejected before raw read.
    meta_path.write_text(json.dumps({"acquired_at": "2026-01-01T00:00:00"}), encoding="utf-8")
    naive = adapter.acquire(req)
    assert naive.status == AcquisitionStatus.INTEGRITY_FAILED
    assert naive.error_code == "INVALID_SIDECAR_ACQUIRED_AT"


def test_rev04_rejects_out_of_window_incomplete_or_off_grid_chunks_without_saving(
    tmp_path: Path,
) -> None:
    # 1. Out-of-window candle rejected before writing custody.
    def oow_transport(url: str) -> MockHttpResponse:
        if "/v2/products/" in url:
            return MockHttpResponse(200, _product_body())
        qs = parse_qs(urlparse(url).query)
        start_epoch = int(qs["start"][0]) - 60
        return MockHttpResponse(200, _candles_body(start_epoch, int(qs["end"][0])))

    oow_res = DeltaIndiaHistoricalAdapter(
        transport=oow_transport, authorised_custody_root=tmp_path
    ).acquire(_make_request(tmp_path / "c_oow"))
    assert oow_res.status == AcquisitionStatus.VALIDATION_FAILED
    assert oow_res.error_code == "OUT_OF_WINDOW_CANDLES"
    assert oow_res.custody_dir is not None
    assert not (oow_res.custody_dir / "chunk-000000.json").exists()

    # 2. Off-minute-grid candle (e.g., +30s offset, same unique count) rejected before saving.
    def off_grid_transport(url: str) -> MockHttpResponse:
        if "/v2/products/" in url:
            return MockHttpResponse(200, _product_body())
        qs = parse_qs(urlparse(url).query)
        start_epoch = int(qs["start"][0])
        rows = [
            {
                "time": start_epoch + i * 60 + 30,
                "open": 100.0,
                "high": 101.0,
                "low": 99.0,
                "close": 100.5,
                "volume": 10,
            }
            for i in range(5)
        ]
        return MockHttpResponse(200, json.dumps({"success": True, "result": rows}).encode("utf-8"))

    off_res = DeltaIndiaHistoricalAdapter(
        transport=off_grid_transport, authorised_custody_root=tmp_path
    ).acquire(_make_request(tmp_path / "c_off"))
    assert off_res.status == AcquisitionStatus.INCOMPLETE_ACQUISITION
    assert off_res.error_code == "INCOMPLETE_CHUNK_COVERAGE"
    assert off_res.custody_dir is not None
    assert not (off_res.custody_dir / "chunk-000000.json").exists()


def test_rev05_interrupted_refresh_recovers_deterministically(tmp_path: Path) -> None:
    fail_second = {"active": True}

    def flaky_refresh_transport(url: str) -> MockHttpResponse:
        parsed = urlparse(url)
        if parsed.path.startswith("/v2/products/"):
            return MockHttpResponse(200, _product_body())
        qs = parse_qs(parsed.query)
        start_epoch = int(qs["start"][0])
        end_epoch = int(qs["end"][0])
        if fail_second["active"] and start_epoch > int(
            datetime(2025, 11, 1, 0, 0, tzinfo=UTC).timestamp()
        ):
            return MockHttpResponse(503, b"temporary outage")
        return MockHttpResponse(200, _candles_body(start_epoch, end_epoch))

    adapter = DeltaIndiaHistoricalAdapter(
        transport=flaky_refresh_transport,
        authorised_custody_root=tmp_path,
        policy=TrustedAcquisitionPolicy(max_retries=0),
    )
    refresh_req = _make_request(
        tmp_path / "custody",
        refresh_reason="interrupted refresh test",
        refresh_id="r2",
    )
    partial = adapter.acquire(refresh_req)
    assert partial.status == AcquisitionStatus.INCOMPLETE_ACQUISITION
    assert partial.chunks_acquired == 1

    fail_second["active"] = False
    resumed = adapter.acquire(refresh_req)
    assert resumed.status == AcquisitionStatus.ACQUIRED
    assert resumed.chunks_reused == 1
    assert resumed.chunks_acquired == 1
