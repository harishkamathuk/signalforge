"""Standing-local projection selection, separate from historical admission grants."""

from datetime import timedelta
from typing import Annotated, Literal

from pydantic import Field, model_validator

from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable, StrictModel
from signalforge.explorer.scope import (
    LANES,
    ApprovedScope,
    CandleBinding,
    Disclosure,
    Hex64,
    SavedSet,
    SourceBinding,
    utc,
)


class CreationLimits(StrictModel):
    """Finite projection-only workload limits; no protected execution policy changes."""

    max_component_bytes: Annotated[int, Field(gt=0, le=512 * 1024**2)]
    max_total_read_bytes: Annotated[int, Field(gt=0, le=2 * 1024**3)]
    max_original_file_count: Annotated[int, Field(ge=42, le=44)]
    max_view_bytes: Annotated[int, Field(gt=0, le=256 * 1024)]
    max_candle_rows: Annotated[int, Field(ge=6, le=120)]
    accepted_raw_modes: list[Literal[384, 420]]
    wall_seconds: Annotated[int, Field(gt=0, le=3600)] = 600
    cpu_seconds: Annotated[int, Field(gt=0, le=3600)] = 600
    memory_bytes: Annotated[int, Field(gt=0, le=8 * 1024**3)] = 4 * 1024**3


class ProjectionSelection(StrictModel):
    """Exact retained case/fields/pins, with no session grant, nonce or remote lease."""

    selected_decision_end: str
    is_start: str
    is_end: str
    context_start: str
    context_end: str
    source_binding: SourceBinding
    sets: Annotated[list[SavedSet], Field(min_length=4, max_length=4)]
    candle_binding: CandleBinding
    disclosure: Disclosure
    limits: CreationLimits

    @model_validator(mode="after")
    def check_selection(self) -> "ProjectionSelection":
        """Preserve first-case chronology, four lanes and independently pinned context."""
        left, right = utc(self.context_start), utc(self.context_end)
        decision = utc(self.selected_decision_end)
        s, c = self.source_binding, self.candle_binding
        if (utc(self.is_start) != IS_START or utc(self.is_end) != IS_END
                or not (IS_START <= left <= decision - timedelta(minutes=5)
                        < decision < right <= IS_END)
                or decision.minute % 5
                or any(t.second or t.microsecond for t in (left, right, decision))
                or not 6 <= (right - left) / timedelta(minutes=1) <= self.limits.max_candle_rows
                or {(v.policy, v.profile) for v in self.sets} != LANES
                or {(v.policy, v.profile) for v in self.disclosure.lanes} != LANES
                or any(len(v.fields) != len(set(v.fields)) for v in self.disclosure.lanes)
                or c.source_dataset_id != s.dataset_id or c.source_content_hash != s.content_hash
                or c.source_diagnostic_id != s.diagnostic_id
                or c.independent_audit_sha256 != s.independent_audit_sha256
                or not self.limits.accepted_raw_modes
                or len(set(self.limits.accepted_raw_modes)) != len(self.limits.accepted_raw_modes)):
            raise AdapterUnavailable()
        saved = [r for lane in self.sets for r in lane.refs()]
        candles = [r for chunk in c.chunks for r in (chunk.raw, chunk.sidecar)]
        if (len({r.relative_path for r in saved}) != len(saved)
                or len({r.relative_path for r in candles}) != len(candles)
                or len(saved + candles) > self.limits.max_original_file_count
                or sum(r.size_bytes for r in saved + candles) > self.limits.max_total_read_bytes
                or any(r.size_bytes > self.limits.max_component_bytes for r in saved + candles)):
            raise AdapterUnavailable()
        return self


class InspectionSelection(ProjectionSelection):
    """Unchanged, wholly-IS retained selection."""

    schema_id: Literal["sf335-standing-local-selection-v1"] = Field(alias="schema")

    @classmethod
    def from_retained_scope(cls, scope: ApprovedScope) -> "InspectionSelection":
        """Reuse immutable selection only; legacy temporal/session fields are not authority."""
        fields = {k: getattr(scope, k) for k in (
            "selected_decision_end", "is_start", "is_end", "context_start", "context_end",
            "source_binding", "sets", "candle_binding", "disclosure",
        )}
        limits = {k: getattr(scope.limits, k) for k in (
            "max_component_bytes", "max_total_read_bytes", "max_original_file_count",
            "max_view_bytes", "max_candle_rows", "accepted_raw_modes",
        )}
        return cls.model_validate({"schema": "sf335-standing-local-selection-v1", **fields,
                                   "limits": CreationLimits.model_validate(limits)})


class RepresentativeSelection(ProjectionSelection):
    """One separate decision; inherited candle pins identify the retained anchor only."""

    schema_id: Literal["sf367-representative-selection-v1"] = Field(alias="schema")
    parent_index: Annotated[int, Field(ge=0, lt=263)]
    manifest_sha256: Hex64
    parent_raw_sha256: Hex64
    # The frozen SF088 manifest retains digests, not historical byte lengths.
    size_policy: Literal["OBSERVED_RESOURCE_ONLY"]


class BoundaryLineage(StrictModel):
    """The admitted parent's private proof, never returned by Atlas."""

    projector: Literal["sf367-selective-json-v1"]
    chunk_identity: str
    intersection_start: str
    intersection_end: str
    is_semantic_sha256: Hex64
    private_lineage_sha256: Hex64
    observed_resource_bytes: Annotated[int, Field(gt=0, le=512 * 1024**2)]
    complete: Literal[True]
