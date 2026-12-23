"""Fictional logging tests; no original evidence or database access."""

import json
import subprocess
import sys

import pytest

from scripts.sf367_population_log import RunLog


def test_progress_and_failure_summary(tmp_path):
    log = RunLog("prepare", "a" * 40, root=tmp_path / "private")
    log.progress("LANE_CUSTODY", 0, 4)
    log.progress("LANE_CUSTODY", 1, 4)
    with pytest.raises(ValueError):
        log.progress("LANE_CUSTODY", 0, 4)
    with pytest.raises(ValueError):
        log.progress("LANE_CUSTODY", 2, 5)
    with pytest.raises(ValueError):
        log.progress("LANE_CUSTODY", 5, 4)
    try:
        raise RuntimeError("PRIVATE_SENTINEL")
    except RuntimeError as exc:
        log.finish("STOPPED", 1, exc)
    raw = log.summary.read_text()
    assert "PRIVATE_SENTINEL" not in raw
    summary = json.loads(raw)
    assert summary["progress"] == {"LANE_CUSTODY": [1, 4]}
    assert summary["runtime_acceptance"] == "NOT_VERIFIED"
    assert summary["exit_code"] == 1
    assert summary["recovery"] == "INSPECT_LOCAL_NO_AUTOMATIC_RETRY"
    assert log.summary.stat().st_mode & 0o077 == 0
    assert log.path.stat().st_mode & 0o077 == 0


def test_no_background_thread_and_actual_resource_context(tmp_path):
    # The full pytest process may own background threads. Exercise the real
    # guard in a fresh process, matching the standalone operational runner.
    subprocess.run(
        [sys.executable, "-c", """
import sys
import threading
from pathlib import Path
from scripts.sf367_population_log import RunLog
from signalforge.explorer.boundary_source import trusted_local_resources
from signalforge.explorer.private_io import TrustedLocalReadMeter

log = RunLog("prepare", "a" * 40, root=Path(sys.argv[1]))
try:
    assert threading.active_count() == 1
    with trusted_local_resources(TrustedLocalReadMeter()) as check:
        check()
        log.progress("PARENT_PREPARATION", 0, 1)
        log.gate_passed()
        log.progress("PARENT_PREPARATION", 1, 1)
        check()
finally:
    log.finish("STOPPED", 1)
""", str(tmp_path / "private")],
        check=True, timeout=30,
    )


def test_unsafe_directory_denied(tmp_path):
    root = tmp_path / "unsafe"
    root.mkdir(mode=0o755)
    with pytest.raises(PermissionError):
        RunLog("prepare", "a" * 40, root=root)


def test_heartbeat_and_terminal(tmp_path, monkeypatch):
    import signal

    from scripts import sf367_population_log as logging

    log = RunLog("prepare", "a" * 40, root=tmp_path / "private")
    log.stage("PREPARE_REGISTRATION")
    monkeypatch.setattr(logging.time, "monotonic", lambda: log.start + 31)
    log.gate_passed()
    log.stage("READBACK")
    log.finish("REGISTERED", 0)
    rows = [json.loads(line) for line in log.path.read_text().splitlines()]
    assert sum(row["event"] == "HEARTBEAT" for row in rows) == 1
    assert rows[-1]["event"] == "RUN_TERMINAL"
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)


@pytest.mark.parametrize(("status", "code"), [
    ("INTERRUPTED", 2), ("RECONCILED", 0),
    ("PUBLICATION_COMPLETED", 0), ("ALREADY_REGISTERED", 0),
])
def test_terminal_status_never_implies_acceptance(tmp_path, status, code):
    log = RunLog("reconcile", "a" * 40, root=tmp_path / "private")
    log.finish(status, code)
    summary = json.loads(log.summary.read_text())
    assert (summary["status"], summary["exit_code"]) == (status, code)
    assert summary["runtime_acceptance"] == "NOT_VERIFIED"


def test_chained_failure_redacted(tmp_path, capsys):
    log = RunLog("prepare", "a" * 40, root=tmp_path / "private")
    try:
        try:
            raise ValueError("SECRET_PASSWORD /private/path")
        except ValueError as exc:
            raise RuntimeError("SECRET_PAYLOAD") from exc
    except RuntimeError as exc:
        log.finish("STOPPED", 1, exc)
    summary = json.loads(log.summary.read_text())
    assert [error["type"] for error in summary["errors"]] == ["RuntimeError", "ValueError"]
    for content in (capsys.readouterr().out, log.path.read_text(), log.summary.read_text()):
        assert "SECRET_" not in content
        assert "/private/path" not in content
