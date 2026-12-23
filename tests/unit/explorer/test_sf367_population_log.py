"""Fictional logging tests; no original evidence or database access."""

import json
import threading

import pytest

from scripts.sf367_population_log import RunLog
from signalforge.explorer.boundary_source import trusted_local_resources
from signalforge.explorer.private_io import TrustedLocalReadMeter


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
    before = threading.active_count()
    log = RunLog("prepare", "a" * 40, root=tmp_path / "private")
    try:
        assert threading.active_count() == before
        with trusted_local_resources(TrustedLocalReadMeter()) as check:
            check()
            log.progress("PARENT_PREPARATION", 0, 1)
            log.gate_passed()
            log.progress("PARENT_PREPARATION", 1, 1)
            check()
    finally:
        log.finish("STOPPED", 1)


def test_unsafe_directory_denied(tmp_path):
    root = tmp_path / "unsafe"
    root.mkdir(mode=0o755)
    with pytest.raises(PermissionError):
        RunLog("prepare", "a" * 40, root=root)
