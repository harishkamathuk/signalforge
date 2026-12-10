"""Admission orchestration and bounded memory-only serving."""

import threading
from datetime import UTC, datetime
from pathlib import Path

from signalforge.explorer.authority import AdmissionGuard, LiveAuthority
from signalforge.explorer.candles import read_candle_window
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.private_io import ApprovedReader, PinnedFileRef, ReadBudget
from signalforge.explorer.projection import project_approved_decision
from signalforge.explorer.saved_evidence import admit_saved_lanes, check_anchors
from signalforge.explorer.scope import FileRef, utc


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
                deadline = min(self._authority.checked_until,
                               utc(self._authority.scope.expires_at))
                ttl = min(15_000, int((deadline - datetime.now(UTC)).total_seconds() * 1000))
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
) -> ApprovedViewService:
    """One admission under live authority; no automatic retry or alternate case."""
    try:
        if guard is None:
            authority.refresh(datetime.now(UTC))
            guard = AdmissionGuard(authority)
        guard.check()
        scope = authority.scope
        check_anchors(scope)
        limits = scope.limits
        budget = ReadBudget(
            limits.max_total_read_bytes, limits.max_original_file_count,
            limits.max_component_bytes,
        )
        membership = {}
        markers = {".sf308-protected-active.json", ".sf308-verifier-active.json"}
        for lane in scope.sets:
            membership[lane.name] = frozenset({
                "source-quality.json", "strict-reference.json", "scenario-result.json",
                "actionable-decisions.json", "science-worker-receipt.json",
            })
            membership[lane.name + ".verified"] = frozenset({"source-replay-attestation.json"})
            markers.add(lane.name + ".staging")
        custody = ApprovedReader(
            Path(authority.config.custody_root),
            tuple(_pin(ref) for lane in scope.sets for ref in lane.refs()), budget,
            membership=membership, absent=frozenset(markers), check=guard.check,
        )
        lanes, causes = admit_saved_lanes(scope, custody)
        guard.check()
        raw = ApprovedReader(
            Path(authority.config.candle_source_root),
            tuple(_pin(ref) for chunk in scope.candle_binding.chunks
                  for ref in (chunk.raw, chunk.sidecar)), budget,
            accepted_modes=frozenset(scope.limits.accepted_raw_modes), check=guard.check,
        )
        candles = read_candle_window(scope, raw)
        guard.check()
        payload = project_approved_decision(lanes, causes, candles, scope).wire_bytes()
        del lanes, causes, candles
        if len(payload) > limits.max_view_bytes:
            raise AdapterUnavailable()
        guard.check()
        return ApprovedViewService(authority, payload)
    except Exception:
        raise AdapterUnavailable() from None
