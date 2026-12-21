"""Admission orchestration and bounded memory-only serving."""

import sys
import threading
from collections.abc import Callable
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path

from signalforge.explorer.authority import AdmissionGuard, LiveAuthority
from signalforge.explorer.candles import read_candle_window
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.diagnostics import OperationalFailure, Stage, StartupDiagnostics
from signalforge.explorer.inspection_scope import InspectionSelection, ProjectionSelection
from signalforge.explorer.private_io import (
    ApprovedReader,
    PinnedFileRef,
    ReadBudget,
    TrustedLocalReadMeter,
)
from signalforge.explorer.projection import project_approved_decision
from signalforge.explorer.saved_evidence import admit_saved_lanes, check_anchors
from signalforge.explorer.scope import ApprovedScope, FileRef, LaneKey, utc


def _pin(ref: FileRef) -> PinnedFileRef:
    return PinnedFileRef(ref.relative_path, ref.sha256, ref.size_bytes)


class ApprovedViewService:
    """A bounded view, cleared permanently when authority or service fails."""

    def __init__(self, authority: LiveAuthority, payload: bytes) -> None:
        self._authority = authority
        self._payload = payload
        self._lock = threading.Lock()
        remaining = (utc(authority.scope.expires_at) - datetime.now(UTC)).total_seconds()
        self._expiry = threading.Timer(max(0, remaining), self.close)
        self._expiry.daemon = True
        self._expiry.start()

    def get_snapshot(self) -> tuple[bytes, int]:
        """Serve only within the authority lease and a short browser lifetime."""
        with self._lock:
            if not self._payload:
                raise AdapterUnavailable()
            try:
                self._authority.refresh(datetime.now(UTC))
                ttl = min(15_000, int(self._authority.seconds_left() * 1000))
                if ttl <= 0:
                    raise AdapterUnavailable()
            except Exception:
                self._payload = b""
                raise AdapterUnavailable() from None
            return self._payload, ttl

    def get_view(self) -> bytes:
        """Return the same checked snapshot without transport metadata."""
        return self.get_snapshot()[0]

    def close(self) -> None:
        """Clear the service's view without persisting any result."""
        with self._lock:
            self._payload = b""
            self._expiry.cancel()


def build_approved_view(
    authority: LiveAuthority, guard: AdmissionGuard | None = None,
    *, diagnostics: StartupDiagnostics | None = None,
) -> ApprovedViewService:
    """One admission under live authority; no automatic retry or alternate case."""
    if guard is None:
        authority.refresh(datetime.now(UTC))
        guard = AdmissionGuard(authority)
    payload = extract_pinned_view(
        authority.scope, Path(authority.config.custody_root),
        Path(authority.config.candle_source_root), guard.check, diagnostics=diagnostics,
    )
    return ApprovedViewService(authority, payload)


def _saved_cohort_reader(
    scope: ApprovedScope | ProjectionSelection, custody_root: Path,
    budget: ReadBudget | TrustedLocalReadMeter,
    check: Callable[[], None],
) -> ApprovedReader:
    """Share exact custody membership with boundary admission."""
    membership = {}
    markers = {".sf308-protected-active.json", ".sf308-verifier-active.json"}
    for lane in scope.sets:
        membership[lane.name] = frozenset({
            "source-quality.json", "strict-reference.json", "scenario-result.json",
            "actionable-decisions.json", "science-worker-receipt.json",
        })
        membership[lane.name + ".verified"] = frozenset({"source-replay-attestation.json"})
        markers.add(lane.name + ".staging")
    return ApprovedReader(
        custody_root,
        tuple(_pin(ref) for lane in scope.sets for ref in lane.refs()), budget,
        membership=membership, absent=frozenset(markers), check=check,
    )


def read_saved_cohort(
    scope: ApprovedScope | ProjectionSelection, custody_root: Path,
    budget: ReadBudget | TrustedLocalReadMeter,
    check: Callable[[], None], provenance: dict[str, object] | None,
) -> tuple[dict[LaneKey, dict[str, object]], dict[LaneKey, tuple[str, str | None]]]:
    """Share saved-lane authentication with boundary admission."""
    custody = _saved_cohort_reader(scope, custody_root, budget, check)
    return admit_saved_lanes(scope, custody, provenance=provenance)


def extract_pinned_view(
    scope: ApprovedScope | InspectionSelection, custody_root: Path, candle_root: Path,
    check: Callable[[], None], *, diagnostics: StartupDiagnostics | None = None,
    provenance: dict[str, object] | None = None,
) -> bytes:
    """Authenticate pinned inputs once; caller supplies its explicit authority boundary.

    Legacy admission and standing artifact creation have distinct policies.
    This callable never creates authority, consumes a session or runs research.
    """
    budget = None
    try:
        check()
        check_anchors(scope)
        limits = scope.limits
        budget = ReadBudget(
            limits.max_total_read_bytes, limits.max_original_file_count,
            limits.max_component_bytes,
        )
        custody = _saved_cohort_reader(scope, custody_root, budget, check)
        with diagnostics.stage(Stage.EVIDENCE) if diagnostics else nullcontext():
            lanes, causes = admit_saved_lanes(scope, custody, provenance=provenance)
        if diagnostics:
            diagnostics.record(
                "READ_BUDGET", Stage.EVIDENCE,
                debited_bytes=limits.max_total_read_bytes - budget.remaining_bytes,
                debited_reads=limits.max_original_file_count - budget.remaining_reads,
            )
        check()
        raw = ApprovedReader(
            candle_root,
            tuple(_pin(ref) for chunk in scope.candle_binding.chunks
                  for ref in (chunk.raw, chunk.sidecar)), budget,
            accepted_modes=frozenset(scope.limits.accepted_raw_modes), check=check,
        )
        with diagnostics.stage(Stage.CANDLES) if diagnostics else nullcontext():
            candles = read_candle_window(scope, raw)
        if diagnostics:
            diagnostics.record(
                "READ_BUDGET", Stage.CANDLES,
                debited_bytes=limits.max_total_read_bytes - budget.remaining_bytes,
                debited_reads=limits.max_original_file_count - budget.remaining_reads,
            )
        check()
        with diagnostics.stage(Stage.PROJECTION) if diagnostics else nullcontext():
            payload = project_approved_decision(lanes, causes, candles, scope).wire_bytes()
            del lanes, causes, candles
            if len(payload) > limits.max_view_bytes:
                raise AdapterUnavailable()
            check()
            return payload
    except OperationalFailure:
        raise
    except MemoryError:
        raise
    except Exception:
        raise AdapterUnavailable() from None
    finally:
        if diagnostics is not None and budget is not None:
            failing = sys.exception() is not None
            try:
                diagnostics.record(
                    "READ_BUDGET", diagnostics.last,
                    debited_bytes=limits.max_total_read_bytes - budget.remaining_bytes,
                    debited_reads=limits.max_original_file_count - budget.remaining_reads,
                )
            except Exception:
                if not failing:
                    raise
