"""SF-308 guarded four-set diagnostic engineering path.

Protected original-source computation requires the pinned 00 decision,
exact source-matrix SHA and a separate 0600 revision/UID-bound owner grant.
Never publish private receipts, raw source, OOS events or modeled economics.
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import secrets
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import Any

from scripts import sf296_guarded_v2 as guard
from signalforge.research.btc_raw_diagnostic_input import (
    FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
)
from signalforge.research.sf308_historical_identity import (
    FROZEN_ORIGINAL_AUDIT_SHA256,
    POLICIES,
    PROFILES,
)

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(__file__).resolve()
# 00 authorised study-specific protected COMPUTATION only (#308, 30 Nov 2026).
# A matching 0600 owner grant, reviewed clean execution revision, genuine SF-088
# source and all original custody/science controls are still independently required.
# This source pin alone is NOT an executable permit or economic disclosure grant.
PROTECTED_EXECUTION_DECISION: str | None = (
    "https://github.com/harishkamathuk/signalforge/issues/308"
    "#issuecomment-7445564289"
)
PROTECTED_STUDY_MATRIX_SHA256: str | None = (
    "e9071d96756e2274423550424471b5ac1f6b70d6b83b197ac43675be8515a0a5"
)
SF308_CPU_SECONDS = 3600
SF308_WALL_SECONDS = 5400
RECOVERY_ATTEMPT_ID = "sf308-single-scenario-diagnostic-v4"
DIAGNOSTIC_POLICY = "BTC_OHLC_PATH_V1"
DIAGNOSTIC_PROFILE = "REFERENCE_RAW"
DIAGNOSTIC_DECISION = "AUTHORISE_SF308_SINGLE_SCENARIO_PROTECTED_DIAGNOSTIC_V4"
ECONOMIC_STUDY = "SF308_HISTORICAL_IS_GROSS_R_V1"
STUDY_MATRIX = ROOT / "docs/research/sf308-gross-modeled-r-study-prereg-v1.md"
SOURCE_KIND = "SF095_ORIGINAL_AUDITED"
FIXTURE_KIND = "SYNTHETIC_TEST_ONLY"
MARKER = ".sf308-active.json"
LOCK = ".sf308-launch.lock"
FILES = ("source-quality.json", "strict-reference.json", "scenario-result.json")
RECEIPT = "worker-receipt.json"
AUDIT = "sf308-future-study-owner-grant.json"


class AdmissionBlocked(RuntimeError):
    """Untrusted or incomplete operation; report only fixed generic denial."""


def require(ok: bool) -> None:
    if not ok:
        raise AdmissionBlocked("SF308_WITHHELD")


def _root(root: Path) -> Path:
    try:
        return guard._root(root)
    except Exception as exc:
        raise AdmissionBlocked("SF308_WITHHELD") from exc


def _name(policy: str, profile: str) -> str:
    require(policy in POLICIES and profile in PROFILES)
    return ("ohlc" if policy == POLICIES[0] else "olhc") + "-" + profile.lower()


def _matrix_sha256() -> str:
    """Digest the source-controlled study preregistration, not a caller label."""
    return sha256(STUDY_MATRIX.read_bytes()).hexdigest()


def _admit_historical_scenario(policy: str, profile: str) -> None:
    """Deny every protected scenario except the one owner-authorised pair."""
    require(policy == DIAGNOSTIC_POLICY and profile == DIAGNOSTIC_PROFILE)


def _grant(root: Path, revision: str) -> None:
    """No protected source read without a separate pinned 00 decision and OS grant."""
    require(PROTECTED_EXECUTION_DECISION is not None)
    require(
        type(PROTECTED_STUDY_MATRIX_SHA256) is str
        and len(PROTECTED_STUDY_MATRIX_SHA256) == 64
        and all(ch in "0123456789abcdef" for ch in PROTECTED_STUDY_MATRIX_SHA256)
        and PROTECTED_STUDY_MATRIX_SHA256 == _matrix_sha256()
    )
    # Both the owner decision and the frozen prereg matrix MUST be pinned
    # in reviewed source before a locally writable grant can be considered.
    # One immutable fresh v4 root; never reuse failed v1/v2/v3 evidence.
    require(root.name == RECOVERY_ATTEMPT_ID)
    record = guard._record(root / AUDIT, root=root)
    require(
        record.get("schema") == "sf308-protected-single-scenario-diagnostic-grant-v1"
        and record.get("decision_url") == PROTECTED_EXECUTION_DECISION
        and record.get("decision") == (
            DIAGNOSTIC_DECISION
        )
        and record.get("attempt_id") == RECOVERY_ATTEMPT_ID
        and record.get("cpu_seconds") == SF308_CPU_SECONDS
        and record.get("wall_seconds") == SF308_WALL_SECONDS
        and record.get("memory_bytes") == guard.MEMORY
        and record.get("swap_bytes") == 0
        and record.get("tasks_max") == guard.PIDS
        and record.get("address_bytes") == guard.ADDRESS
        and record.get("file_size_bytes") == guard.FILE_LIMIT
        and record.get("study_matrix_sha256") == PROTECTED_STUDY_MATRIX_SHA256
        and record.get("source_generation") == "generation-0001"
        and record.get("original_audit_sha256") == FROZEN_ORIGINAL_AUDIT_SHA256
        and record.get("dataset_content_hash")
            == FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH
        and record.get("source_kind") == SOURCE_KIND
        and record.get("study") == ECONOMIC_STUDY
        and record.get("revision") == revision
        and record.get("owner_uid") == os.getuid()
        and record.get("policies") == [DIAGNOSTIC_POLICY]
        and record.get("profiles") == [DIAGNOSTIC_PROFILE]
        and record.get("oos") == "SEALED"
        and record.get("economic_release") == "WITHHELD"
    )


def _request(kind: str, policy: str, profile: str, revision: str,
             root: Path) -> Any:
    from signalforge.research.scenario_execution import ScenarioAssumptionSet

    if kind == FIXTURE_KIND:
        request = guard._fixture_and_request(profile, revision)
        return replace(
            request,
            assumptions=(
                ScenarioAssumptionSet.btc_ohlc_path_v1()
                if policy == POLICIES[0]
                else ScenarioAssumptionSet.btc_olhc_path_v1()
            ),
        )
    require(kind == SOURCE_KIND)
    _admit_historical_scenario(policy, profile)
    _grant(root, revision)  # Requires separately provisioned private owner grant.
    from scripts.stage6_guarded_launcher import _source_dir
    from signalforge.research.btc_raw_diagnostic_input import (
        load_sf095_raw_diagnostic_source,
    )
    from signalforge.research.sf308_historical_identity import (
        frozen_historical_request,
    )

    # Exact source location is repository-fixed, never CLI-supplied.
    source = load_sf095_raw_diagnostic_source(_source_dir())
    return frozen_historical_request(
        source, policy=policy, profile=profile, revision=revision,
    )


def _effective_limits() -> None:
    """SF308-scoped actual controls; do not relax SF296's 1200s contract."""
    cg = next((
        line.split("::", 1)[1] for line in
        Path("/proc/self/cgroup").read_text(encoding="ascii").splitlines()
        if line.startswith("0::")
    ), None)
    require(isinstance(cg, str))
    directory = Path("/sys/fs/cgroup") / cg.lstrip("/")
    require(0 < int((directory / "memory.max").read_text()) <= guard.MEMORY)
    require(int((directory / "memory.swap.max").read_text()) == 0)
    require(0 < int((directory / "pids.max").read_text()) <= guard.PIDS)
    for limit, maximum in (
        (resource.RLIMIT_AS, guard.ADDRESS),
        (resource.RLIMIT_FSIZE, guard.FILE_LIMIT),
        (resource.RLIMIT_CPU, SF308_CPU_SECONDS),
    ):
        soft, hard = resource.getrlimit(limit)
        if limit == resource.RLIMIT_CPU:
            require(soft == maximum and hard == maximum)
        else:
            require(0 < soft <= maximum and 0 < hard <= maximum and soft <= hard)



# Private operational diagnostics are not scientific evidence, a grant or a receipt.
# The fixed enum contract prevents exceptions and market-derived data escaping.
_DIAGNOSTIC_PHASES = frozenset((
    "INITIALISING", "SOURCE_LOADING", "SCENARIO_REPLAY", "SOURCE_QUALITY",
    "STRICT_REFERENCE", "CANONICAL_WRITE", "SAVED_READBACK",
    "IS_VERIFICATION", "RECEIPT_WRITE", "WORKER_COMPLETE", "UNKNOWN",
))
_DIAGNOSTIC_EVENTS = frozenset(("ENTER", "COMPLETE", "FAIL", "TERMINATED", "UNKNOWN"))
_DIAGNOSTIC_FAILURES = frozenset((
    "NONE", "PYTHON_EXCEPTION", "INVALID_EVIDENCE", "SCIENTIFIC_WITHHELD",
    "INTEGRITY_FAILURE", "LIMIT_ENFORCEMENT", "WORKER_NONZERO_EXIT",
    "WORKER_SIGNALLED", "UNKNOWN",
))
_DIAGNOSTIC_EXCEPTIONS = frozenset((
    "ValueError", "TypeError", "OSError", "MemoryError", "AdmissionBlocked",
    "EvidenceBlocked", "ReportabilityError", "Other", "NONE", "UNKNOWN",
))


def _exception_family(exc: Exception) -> str:
    # No exception text, traceback or dynamically supplied type name is persisted.
    name = type(exc).__name__
    return name if name in _DIAGNOSTIC_EXCEPTIONS else "Other"


def _scope_memory_events() -> dict[str, int | None]:
    """Current worker-cgroup counters only.

    An abrupt kill may leave no final sample: once its transient scope disappears,
    the parent cannot
    reconstruct the terminal memory.events value from launcher exit status.
    Missing counters remain UNKNOWN; no OOM inference from RSS/exit code.
    """
    unknown: dict[str, int | None] = {
        "oom": None, "oom_kill": None, "max": None,
    }
    try:
        entries = Path("/proc/self/cgroup").read_text(encoding="ascii").splitlines()
        name = next(line[3:] for line in entries if line.startswith("0::"))
        values = (Path("/sys/fs/cgroup") / name.lstrip("/") / "memory.events").read_text(
            encoding="ascii"
        )
        parsed = {}
        for row in values.splitlines():
            key, amount = row.split()
            if key in unknown:
                value = int(amount)
                if value >= 0:
                    parsed[key] = value
        return {key: parsed.get(key) for key in unknown}
    except (OSError, ValueError, StopIteration):
        return unknown


class _PrivateDiagnostics:
    """Exclusive 0600, bounded, fsynced operational events; never public output."""

    def __init__(self, path: Path) -> None:
        self.fd = os.open(
            path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600,
        )
        self.started = time.monotonic()
        self.events = 0

    def record(
        self, phase: str, event: str, *, failure: str = "NONE",
        exception: str = "NONE", disposition: str = "NOT_RUN",
    ) -> None:
        require(phase in _DIAGNOSTIC_PHASES and event in _DIAGNOSTIC_EVENTS)
        require(failure in _DIAGNOSTIC_FAILURES and exception in _DIAGNOSTIC_EXCEPTIONS)
        require(disposition in (
            "COMPLETE", "WITHHELD", "INVALID_EVIDENCE", "NOT_RUN", "UNKNOWN",
        ))
        require(self.events < 32)
        value = {
            "schema": "sf308-private-failure-diagnostic-v1",
            "phase": phase,
            "event": event,
            "failure_class": failure,
            "exception_type": exception,
            "verifier_disposition": disposition,
            "elapsed_ms": max(0, int((time.monotonic() - self.started) * 1000)),
            "cpu_ms": max(0, int(time.process_time() * 1000)),
            "peak_rss_bytes": max(
                0, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
            ),
            "memory_events": _scope_memory_events(),
        }
        raw = (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()
        require(len(raw) <= 1024)
        require(os.write(self.fd, raw) == len(raw))
        os.fsync(self.fd)
        self.events += 1

    def close(self) -> None:
        os.fsync(self.fd)
        os.close(self.fd)


def _record_parent_exit(root: Path, name: str, code: int | None) -> None:
    """Record launcher status, not presumed worker termination.

    The transient worker scope may be gone after systemd-run returns, so this
    deliberately reports unknown worker signal and terminal memory counters.
    Private worker checkpoints are the only available pre-termination samples.
    """
    nonzero = type(code) is int and code != 0
    record: dict[str, object] = {
        "schema": "sf308-private-failure-diagnostic-v1",
        "phase": "UNKNOWN",
        "event": "TERMINATED" if nonzero else "UNKNOWN",
        "failure_class": "UNKNOWN",  # systemd-run status is not worker evidence
        "exception_type": "UNKNOWN",
        "verifier_disposition": "UNKNOWN",
        "launcher_exit_code": code if type(code) is int else None,
        "worker_exit_code": None,
        "worker_signal": None,
        "memory_events": {"oom": None, "oom_kill": None, "max": None},
    }
    # No inference that a nonzero exit represents an OOM or scientific failure.
    guard._json(root / (name + "-parent-exit.json"), record)


class _PhaseTelemetry:
    """Private, bounded operational heartbeat; no market or result fields."""

    def __init__(self, path: Path) -> None:
        fd = os.open(
            path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600,
        )
        self.fd = fd
        self.phase = "INITIALISING"
        self.started = time.monotonic()
        self.failed = False
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.thread = threading.Thread(target=self._heartbeat, daemon=True)
        self.thread.start()

    def _sample(self) -> None:
        record = {
            "schema": "sf308-resource-phase-telemetry-v1",
            "phase": self.phase,
            "elapsed_seconds": round(time.monotonic() - self.started, 3),
            "cpu_seconds": round(time.process_time(), 3),
            "peak_rss_bytes": (
                resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
            ),
        }
        data = (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode()
        # One framed record per write, fail closed on short writes.
        try:
            with self.lock:
                if os.write(self.fd, data) != len(data):
                    self.failed = True
                os.fsync(self.fd)
        except OSError:
            self.failed = True

    def _heartbeat(self) -> None:
        while not self.done.wait(15):
            self._sample()

    def update(self, phase: str) -> None:
        require(not self.failed)
        self.phase = phase
        self._sample()
        require(not self.failed)

    def close(self) -> None:
        self.done.set()
        self.thread.join(timeout=2)
        require(not self.thread.is_alive())
        try:
            os.fsync(self.fd)
        finally:
            os.close(self.fd)
        require(not self.failed)


def _command(root: Path, policy: str, profile: str,
             kind: str, scope: str) -> list[str]:
    tools = [shutil.which(x) for x in ("systemd-run", "timeout", "prlimit")]
    require(all(tools))
    systemd, timeout, prlimit = tools
    assert systemd and timeout and prlimit
    return [
        systemd, "--user", "--scope", "--quiet", "--collect",
        "--slice=sf296.slice", f"--unit={scope}",
        "-p", f"MemoryMax={guard.MEMORY}",
        "-p", "MemorySwapMax=0", "-p", f"TasksMax={guard.PIDS}",
        timeout, "--signal=TERM", "--kill-after=5s", f"{SF308_WALL_SECONDS}s",
        prlimit, f"--as={guard.ADDRESS}:{guard.ADDRESS}",
        f"--fsize={guard.FILE_LIMIT}:{guard.FILE_LIMIT}",
        f"--cpu={SF308_CPU_SECONDS}:{SF308_CPU_SECONDS}", "--",
        sys.executable, str(SCRIPT), "--internal-worker",
        "--root", str(root), "--policy", policy, "--profile", profile,
        "--kind", kind,
    ]


def _worker(root: Path, policy: str, profile: str, kind: str) -> None:
    """Run inside the same guarded real Linux parent/worker control pattern."""
    from signalforge.research.prospective_saved_verifier import verify_v2_structure
    from signalforge.research.scenario_execution import ScenarioResearchRunner
    from signalforge.research.scenario_report_evidence import (
        write_source_quality_evidence,
    )
    from signalforge.research.strict_reference_producer import (
        produce_strict_reference_evidence,
    )

    _effective_limits()  # Actual SF308-scoped controls before any source read.
    os.umask(0o077)
    root = _root(root)
    if kind == SOURCE_KIND:
        _admit_historical_scenario(policy, profile)
    marker = guard._record(root / MARKER, root=root)
    revision = guard._checkout()
    require(
        marker.get("schema") == "sf308-active-parent-v1"
        and marker.get("policy") == policy
        and marker.get("profile") == profile
        and marker.get("kind") == kind
        and marker.get("revision") == revision
        and type(marker.get("nonce")) is str
        and type(marker.get("scope")) is str
    )
    # Lock must be held by the parent, not a self-started worker.
    lockfd = os.open(root / LOCK, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        import fcntl

        try:
            fcntl.flock(lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(lockfd, fcntl.LOCK_UN)
            raise AdmissionBlocked("NO_GUARDED_PARENT")
    finally:
        os.close(lockfd)
    stage = guard._private(root / (_name(policy, profile) + ".staging"), 0o700,
                           root=root)
    tracker = _PhaseTelemetry(
        root / (_name(policy, profile) + "-phase-telemetry.jsonl")
    )
    try:
        tracker.update("SOURCE_LOADING")
        request = _request(kind, policy, profile, revision, root)
        tracker.update("SCENARIO_REPLAY")
        result = ScenarioResearchRunner().run_verified(request)
        require(not result.execution_valid and result.failure is None)
        source, strict, saved = (stage / item for item in FILES)
        tracker.update("SOURCE_QUALITY")
        write_source_quality_evidence(request, result, source)
        tracker.update("STRICT_REFERENCE")
        produce_strict_reference_evidence(request, result, strict)
        tracker.update("CANONICAL_SAVED_EVIDENCE")
        diagnostics = _PrivateDiagnostics(
            root / (_name(policy, profile) + "-failure-diagnostic.jsonl")
        )
        phase = "CANONICAL_WRITE"
        try:
            diagnostics.record(phase, "ENTER")
            result.write_reportable_new(saved, source_companion=source,
                                        strict_companion=strict)
            diagnostics.record(phase, "COMPLETE")
            phase = "SAVED_READBACK"
            diagnostics.record(phase, "ENTER")
            blobs = [guard._read(stage / item, root=root) for item in FILES]
            diagnostics.record(phase, "COMPLETE")
            phase = "IS_VERIFICATION"
            diagnostics.record(phase, "ENTER")
            disposition = verify_v2_structure(
                blobs[2], blobs[0], blobs[1], science_scope="IS",
                historical_audit_sha256=(
                    None if kind == FIXTURE_KIND else FROZEN_ORIGINAL_AUDIT_SHA256
                ),
            )
            if disposition != "COMPLETE":
                diagnostics.record(
                    phase, "FAIL", failure="SCIENTIFIC_WITHHELD",
                    disposition="WITHHELD",
                )
                raise AdmissionBlocked("SF308_WITHHELD")
            diagnostics.record(phase, "COMPLETE", disposition="COMPLETE")
            tracker.update("T2_RECEIPT")
            phase = "RECEIPT_WRITE"
            diagnostics.record(phase, "ENTER", disposition="COMPLETE")
            receipt: dict[str, object] = {
                "schema": "sf296-worker-receipt-v1",
                "nonce": marker["nonce"], "scope": marker["scope"],
                "revision": revision, "profile": profile,
                "attempt": 1 if policy == POLICIES[0] else 2,
                "source_kind": kind, "disposition": disposition,
                "source_producer": "canonical-source-grid-classifier-v1",
                "strict_producer": "adr011-fail-closed-independent-strict-v1",
                "writer": "scenario-result-v2",
                "identities": guard._saved_ids(blobs[2]),
                "files": {
                    item: {"sha256": guard._sha(raw), "bytes": len(raw)}
                    for item, raw in zip(FILES, blobs, strict=True)
                },
            }
            guard._json(stage / RECEIPT, receipt)
            guard._sync_dir(stage)
            diagnostics.record(phase, "COMPLETE", disposition="COMPLETE")
            tracker.update("WORKER_RECEIPT_STAGED")
            # Receipt staging is not worker completion. The final telemetry
            # close, worker exit, and independent parent custody gates follow.
        except Exception as exc:
            if not (
                isinstance(exc, AdmissionBlocked)
                and phase == "IS_VERIFICATION"
                and "disposition" in locals()
                and disposition == "WITHHELD"
            ):
                family = _exception_family(exc)
                failure = (
                    "INVALID_EVIDENCE" if family in ("EvidenceBlocked", "ReportabilityError")
                    and phase == "IS_VERIFICATION" else "PYTHON_EXCEPTION"
                )
                diagnostics.record(
                    phase, "FAIL", failure=failure, exception=family,
                    disposition="INVALID_EVIDENCE" if failure == "INVALID_EVIDENCE"
                    else "UNKNOWN",
                )
            raise
        finally:
            diagnostics.close()
    finally:
        tracker.close()


def _saved_set(root: Path, policy: str, profile: str, kind: str,
               revision: str) -> Any:
    from signalforge.research.prospective_saved_verifier import verify_v2_structure
    from signalforge.research.sf308_is_comparison import SavedSet

    if kind == SOURCE_KIND:
        _admit_historical_scenario(policy, profile)
    require(not (root / MARKER).exists())
    name = _name(policy, profile)
    complete = guard._private(root / name, 0o700, root=root)
    require({x.name for x in complete.iterdir()} == set(FILES) | {RECEIPT})
    receipt_raw = guard._read(complete / RECEIPT, root=root)
    receipt = json.loads(receipt_raw)
    ack_raw = guard._read(root / (name + ".complete.json"), root=root)
    ack = json.loads(ack_raw)
    require(type(receipt) is dict and type(ack) is dict)
    blobs = [guard._read(complete / item, root=root) for item in FILES]
    require(
        receipt.get("schema") == "sf296-worker-receipt-v1"
        and ack.get("schema") == "sf296-complete-set-v1"
        and receipt.get("source_kind") == kind
        and receipt.get("profile") == profile
        and receipt.get("attempt") == (1 if policy == POLICIES[0] else 2)
        and ack.get("name") == name
        and receipt.get("revision") == revision
        and ack.get("revision") == revision
        and ack.get("receipt_sha256") == guard._sha(receipt_raw)
        and ack.get("scope_confirmed_inactive") is True
        and receipt.get("identities") == guard._saved_ids(blobs[2])
        and receipt.get("files") == {
            item: {"sha256": guard._sha(raw), "bytes": len(raw)}
            for item, raw in zip(FILES, blobs, strict=True)
        }
    )
    require(verify_v2_structure(
        blobs[2], blobs[0], blobs[1], science_scope="IS",
        historical_audit_sha256=(
            None if kind == FIXTURE_KIND else FROZEN_ORIGINAL_AUDIT_SHA256
        ),
    ) == "COMPLETE")
    return SavedSet(blobs[2], blobs[0], blobs[1], receipt_raw, ack_raw)


def _parent(root: Path, policy: str, profile: str, kind: str) -> str:
    import fcntl

    root = _root(root)
    revision = guard._checkout()
    if kind == SOURCE_KIND:
        _admit_historical_scenario(policy, profile)
        _grant(root, revision)
    else:
        require(kind == FIXTURE_KIND)
    name = _name(policy, profile)
    lockfd = os.open(root / LOCK, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(lockfd, 0o600)
        fcntl.flock(lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(not (root / MARKER).exists())
        require(not any((root / candidate).exists() for candidate in (
            name, name + ".staging", name + ".complete.json",
        )))
        scope = f"sf308-{name}-{os.getpid()}.scope"
        command = _command(root, policy, profile, kind, scope)
        nonce = secrets.token_hex(16)
        stage = root / (name + ".staging")
        stage.mkdir(mode=0o700)
        guard._json(root / MARKER, {
            "schema": "sf308-active-parent-v1",
            "nonce": nonce, "scope": scope,
            "revision": revision, "kind": kind,
            "policy": policy, "profile": profile,
            "parent_pid": os.getpid(),
        })
        guard._sync_dir(root)
        code: int | None = None
        try:
            with open(os.devnull, "wb") as quiet:
                result = subprocess.run(
                    command, stdout=quiet, stderr=quiet,
                    timeout=SF308_WALL_SECONDS + 45, check=False,
                )
            code = result.returncode
        except (OSError, subprocess.TimeoutExpired):
            pass
        # A diagnostic write must never prevent safe scope termination.
        inactive = guard._stop(scope)
        try:
            _record_parent_exit(root, name, code)
        except (OSError, AdmissionBlocked, guard.OperatorBlocked):
            pass  # No diagnostic is preferable to weakening fail-closed custody.
        if code != 0 or not inactive:
            if inactive:
                (root / MARKER).unlink()
                guard._sync_dir(root)
            raise AdmissionBlocked("WORKER_FAILED")
        worker = guard._read(stage / RECEIPT, root=root)
        receipt = json.loads(worker)
        require(
            receipt.get("schema") == "sf296-worker-receipt-v1"
            and receipt.get("nonce") == nonce and receipt.get("scope") == scope
            and receipt.get("revision") == revision
            and receipt.get("profile") == profile
            and receipt.get("attempt") == (1 if policy == POLICIES[0] else 2)
            and receipt.get("source_kind") == kind
            and receipt.get("identities") == guard._saved_ids(
                guard._read(stage / FILES[2], root=root)
            )
        )
        blobs = [guard._read(stage / item, root=root) for item in FILES]
        require(receipt.get("files") == {
            item: {"sha256": guard._sha(raw), "bytes": len(raw)}
            for item, raw in zip(FILES, blobs, strict=True)
        })
        from signalforge.research.prospective_saved_verifier import verify_v2_structure
        require(verify_v2_structure(
            blobs[2], blobs[0], blobs[1], science_scope="IS",
            historical_audit_sha256=(
                None if kind == FIXTURE_KIND else FROZEN_ORIGINAL_AUDIT_SHA256
            ),
        ) == "COMPLETE")
        guard._sync_dir(stage)
        guard._no_replace_directory(stage, root / name)
        guard._sync_dir(root)
        guard._json(root / (name + ".complete.json"), {
            "schema": "sf296-complete-set-v1",
            "name": name,
            "nonce": nonce, "scope": scope, "revision": revision,
            "scope_confirmed_inactive": True,
            "receipt_sha256": guard._sha(worker),
        })
        guard._sync_dir(root)
        (root / MARKER).unlink()
        try:
            guard._sync_dir(root)
        except OSError:
            pass
        _saved_set(root, policy, profile, kind, revision)
        return "COMPLETE"
    finally:
        os.close(lockfd)


def _compare(root: Path, kind: str) -> dict[str, object]:
    from signalforge.research.sf308_is_comparison import compare_saved_is_only

    root = _root(root)
    revision = guard._checkout()
    # v4 never grants a four-scenario historical comparison or economics.
    require(kind == FIXTURE_KIND)
    sets = {
        (policy, profile): _saved_set(root, policy, profile, kind, revision)
        for policy in POLICIES for profile in PROFILES
    }
    return compare_saved_is_only(
        sets, revision=revision, synthetic_test_only=(kind == FIXTURE_KIND),
    )


def _status(
    status: str, diagnostics: dict[str, object] | None = None,
    *, protected: bool = False,
) -> dict[str, object]:
    if protected:
        # Single-owner Option B operational status: never publish counts,
        # economic proxies, evidence details or variable error strings.
        return {
            "contract": "sf308-protected-owner-operational-status-v1",
            "status": (
                "COMPLETE" if status == "NON_ECONOMIC_EVIDENCE_VERIFIED"
                else "DENIED"
            ),
            "oos": "SEALED", "economic_release": "WITHHELD",
        }
    public: dict[str, object] = {
        "contract": "sf308-guarded-non-economic-v1",
        "status": status, "oos": "SEALED",
        "economic_release": "WITHHELD", "execution_valid": False,
        "protected_historical_authorised": (
            PROTECTED_EXECUTION_DECISION is not None
        ),
    }
    if status == "NON_ECONOMIC_EVIDENCE_VERIFIED" and diagnostics is not None:
        public["diagnostic_tier"] = diagnostics["status"]
        public["is_non_economic_counts"] = diagnostics["profiles"]
    return public


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--run-synthetic", action="store_true")
    group.add_argument("--run-historical", action="store_true")
    group.add_argument("--compare-synthetic", action="store_true")
    group.add_argument("--compare-historical", action="store_true")
    group.add_argument("--internal-worker", action="store_true",
                       help=argparse.SUPPRESS)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--policy", choices=POLICIES)
    parser.add_argument("--profile", choices=PROFILES)
    parser.add_argument("--kind", choices=(FIXTURE_KIND, SOURCE_KIND))
    diagnostics: dict[str, object] | None = None
    protected = False
    try:
        args = parser.parse_args(argv)
        protected = bool(args.run_historical or args.compare_historical)
        require(args.root is not None)
        if args.internal_worker:
            require(args.policy in POLICIES and args.profile in PROFILES
                    and args.kind in (FIXTURE_KIND, SOURCE_KIND))
            _worker(args.root, args.policy, args.profile, args.kind)
            return 0  # Worker stdout is suppressed by guarded parent.
        if args.run_synthetic or args.run_historical:
            require(args.policy in POLICIES and args.profile in PROFILES
                    and args.kind is None)
            kind = FIXTURE_KIND if args.run_synthetic else SOURCE_KIND
            status = "NON_ECONOMIC_EVIDENCE_VERIFIED" if _parent(
                args.root, args.policy, args.profile, kind,
            ) == "COMPLETE" else "WITHHELD"
        elif args.compare_synthetic or args.compare_historical:
            require(args.policy is None and args.profile is None
                    and args.kind is None)
            kind = FIXTURE_KIND if args.compare_synthetic else SOURCE_KIND
            result = _compare(args.root, kind)
            # A separately owner-granted protected study may expose only
            # approved IS counts. No R, trade, OOS event, masks or timestamps.
            diagnostics = result
            status = "NON_ECONOMIC_EVIDENCE_VERIFIED" if result else "WITHHELD"
        else:
            raise AdmissionBlocked("NO_OPERATION")
    except Exception:
        status = "VALIDATION_BLOCKED"
    print(json.dumps(_status(status, diagnostics, protected=protected),
                     sort_keys=True, separators=(",", ":")))
    return 0 if status == "NON_ECONOMIC_EVIDENCE_VERIFIED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
