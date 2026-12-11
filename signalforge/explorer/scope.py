"""Private scope schema for the proposed SF-335 one-decision admission."""

import json
from datetime import datetime, timedelta
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from signalforge.explorer.contracts import (
    IS_END,
    IS_START,
    AdapterUnavailable,
    StrictFalse,
    StrictModel,
    StrictTrue,
)

Hex64 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Revision = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{40}$")]
Positive = Annotated[int, Field(gt=0)]
Policy = Literal["BTC_OHLC_PATH_V1", "BTC_OLHC_PATH_V1"]
Profile = Literal["REFERENCE_RAW", "ADVERSE_RAW"]
LaneKey = tuple[str, str]
LANES = frozenset(
    (path, profile)
    for path in ("BTC_OHLC_PATH_V1", "BTC_OLHC_PATH_V1")
    for profile in ("REFERENCE_RAW", "ADVERSE_RAW")
)
FieldName = Literal[
    "membership", "state", "reason", "blocking_state", "terminal_event_bucket",
    "entry_bucket", "exit_bucket", "valid_until_boundary", "strategy_cutoff_boundary",
    "entry_price",
    "modeled_stop_price", "modeled_target_price", "exit_price", "r",
]


def strict_json(raw: bytes) -> object:
    """Reject duplicate object keys and nonfinite JSON constants."""
    def pairs(items: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in items:
            if key in result:
                raise AdapterUnavailable()
            result[key] = value
        return result

    def reject(_: str) -> object:
        raise AdapterUnavailable()

    result: object = json.loads(raw, object_pairs_hook=pairs, parse_constant=reject)
    return result


def utc(value: str) -> datetime:
    """Parse a canonical timezone-aware UTC timestamp."""
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise AdapterUnavailable() from None
    if parsed.isoformat() != value or parsed.utcoffset() != timedelta(0):
        raise AdapterUnavailable()
    return parsed


class FileRef(StrictModel):
    """Owner-retained independent pin, not an assertion derived at read time."""

    role: str
    relative_path: str
    sha256: Hex64
    size_bytes: Positive


class Components(StrictModel):
    """Exactly four saved component roles."""

    source_quality: FileRef
    strict_reference: FileRef
    scenario_result: FileRef
    actionable_decisions: FileRef


class Records(StrictModel):
    """Exactly six custody record roles."""

    worker_receipt: FileRef
    producer_ack: FileRef
    source_replay_attestation: FileRef
    verifier_ack: FileRef
    execution_consumed: FileRef
    verification_consumed: FileRef


class SavedSet(StrictModel):
    """Exact registered lane and retained pins."""

    policy: Policy
    profile: Profile
    name: str
    components: Components
    records: Records

    def refs(self) -> tuple[FileRef, ...]:
        """List only explicitly pinned resources, not directory contents."""
        c, r = self.components, self.records
        return (
            c.source_quality, c.strict_reference, c.scenario_result, c.actionable_decisions,
            r.worker_receipt, r.producer_ack, r.source_replay_attestation, r.verifier_ack,
            r.execution_consumed, r.verification_consumed,
        )

    @model_validator(mode="after")
    def check_roles(self) -> "SavedSet":
        """Bind all role paths to the registered set, including consumed records."""
        name = f"science-{self.policy.lower()}-{self.profile.lower()}"
        expected = {
            "source_quality": f"{name}/source-quality.json",
            "strict_reference": f"{name}/strict-reference.json",
            "scenario_result": f"{name}/scenario-result.json",
            "actionable_decisions": f"{name}/actionable-decisions.json",
            "worker_receipt": f"{name}/science-worker-receipt.json",
            "producer_ack": f"{name}.complete.json",
            "source_replay_attestation": f"{name}.verified/source-replay-attestation.json",
            "verifier_ack": f"{name}.verify-complete.json",
        }
        if name != self.name:
            raise AdapterUnavailable()
        for key, path in expected.items():
            obj = self.components if key in type(self.components).model_fields else self.records
            ref = getattr(obj, key)
            if ref.role != key or ref.relative_path != path:
                raise AdapterUnavailable()
        for key, prefix in (
            ("execution_consumed", "execution"), ("verification_consumed", "verify"),
        ):
            ref = getattr(self.records, key)
            stem = f"{prefix}-consumed-"
            if (ref.role != key or not ref.relative_path.startswith(stem)
                    or not ref.relative_path.endswith(".json")):
                raise AdapterUnavailable()
            digest = ref.relative_path[len(stem):-5]
            if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise AdapterUnavailable()
        return self


class SourceBinding(StrictModel):
    """Separate original producer/verifier identities from software revision."""

    source_kind: Literal["SF095_ORIGINAL_AUDITED"]
    dataset_id: str
    content_hash: Hex64
    diagnostic_id: Hex64
    independent_audit_sha256: Hex64
    historical_admission_contract: Literal["SF308_HISTORICAL_V1"]
    science_contract: Literal["sf308-scenario-conditioned-science-v2"]
    result_schema: Literal["scenario-result-v2"]
    report_contract: Literal["sf283-contained-gross-r-v1"]
    producer_revision: Revision
    verifier_revision: Revision
    matrix_sha256: Hex64


class AuditBinding(StrictModel):
    """Explicit owner-retained link to the accepted original audit."""

    basis: Literal["OWNER_RETAINED_ACCEPTED_ORIGINAL_AUDIT"]
    owner_scope_slot: str
    qualification_record_sha256: Hex64


class Chunk(StrictModel):
    """Exact raw capture and metadata pins for one original chunk."""

    index: Annotated[int, Field(ge=0, lt=263)]
    canonical_start: str
    canonical_end: str
    raw: FileRef
    sidecar: FileRef
    semantic_sha256: Hex64

    @model_validator(mode="after")
    def check_roles(self) -> "Chunk":
        """Reject alternate source paths and non-IS chunk bounds."""
        stem = f"pass-1/chunk-{self.index:06d}"
        if (self.raw.role != "raw" or self.sidecar.role != "sidecar"
                or self.raw.relative_path != stem + ".json"
                or self.sidecar.relative_path != stem + ".meta.json"
                or not IS_START <= utc(self.canonical_start) < utc(self.canonical_end) <= IS_END):
            raise AdapterUnavailable()
        return self


class CandleBinding(StrictModel):
    """Approved original-source linkage and interpretation."""

    source_dataset_id: str
    source_content_hash: Hex64
    source_diagnostic_id: Hex64
    independent_audit_sha256: Hex64
    audit_binding: AuditBinding
    price_unit: Literal["USD", "SOURCE_QUOTE_UNITS", "UNAVAILABLE"]
    price_basis: Literal["RAW_TRADED_SOURCE"]
    volume_unit: Literal["CONTRACT_COUNT", "UNAVAILABLE"]
    timestamp_unit: Literal["seconds"]
    timestamp_label: Literal["candle_open"]
    chunks: Annotated[list[Chunk], Field(min_length=1, max_length=2)]


class LaneDisclosure(StrictModel):
    """Per-lane allowlist; no arbitrary source dictionary output."""

    policy: Policy
    profile: Profile
    fields: list[FieldName]


class Disclosure(StrictModel):
    """Explicit chart and economics permissions."""

    allow_decision_times: StrictTrue
    allow_context_ohlc: StrictTrue
    allow_context_volume: bool
    lanes: Annotated[list[LaneDisclosure], Field(min_length=4, max_length=4)]


class Limits(StrictModel):
    """Finite operator-approved bounds, further constrained by reviewed ceilings."""

    max_component_bytes: Annotated[int, Field(gt=0, le=512 * 1024**2)]
    max_total_read_bytes: Annotated[int, Field(gt=0, le=2 * 1024**3)]
    max_original_file_count: Annotated[int, Field(ge=42, le=44)]
    max_decoded_memory_bytes: Annotated[int, Field(gt=0, le=4 * 1024**3)]
    max_startup_seconds: Annotated[int, Field(gt=0, le=120)]
    max_cpu_seconds: Annotated[int, Field(gt=0, le=120)]
    max_view_bytes: Annotated[int, Field(gt=0, le=256 * 1024)]
    max_candle_rows: Annotated[int, Field(ge=6, le=120)]
    accepted_raw_modes: Annotated[list[Literal[384, 420]], Field(min_length=1, max_length=2)]


class LocalConfig(StrictModel):
    """Configuration selects private controls; it is not permission."""

    schema_id: Literal["sf335-local-explorer-config-v1"] = Field(alias="schema")
    mode: Literal["AUTHENTIC_IS_SINGLE_DECISION"]
    control_root: str
    scope_file: str
    custody_root: str
    candle_source_root: str
    web_port: Literal[4174]


class ApprovedScope(StrictModel):
    """Proposed exact finite grant; requires separate authenticated owner decision."""

    schema_id: Literal["sf335-is-single-decision-read-only-v1"] = Field(alias="schema")
    approval_slot: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{16,128}$")]
    owner_uid: Positive
    owner_login: Literal["harishkamathuk"]
    recipient: Literal["harishkamathuk"]
    commitment_nonce: Hex64
    runtime_sha256: Hex64
    config_sha256: Hex64
    software_revision: Revision
    implementation_pr_number: Positive
    not_before: str
    expires_at: str
    revoked: StrictFalse
    selected_decision_end: str
    is_start: str
    is_end: str
    context_start: str
    context_end: str
    source_binding: SourceBinding
    sets: Annotated[list[SavedSet], Field(min_length=4, max_length=4)]
    candle_binding: CandleBinding
    disclosure: Disclosure
    limits: Limits
    allow_mixed_saved_authentication: StrictTrue
    allow_full_saved_structure_checks: StrictTrue
    public_approval_lease_seconds: Annotated[int, Field(gt=0, le=120)]
    allow_manual_same_scope_restart: bool

    @model_validator(mode="after")
    def check_scope(self) -> "ApprovedScope":
        """Enforce the first chart subset and exact four lanes before original IO."""
        start, end = utc(self.is_start), utc(self.is_end)
        left, right = utc(self.context_start), utc(self.context_end)
        decision = utc(self.selected_decision_end)
        if ((start, end) != (IS_START, IS_END)
                or not start <= left <= decision - timedelta(minutes=5) < decision < right <= end
                or decision.minute % 5
                or any(t.second or t.microsecond for t in (left, right, decision))
                or not 6 <= (right - left) / timedelta(minutes=1) <= self.limits.max_candle_rows
                or not timedelta(0) < utc(self.expires_at) - utc(self.not_before)
                    <= timedelta(minutes=60)):
            raise AdapterUnavailable()
        if {(s.policy, s.profile) for s in self.sets} != LANES:
            raise AdapterUnavailable()
        if {(s.policy, s.profile) for s in self.disclosure.lanes} != LANES:
            raise AdapterUnavailable()
        if any(len(s.fields) != len(set(s.fields)) for s in self.disclosure.lanes):
            raise AdapterUnavailable()
        c, s = self.candle_binding, self.source_binding
        if (c.source_dataset_id != s.dataset_id or c.source_content_hash != s.content_hash
                or c.source_diagnostic_id != s.diagnostic_id
                or c.independent_audit_sha256 != s.independent_audit_sha256
                or c.audit_binding.owner_scope_slot != self.approval_slot):
            raise AdapterUnavailable()
        saved_refs = [f for lane in self.sets for f in lane.refs()]
        candle_refs = [f for chunk in c.chunks for f in (chunk.raw, chunk.sidecar)]
        refs = saved_refs + candle_refs
        if (len({f.relative_path for f in saved_refs}) != len(saved_refs)
                or len({f.relative_path for f in candle_refs}) != len(candle_refs)
                or len(refs) > self.limits.max_original_file_count
                or sum(f.size_bytes for f in refs) > self.limits.max_total_read_bytes
                or any(f.size_bytes > self.limits.max_component_bytes for f in refs)):
            raise AdapterUnavailable()
        return self
