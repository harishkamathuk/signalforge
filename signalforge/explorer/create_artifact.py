"""One bounded standing-local projection from retained accepted qualification.

Only this side of the artifact boundary imports original readers. No new study,
selection, producer, verifier, acquisition, remote grant or legacy session claim.
"""

import fcntl
import os
import resource
import signal
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from signalforge.explorer.artifact import (
    ArtifactStore,
    Receipt,
    digest,
    encoded,
    read_private,
)
from signalforge.explorer.authority import load_config
from signalforge.explorer.contracts import AdapterUnavailable, AuthenticView
from signalforge.explorer.diagnostics import AdmissionAbort, Category, Stage, StartupDiagnostics
from signalforge.explorer.inspection_scope import InspectionSelection
from signalforge.explorer.local_logs import LocalLogs
from signalforge.explorer.runtime_identity import require_disjoint
from signalforge.explorer.scope import ApprovedScope, strict_json
from signalforge.explorer.service import extract_pinned_view

AUTHORITY = "APPROVE_STANDING_LOCAL_IS_RESEARCH_AND_DEVELOPMENT_AUTHORITY_V1"
QUALIFICATION = "https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7497171995"


def retained_selection(config_path: Path, qualification_path: Path) -> tuple[
    InspectionSelection, Path, Path, bytes,
]:
    """Reconcile exact retained proof, original pins and unchanged selected case.

    This is verification of existing acceptance dependencies, not regeneration
    of qualification. A record digest alone is insufficient: checked fields
    below must match the archived scope and original accepted anchors during
    pinned extraction. The record's original audit linkage remains T2 owner-
    retained assurance, not a new independent audit invented by this function.
    """
    config = load_config(config_path)
    config_raw = read_private(config_path, 16 * 1024)
    scope = ApprovedScope.model_validate(strict_json(read_private(Path(config.scope_file),
                                                                64 * 1024)))
    if digest(config_raw) != scope.config_sha256:
        raise AdapterUnavailable()
    raw = read_private(qualification_path, 4 * 1024**2)
    selection = InspectionSelection.from_retained_scope(scope)
    validate_retained_qualification(selection, raw)
    return selection, Path(config.custody_root), Path(config.candle_source_root), raw


def validate_retained_qualification(selection: InspectionSelection, raw: bytes) -> None:
    """Check retained acceptance and every selected input dependency without original IO."""
    record = strict_json(raw)
    if not isinstance(record, dict):
        raise AdapterUnavailable()
    expected = {
        "schema": "sf335-private-preparation-record-v1", "four_lane_structure": "PASS",
        "candle_window": "PASS", "custody_anchors_matched": 16, "execution_valid": False,
        "strict_unknown_not_pass": True, "oos": "SEALED",
        "selected_decision_end": selection.selected_decision_end,
        "context_start": selection.context_start, "context_end": selection.context_end,
        "sets": [s.model_dump() for s in selection.sets],
        "candle_chunks": [c.model_dump() for c in selection.candle_binding.chunks],
        "disclosure": selection.disclosure.model_dump(),
    }
    binding = record.get("source_binding")
    if (digest(raw) != selection.candle_binding.audit_binding.qualification_record_sha256
            or any(record.get(k) != v for k, v in expected.items())
            or not isinstance(binding, dict) or not binding
            or any(selection.source_binding.model_dump().get(k) != v for k, v in binding.items())
            or not record.get("original_audit_linkage")):
        raise AdapterUnavailable()


@contextmanager
def publication_lock(root: Path) -> Iterator[None]:
    """One local projection at a time; lock release never consumes research authority."""
    fd = os.open(root / "creation.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def create_artifact(
    selection: InspectionSelection, custody_root: Path, candle_root: Path,
    qualification_raw: bytes, store: ArtifactStore, case: str, revision: str,
    diagnostics: StartupDiagnostics, logs: LocalLogs,
) -> None:
    """Authenticate once, publish atomically and retain failure diagnostics locally."""
    validate_retained_qualification(selection, qualification_raw)
    for path in (store.root,):
        require_disjoint(path, (custody_root, candle_root))
    store.require_available(case, digest(qualification_raw))
    with publication_lock(store.root):
        store.require_available(case, digest(qualification_raw))
        limits = selection.limits
        deadline = time.monotonic() + limits.wall_seconds
        def check() -> None:
            logs.check()
            if time.monotonic() >= deadline:
                raise AdmissionAbort(Category.ADMISSION_TIMEOUT)
            if os.path.lexists(store.root / "projection.revoked"):
                raise AdapterUnavailable()
        def interrupted(signum: int, frame: object) -> None:
            raise AdmissionAbort(Category.RESOURCE_EXHAUSTED if signum == signal.SIGXCPU
                                 else Category.ADMISSION_TIMEOUT)
        original_as = resource.getrlimit(resource.RLIMIT_AS)
        original_cpu = resource.getrlimit(resource.RLIMIT_CPU)
        handlers = {sig: signal.getsignal(sig) for sig in (signal.SIGALRM, signal.SIGXCPU)}
        try:
            # Creation has workload-specific finite ceilings, not a protected retry.
            # CPU RLIMIT is cumulative; add the already consumed Python CPU baseline.
            cpu = int(resource.getrusage(resource.RUSAGE_SELF).ru_utime
                      + resource.getrusage(resource.RUSAGE_SELF).ru_stime) + limits.cpu_seconds + 1
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            resource.setrlimit(resource.RLIMIT_AS,
                               (min(limits.memory_bytes, original_as[0]) if original_as[0] != -1
                                else limits.memory_bytes, original_as[1]))
            resource.setrlimit(resource.RLIMIT_CPU,
                               (min(cpu, original_cpu[0]) if original_cpu[0] != -1 else cpu,
                                original_cpu[1]))
            for sig in handlers:
                signal.signal(sig, interrupted)
            signal.setitimer(signal.ITIMER_REAL, limits.wall_seconds)
            provenance: dict[str, object] = {}
            raw = extract_pinned_view(selection, custody_root, candle_root, check,
                                      diagnostics=diagnostics, provenance=provenance)
            check()
            receipt = Receipt.model_validate({
                "schema": "sf335-private-publication-v1", "payload_sha256": digest(raw),
                "qualification_sha256": digest(qualification_raw),
                "selection_sha256": digest(encoded(selection.model_dump(by_alias=True))),
                "creator_revision": revision, "qualification_reference": QUALIFICATION,
                "authority": AUTHORITY,
                "provenance": {"selection": selection.model_dump(by_alias=True),
                               "validated_identities": provenance},
            })
            with diagnostics.stage(Stage.PROJECTION):
                store.publish(case, AuthenticView.model_validate_json(raw), receipt)
            logs.event("PUBLICATION_COMPLETE")
        except BaseException as exc:
            # Includes signals/resource aborts. Never store mixed messages or values.
            try:
                logs.event("PUBLICATION_FAILED", error=exc, mixed=True)
            except Exception:
                pass
            raise
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            resource.setrlimit(resource.RLIMIT_AS, original_as)
            resource.setrlimit(resource.RLIMIT_CPU, original_cpu)
            for sig, previous in handlers.items():
                signal.signal(sig, previous)
