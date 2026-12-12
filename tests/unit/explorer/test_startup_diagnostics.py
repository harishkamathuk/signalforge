"""Synthetic launcher failure injection; no original controls or sources."""

import io
import json
import os
import signal
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import sf335_local_explorer as launcher
from signalforge.explorer import authority
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.diagnostics import (
    AdmissionAbort,
    Category,
    OperationalFailure,
    Stage,
    StartupDiagnostics,
)
from signalforge.explorer.startup import wait_for_frontend

SECRET = "/private/source/secret-id price=123 token=do-not-log"


def test_journal_preserves_stages_and_suppresses_payload(tmp_path):
    root = tmp_path / "control"
    root.mkdir(mode=0o700)
    console = io.StringIO()
    diagnostic = StartupDiagnostics(console)
    diagnostic.open(root)
    with diagnostic.stage(Stage.SOFTWARE):
        pass
    with pytest.raises(OperationalFailure) as failure, diagnostic.stage(Stage.EVIDENCE):
        raise ValueError(SECRET)
    diagnostic.close()
    path, = root.glob("*.jsonl")
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert rows[-1]["category"] == "EVIDENCE_VALIDATION"
    assert rows[1]["status"] == "COMPLETE"
    assert rows[1]["wall_seconds"] >= 0 and rows[1]["python_cpu_seconds"] >= 0
    assert rows[-1]["peak_rss_kib"] > 0
    assert failure.value.category == Category.EVIDENCE_VALIDATION
    assert path.stat().st_mode & 0o777 == 0o600
    assert SECRET not in path.read_text() + console.getvalue()
    assert "wall_seconds" not in console.getvalue()


def test_guard_timeout_is_typed_and_latched(monkeypatch):
    from datetime import UTC, datetime, timedelta

    live = SimpleNamespace(scope=SimpleNamespace(
        expires_at=(datetime.now(UTC) + timedelta(seconds=120)).isoformat(),
        limits=SimpleNamespace(max_startup_seconds=120)),
                           checked_until=datetime.now(UTC) + timedelta(seconds=120),
                           seconds_left=lambda: 120, _check_local=lambda now: None)
    guard = authority.AdmissionGuard(live)
    monkeypatch.setattr(guard, "seconds_left", lambda: 0)
    with pytest.raises(OperationalFailure) as failure:
        guard.check()
    assert failure.value.category == Category.ADMISSION_TIMEOUT and guard.failed


@pytest.mark.parametrize("sig,expected", [
    (signal.SIGALRM, Category.ADMISSION_TIMEOUT),
    (signal.SIGXCPU, Category.RESOURCE_EXHAUSTED),
])
def test_resource_signals_are_distinct(sig, expected):
    with pytest.raises(AdmissionAbort) as failure:
        launcher._timeout(sig, None)
    assert failure.value.category == expected


def setup_launcher(monkeypatch, tmp_path):
    root = tmp_path / "control"
    root.mkdir(mode=0o700)
    config = SimpleNamespace(control_root=str(root), custody_root="/invented/custody",
                             candle_source_root="/invented/candles")
    monkeypatch.setattr(launcher, "load_config", lambda path: config)
    monkeypatch.setattr(launcher, "clean_revision", lambda root: "f" * 40)
    monkeypatch.setattr(launcher, "require_disjoint", lambda *a: None)
    limits = SimpleNamespace(max_decoded_memory_bytes=1024**3, max_cpu_seconds=120)
    live = SimpleNamespace(scope=SimpleNamespace(runtime_sha256="test", limits=limits))
    monkeypatch.setattr(launcher, "verify_authority", lambda *a, **k: live)
    monkeypatch.setattr(launcher, "check_anchors", lambda scope: None)
    monkeypatch.setattr(launcher, "AdmissionGuard", lambda live: SimpleNamespace(
        check=lambda: None, seconds_left=lambda: 120))
    monkeypatch.setattr(launcher, "fingerprint_runtime", lambda *a: (
        "test", Path("/invented/node"), Path("/invented/output/server/index.mjs"), "out"))
    monkeypatch.setattr(launcher, "stage_output", lambda *a: Path("/invented/staged/index.mjs"))
    monkeypatch.setattr(launcher.resource, "setrlimit", lambda *a: None)
    monkeypatch.setattr(launcher.signal, "setitimer", lambda *a: None)
    return root


@pytest.mark.parametrize("stage,category,claimed", [
    ("verify_authority", Category.AUTHORITY_UNAVAILABLE, False),
    ("fingerprint_runtime", Category.CONFIGURATION_RUNTIME, False),
    ("claim_session", Category.ADMISSION_CONSUMED, False),
    ("build_approved_view", Category.EVIDENCE_VALIDATION, True),
    ("bind_local_server", Category.BACKEND_STARTUP, True),
])
def test_launcher_failures_preserve_claim_and_safe_reason(
    monkeypatch, tmp_path, capsys, stage, category, claimed,
):
    root = setup_launcher(monkeypatch, tmp_path)
    marker = root / "synthetic-consumed"
    def claim(live):
        marker.touch()
        return os.open(marker, os.O_RDONLY)
    monkeypatch.setattr(launcher, "claim_session", claim)
    closed = []
    monkeypatch.setattr(launcher, "build_approved_view", lambda *a, **k: SimpleNamespace(
        close=lambda: closed.append(True)))
    def deny(*a, **k):
        if category == Category.ADMISSION_CONSUMED:
            raise OperationalFailure(category)
        raise ValueError(SECRET)
    monkeypatch.setattr(launcher, stage, deny)
    assert launcher.main(["--config", "/invented/config", "--decision-url", "synthetic"]) == 1
    captured = capsys.readouterr()
    assert category.value in captured.err
    assert SECRET not in captured.err + captured.out
    assert marker.exists() == claimed
    rows = [json.loads(line) for path in root.glob("*.jsonl")
            for line in path.read_text().splitlines()]
    assert rows[-1]["category"] == category.value
    if stage == "bind_local_server":
        assert closed == [True]


def test_consumed_marker_is_distinguished_without_reuse(monkeypatch, tmp_path):
    from explorer_fixtures import scope

    root = tmp_path / "control"
    root.mkdir(mode=0o700)
    live = SimpleNamespace(config=SimpleNamespace(control_root=str(root)), scope=scope(),
                           refresh=lambda now: None)
    marker = root / ("sf335.consumed-" + live.scope.approval_slot)
    marker.write_bytes(b"preserved")
    with pytest.raises(OperationalFailure) as failure:
        authority.claim_session(live)
    assert failure.value.category == Category.ADMISSION_CONSUMED
    assert marker.read_bytes() == b"preserved"


def test_readiness_does_not_accept_dead_child():
    with pytest.raises(OperationalFailure) as failure:
        wait_for_frontend(SimpleNamespace(poll=lambda: 1), "a" * 64, "b" * 32,
                          lambda: None, lambda: 1)
    assert failure.value.category == Category.FRONTEND_STARTUP


def test_diagnostic_write_failure_does_not_mask_timeout(tmp_path, monkeypatch):
    diagnostic = StartupDiagnostics(io.StringIO())
    def record(status, *a, **k):
        if status == "FAILED":
            raise OperationalFailure(Category.DIAGNOSTICS_UNAVAILABLE)
    monkeypatch.setattr(diagnostic, "record", record)
    with pytest.raises(OperationalFailure) as failure, diagnostic.stage(Stage.EVIDENCE):
        raise OperationalFailure(Category.ADMISSION_TIMEOUT)
    assert failure.value.category == Category.ADMISSION_TIMEOUT


def test_readiness_retains_timeout_after_successful_probe(monkeypatch):
    from signalforge.explorer import startup

    response = SimpleNamespace(status=200, read=lambda n: b'{"schema":"sf335-ready-v1",'
                               b'"instance":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}')
    connection = SimpleNamespace(request=lambda *a, **k: None,
                                 getresponse=lambda: response, close=lambda: None)
    monkeypatch.setattr(startup.http.client, "HTTPConnection", lambda *a, **k: connection)
    calls = []
    def check():
        calls.append(True)
        if len(calls) == 2:
            raise OperationalFailure(Category.ADMISSION_TIMEOUT)
        if len(calls) > 2:
            raise AssertionError("Timeout was swallowed")
    with pytest.raises(OperationalFailure) as failure:
        wait_for_frontend(SimpleNamespace(poll=lambda: None), "a" * 64, "b" * 32,
                          check, lambda: 5)
    assert failure.value.category == Category.ADMISSION_TIMEOUT
    assert len(calls) == 2


@pytest.mark.parametrize("error", [MemoryError(), OperationalFailure(Category.ADMISSION_TIMEOUT)])
def test_service_diagnostic_failure_preserves_primary(monkeypatch, error):
    from signalforge.explorer import service

    diagnostics = StartupDiagnostics(io.StringIO())
    def broken_record(*a, **k):
        raise OperationalFailure(Category.DIAGNOSTICS_UNAVAILABLE)
    monkeypatch.setattr(diagnostics, "record", broken_record)
    from explorer_fixtures import scope
    live = SimpleNamespace(scope=scope(), config=SimpleNamespace(custody_root="/invented",
                                                                      candle_source_root="/candles"))
    monkeypatch.setattr(service, "check_anchors", lambda scope: None)
    def deny(*a, **k):
        raise error
    monkeypatch.setattr(service, "ApprovedReader", deny)
    with pytest.raises(type(error)) as failure:
        service.build_approved_view(live, SimpleNamespace(check=lambda: None),
                                    diagnostics=diagnostics)
    assert failure.value is error


def test_resource_setup_failure_restores_limits_and_handlers(monkeypatch, tmp_path, capsys):
    setup_launcher(monkeypatch, tmp_path)
    fd = os.open("/dev/null", os.O_RDONLY)
    monkeypatch.setattr(launcher, "claim_session", lambda live: fd)
    calls = []
    original_as = launcher.resource.getrlimit(launcher.resource.RLIMIT_AS)
    def limit(kind, value):
        calls.append((kind, value))
        if kind == launcher.resource.RLIMIT_CPU and len(calls) == 3:
            raise OSError(SECRET)
    monkeypatch.setattr(launcher.resource, "setrlimit", limit)
    old_alarm = signal.getsignal(signal.SIGALRM)
    old_cpu = signal.getsignal(signal.SIGXCPU)
    assert launcher.main(["--config", "/invented", "--decision-url", "synthetic"]) == 1
    assert (launcher.resource.RLIMIT_AS, original_as) in calls
    assert signal.getsignal(signal.SIGALRM) == old_alarm
    assert signal.getsignal(signal.SIGXCPU) == old_cpu
    assert SECRET not in capsys.readouterr().err


def test_actual_alarm_is_reported_after_consumption(monkeypatch, tmp_path, capsys):
    root = setup_launcher(monkeypatch, tmp_path)
    marker = root / "synthetic-consumed"
    def claim(live):
        marker.touch()
        return os.open(marker, os.O_RDONLY)
    monkeypatch.setattr(launcher, "claim_session", claim)
    def work(*a, **k):
        os.kill(os.getpid(), signal.SIGALRM)
        raise AssertionError("Signal must stop admission")
    monkeypatch.setattr(launcher, "build_approved_view", work)
    assert launcher.main(["--config", "/invented", "--decision-url", "synthetic"]) == 1
    assert marker.exists()
    assert "ADMISSION_TIMEOUT" in capsys.readouterr().err
    rows = [json.loads(line) for p in root.glob("*.jsonl") for line in p.read_text().splitlines()]
    assert rows[-1]["category"] == "ADMISSION_TIMEOUT"
    assert rows[-1]["stage"] == "EVIDENCE"


def test_readiness_rejects_foreign_instance(monkeypatch):
    from signalforge.explorer import startup

    response = SimpleNamespace(status=200, read=lambda n: b'{"schema":"sf335-ready-v1",'
                               b'"instance":"ffffffffffffffffffffffffffffffff"}')
    connection = SimpleNamespace(request=lambda *a, **k: None,
                                 getresponse=lambda: response, close=lambda: None)
    monkeypatch.setattr(startup.http.client, "HTTPConnection", lambda *a, **k: connection)
    with pytest.raises(OperationalFailure) as failure:
        wait_for_frontend(SimpleNamespace(poll=lambda: None), "a" * 64, "b" * 32,
                          lambda: None, lambda: 5, timeout=0.01)
    assert failure.value.category == Category.FRONTEND_STARTUP


def test_signal_timeout_survives_scientific_valueerror_boundary():
    diagnostic = StartupDiagnostics(io.StringIO())
    with pytest.raises(OperationalFailure) as failure, diagnostic.stage(Stage.EVIDENCE):
        try:
            launcher._timeout(signal.SIGALRM, None)
        except (ValueError, TypeError, KeyError):
            raise AssertionError("Scientific validation swallowed cancellation") from None
    assert failure.value.category == Category.ADMISSION_TIMEOUT


def test_read_budget_exhaustion_is_distinct_from_invalid_pin():
    from signalforge.explorer.private_io import ReadBudget

    with pytest.raises(OperationalFailure) as failure:
        ReadBudget(1, 0, 10).debit(1)
    assert failure.value.category == Category.RESOURCE_EXHAUSTED
    with pytest.raises(AdapterUnavailable) as invalid:
        ReadBudget(1, 1, 10).debit(-1)
    assert not isinstance(invalid.value, OperationalFailure)
