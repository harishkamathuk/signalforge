"""SF-308 Stage 6 bounded private non-economic resource observations.

Exact phase and limits are operational evidence, never a protected-source
attestation, study-grant or substitute for saved-byte scientific verification.
"""
from __future__ import annotations

import json
import os
import resource
import threading
import time
from pathlib import Path
from typing import Any

PHASES = frozenset((
    "START", "SOURCE_ADMISSION", "SCENARIO_REPLAY", "SOURCE_QUALITY",
    "STRICT_REFERENCE", "ORACLE", "SOURCE_BOUND_REPLAY",
    "T2_RECEIPT", "VERIFIER_SOURCE", "VERIFIER_ATTESTATION", "DONE",
))


class ResourceObservationBlocked(RuntimeError):
    """Essential bounded host telemetry could not be demonstrated."""


def _require(ok: bool) -> None:
    if not ok:
        raise ResourceObservationBlocked("SF308_RESOURCE_OBSERVATION_DENIED")


def _cgroup() -> Path:
    values = Path("/proc/self/cgroup").read_text(encoding="ascii").splitlines()
    names = [line[3:] for line in values if line.startswith("0::")]
    _require(len(names) == 1)
    location = Path("/sys/fs/cgroup") / names[0].lstrip("/")
    _require(location.is_dir())
    return location


def _read_number(root: Path, filename: str) -> int:
    value = (root / filename).read_text(encoding="ascii").strip()
    _require(value.isdecimal())
    return int(value)


def resource_sample(*, require_scope: bool) -> dict[str, Any]:
    data: dict[str, Any] = {
        "cpu_seconds": round(time.process_time(), 3),
        "peak_process_rss_bytes": (
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
        ),
    }
    try:
        cg = _cgroup()
        for label, filename in (
            ("memory_current_bytes", "memory.current"),
            ("memory_peak_bytes", "memory.peak"),
            ("pids_current", "pids.current"),
            ("pids_peak", "pids.peak"),
        ):
            data[label] = _read_number(cg, filename)
        events: dict[str, int] = {}
        for line in (cg / "memory.events").read_text(encoding="ascii").splitlines():
            name, number = line.split()
            _require(number.isdecimal())
            events[name] = int(number)
        data["memory_events"] = events
    except (OSError, ValueError, ResourceObservationBlocked):
        _require(not require_scope)
        data["cgroup_status"] = "UNAVAILABLE"
    return data


class ResourceJournal:
    """Exclusive 0600 append-only-in-process phase/cgroup telemetry journal."""

    def __init__(self, path: Path, *, require_scope: bool) -> None:
        self.require_scope = require_scope
        self.phase = "START"
        self.started = time.monotonic()
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.failed = False
        try:
            self.fd = os.open(
                path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
            )
        except OSError as exc:
            raise ResourceObservationBlocked("SF308_RESOURCE_OBSERVATION_DENIED") from exc
        self.thread = threading.Thread(target=self._heartbeat, daemon=True)
        self.thread.start()

    def _sample(self) -> None:
        try:
            data = {
                "schema": "sf308-private-v2-resource-phase-v1",
                "phase": self.phase,
                "wall_seconds": round(time.monotonic() - self.started, 3),
                **resource_sample(require_scope=self.require_scope),
            }
            content = (json.dumps(data, sort_keys=True, separators=(",", ":"))
                       + "\n").encode("utf-8")
            with self.lock:
                _require(os.write(self.fd, content) == len(content))
                os.fsync(self.fd)
        except (OSError, ValueError, ResourceObservationBlocked):
            self.failed = True

    def _heartbeat(self) -> None:
        while not self.done.wait(15):
            self._sample()

    def update(self, phase: str) -> None:
        _require(phase in PHASES and not self.failed)
        self.phase = phase
        self._sample()
        _require(not self.failed)

    def close(self) -> None:
        self.done.set()
        self.thread.join(timeout=2)
        try:
            _require(not self.thread.is_alive())
            os.fsync(self.fd)
        finally:
            os.close(self.fd)
        _require(not self.failed)
