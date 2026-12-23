"""Read registered chart authority without reopening original evidence."""

import os
from datetime import timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from signalforge.explorer.artifact import (
    MAX_RECEIPT,
    ArtifactStore,
    QualificationStatus,
    Receipt,
    Registration,
    digest,
    encoded,
    metadata,
    private_dir,
    read_private,
)
from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable, AuthenticView
from signalforge.explorer.inspection_scope import (
    BoundaryLineage,
    InspectionSelection,
    RepresentativeSelection,
)
from signalforge.explorer.inventory_import import (
    authority_identity,
    reconcile_inventory,
    require_current_qualification,
)
from signalforge.explorer.scope import LANES, utc
from signalforge.persistence.research_chart import WITHHELD_R, projection, publish_chart, read_chart
from signalforge.persistence.research_inventory import _load
from signalforge.persistence.research_models import qualifications, studies
from signalforge.persistence.research_provenance import OriginalLane, StudyProvenance
from signalforge.research.delta_historical_dataset_acquisition import (
    _sha256_json,
    build_sf088_chunk_plan,
)
from signalforge.research.scenario_execution import ScenarioAssumptionSet


def representative_case(store: ArtifactStore, case: str) -> str:
    """Exactly one additional slot per original registered case."""
    return "sf367-representative-" + digest(store._key(case).encode())[:40]


def registered_receipt(store: ArtifactStore, case: str) -> tuple[Registration, Receipt, bytes]:
    reg_raw = read_private(store.root / "registrations" / (store._key(case) + ".json"), 4096)
    reg = Registration.model_validate(metadata(reg_raw))
    obj = private_dir(store.root / "objects" / reg.object_key)
    receipt_raw = read_private(obj / "receipt.json", MAX_RECEIPT)
    receipt = Receipt.model_validate(metadata(receipt_raw))
    if (digest(receipt_raw) != reg.receipt_sha256
            or receipt.payload_sha256 != reg.payload_sha256
            or receipt.selection_sha256 != reg.selection_sha256
            or receipt.qualification_sha256 != reg.qualification_sha256):
        raise AdapterUnavailable()
    return reg, receipt, reg_raw


def verify_representative_selection(
    original: InspectionSelection, selection: RepresentativeSelection,
) -> None:
    """Only the selected window and explicit boundary parent may differ."""
    changed = {"schema_id", "selected_decision_end", "context_start", "context_end"}
    if (selection.model_dump(include=set(InspectionSelection.model_fields) - changed)
            != original.model_dump(exclude=changed)
            or selection.selected_decision_end == original.selected_decision_end):
        raise AdapterUnavailable()


def verify_boundary_lineage(selection: RepresentativeSelection, identity: StudyProvenance,
                            lineage: BoundaryLineage) -> None:
    plan = build_sf088_chunk_plan()
    chunk = plan[selection.parent_index]
    left, right = max(chunk.start, IS_START), min(chunk.end, IS_END)
    if (not (chunk.start < IS_START or chunk.end > IS_END)
            or not left <= utc(selection.context_start) < utc(selection.context_end) <= right
            or lineage.chunk_identity != chunk.identity
            or lineage.intersection_start != left.isoformat()
            or lineage.intersection_end != right.isoformat()
            or lineage.observed_resource_bytes > selection.limits.max_component_bytes):
        raise AdapterUnavailable()
    expected = _sha256_json({
        "schema": "sf367-boundary-is-source-admission-v1", "projector": lineage.projector,
        "study": digest(identity.canonical().encode()), "qualification": identity.qualification_id,
        "authority": identity.status_authority_sha256, "manifest": selection.manifest_sha256,
        "audit": identity.original_audit_sha256, "diagnostic": identity.source_diagnostic_id,
        "parent": selection.parent_raw_sha256, "chunk": chunk.identity,
        "chunk_start": chunk.start.isoformat(), "chunk_end": chunk.end.isoformat(),
        "left": left.isoformat(), "right": right.isoformat(),
        "size_policy": selection.size_policy, "historical_size": None,
        "is_semantic": lineage.is_semantic_sha256, "complete": True,
    })
    if lineage.private_lineage_sha256 != expected:
        raise AdapterUnavailable()


def projection_for_key(
    store: ArtifactStore, case: str, identity: StudyProvenance, key: str | None,
) -> dict[str, Any] | None:
    original = registered_projection(store, case, identity)
    if key is None or key == original["decision_end"]:
        return original
    extra = representative_case(store, case)
    if not os.path.lexists(store.root / "registrations" / (extra + ".json")):
        return None
    _, receipt, _ = registered_receipt(store, extra)
    if receipt.schema_id != "sf367-representative-publication-v1":
        raise AdapterUnavailable()
    selection = RepresentativeSelection.model_validate(receipt.provenance["selection"])
    return (registered_projection(store, case, identity, representative=True)
            if key == selection.selected_decision_end else None)


def _snapshot_case_digests(
    store: ArtifactStore, case: str,
) -> tuple[str, str, str, str, str]:
    """Capture immutable file digests for registration, status, receipt and view."""
    key = store._key(case)
    reg_raw = read_private(store.root / "registrations" / (key + ".json"), 4096)
    reg = Registration.model_validate(metadata(reg_raw))
    status_raw = read_private(store.root / "status" / (key + ".json"), 4096)
    obj = private_dir(store.root / "objects" / reg.object_key)
    receipt_raw = read_private(obj / "receipt.json", MAX_RECEIPT)
    view_raw = read_private(obj / "view.json", 256 * 1024)
    receipt_sha = digest(receipt_raw)
    view_sha = digest(view_raw)
    if receipt_sha != reg.receipt_sha256 or view_sha != reg.payload_sha256:
        raise AdapterUnavailable()
    return (reg.object_key, digest(reg_raw), digest(status_raw), receipt_sha, view_sha)


def _verify_case_digests(
    store: ArtifactStore, case: str, expected: tuple[str, str, str, str, str],
) -> None:
    """Verify live registration, status, receipt and underlying view bytes match."""
    object_key, reg_sha, status_sha, receipt_sha, view_sha = expected
    key = store._key(case)
    reg_raw = read_private(store.root / "registrations" / (key + ".json"), 4096)
    if digest(reg_raw) != reg_sha:
        raise AdapterUnavailable()
    status_raw = read_private(store.root / "status" / (key + ".json"), 4096)
    if digest(status_raw) != status_sha:
        raise AdapterUnavailable()
    obj = private_dir(store.root / "objects" / object_key)
    if (digest(read_private(obj / "receipt.json", MAX_RECEIPT)) != receipt_sha
            or digest(read_private(obj / "view.json", 256 * 1024)) != view_sha):
        raise AdapterUnavailable()


class AnchorLookup:
    """Operation-local authenticated anchor and optional representative lookup.

    Authenticates the anchor (and optional representative) once at operation
    entry, then verifies live authority, revocation, qualification, and exact
    registration/status/receipt/view digests on every decision before returning
    None for non-matching keys or running live projection_for_key for matching
    keys. Never persisted across operations.
    """

    def __init__(
        self, store: ArtifactStore, case: str, identity: StudyProvenance,
    ) -> None:
        self._store = store
        self._case = case
        self._identity = identity
        # Capture file digests before full authentication and re-verify after,
        # binding the authenticated decision_end to the exact same snapshot.
        self._original_snapshot = _snapshot_case_digests(store, case)
        original = registered_projection(store, case, identity)
        _verify_case_digests(store, case, self._original_snapshot)
        self._original_key = str(original["decision_end"])
        self._extra_case = representative_case(store, case)
        self._extra_reg_path = store.root / "registrations" / (self._extra_case + ".json")
        self._extra_exists = os.path.lexists(self._extra_reg_path)
        self._extra_key: str | None = None
        self._extra_snapshot: tuple[str, str, str, str, str] | None = None
        if self._extra_exists:
            self._extra_snapshot = _snapshot_case_digests(store, self._extra_case)
            rep = registered_projection(store, case, identity, representative=True)
            _verify_case_digests(store, self._extra_case, self._extra_snapshot)
            self._extra_key = str(rep["decision_end"])

    def lookup(self, key: str) -> dict[str, Any] | None:
        """Verify live anchor/representative integrity and resolve key."""
        if (authority_identity(self._store, self._case)
                != self._identity.status_authority_sha256):
            raise AdapterUnavailable()
        if (os.path.lexists(self._store.root / "projection.revoked")
                or os.path.lexists(self._store.root / "view.revoked")):
            raise AdapterUnavailable()
        qstatus = QualificationStatus.model_validate(metadata(read_private(
            self._store.root / "qualifications" / (self._identity.qualification_id + ".json"),
            4096,
        )))
        if (qstatus.qualification_sha256 != self._identity.qualification_id
                or qstatus.state != "VALID"):
            raise AdapterUnavailable()
        _verify_case_digests(self._store, self._case, self._original_snapshot)
        if os.path.lexists(self._extra_reg_path) != self._extra_exists:
            raise AdapterUnavailable()
        if self._extra_exists:
            if self._extra_snapshot is None:
                raise AdapterUnavailable()
            _verify_case_digests(self._store, self._extra_case, self._extra_snapshot)
        if key == self._original_key or (self._extra_exists and key == self._extra_key):
            return projection_for_key(self._store, self._case, self._identity, key)
        return None


def registered_projection(
    store: ArtifactStore, case: str, identity: StudyProvenance, *,
    representative: bool = False,
) -> dict[str, Any]:
    """Bind exact accepted artifact bytes to the admitted study."""
    try:
        return _registered_projection(store, case, identity, representative=representative)
    except Exception:
        raise AdapterUnavailable() from None


def _registered_projection(
    store: ArtifactStore, case: str, identity: StudyProvenance, *,
    representative: bool = False,
) -> dict[str, Any]:
    authority = authority_identity(store, case)
    require_current_qualification(store, case, identity.qualification_id)
    if authority != identity.status_authority_sha256:
        raise AdapterUnavailable()
    anchor_case = case
    if representative:
        anchor = registered_projection(store, case, identity)
        case = representative_case(store, case)
    reg, receipt, reg_raw = registered_receipt(store, case)
    require_current_qualification(store, case, identity.qualification_id)
    raw = store.load(case)
    if digest(raw) != reg.payload_sha256:
        raise AdapterUnavailable()
    selection: InspectionSelection | RepresentativeSelection
    if representative:
        if receipt.schema_id != "sf367-representative-publication-v1":
            raise AdapterUnavailable()
        selection = RepresentativeSelection.model_validate(receipt.provenance["selection"])
        _, original_receipt, _ = registered_receipt(store, anchor_case)
        original_selection = InspectionSelection.model_validate(
            original_receipt.provenance["selection"]
        )
        verify_representative_selection(original_selection, selection)
        verify_boundary_lineage(
            selection, identity, BoundaryLineage.model_validate(receipt.provenance["boundary"]),
        )
        if (receipt.provenance.get("anchor_authority_sha256") != authority
                or selection.selected_decision_end == anchor["decision_end"]):
            raise AdapterUnavailable()
    else:
        if receipt.schema_id != "sf335-private-publication-v1":
            raise AdapterUnavailable()
        selection = InspectionSelection.model_validate(receipt.provenance["selection"])
    if (digest(encoded(selection.model_dump(by_alias=True))) != reg.selection_sha256
            or selection.candle_binding.audit_binding.qualification_record_sha256
                != reg.qualification_sha256):
        raise AdapterUnavailable()
    proofs = receipt.provenance["validated_identities"]
    if (not isinstance(proofs, dict) or set(proofs) != {lane.name for lane in selection.sets}
            or len(proofs) != 4):
        raise AdapterUnavailable()
    source = selection.source_binding
    # SF365 admitted the original run identities from fully verified saved evidence.
    # The accepted SF335/PR361 receipt predates their inclusion in the receipt's
    # validated_identities; bind those existing immutable DB identities to the
    # independently registered result/oracle/custody pins, never invent a run.
    original_by_lane = {(item.path, item.profile): item for item in identity.lanes}
    original = []
    invariant = None
    for lane in sorted(selection.sets, key=lambda v: (v.policy, v.profile)):
        proof = proofs[lane.name]
        strategy = proof["strategy"]
        implementation = proof["implementation"]
        bound_source = proof["source"]
        window = proof["session_and_window"]
        assumptions = (ScenarioAssumptionSet.btc_ohlc_path_v1()
                       if lane.policy == "BTC_OHLC_PATH_V1"
                       else ScenarioAssumptionSet.btc_olhc_path_v1())
        if (bound_source["dataset_id"] != source.dataset_id
                or bound_source["content_hash"] != source.content_hash
                or bound_source["source_diagnostic_id"] != source.diagnostic_id
                or strategy["id"] != identity.strategy_id
                or strategy["version"] != identity.strategy_version
                or strategy["engine_calculation_version"] != identity.engine_calculation_version
                or strategy["config_hash"] != identity.config_hash
                or strategy["synthetic_fixture_identity"] is not None
                or implementation["revision"] != source.producer_revision
                or implementation["scenario_calculation_version"] != assumptions.calculation_version
                or window["is_start"] != selection.is_start
                or window["oos_start"] != selection.is_end
                or proof["classifications"]["source_quality"] != "VALIDATED_IS"
                or proof["classifications"]["execution_valid"] is not False
                or proof["result_sha256"] != lane.components.scenario_result.sha256
                or proof["oracle_sha256"] != lane.components.actionable_decisions.sha256):
            raise AdapterUnavailable()
        common = (strategy, bound_source, window,
                  {k: v for k, v in implementation.items() if k != "scenario_calculation_version"})
        if invariant is not None and invariant != common:
            raise AdapterUnavailable()
        invariant = common
        accepted = original_by_lane.get((lane.policy, lane.profile))
        custody_sha256 = digest(encoded(lane.records.model_dump()))
        if (accepted is None
                or accepted.result_sha256 != lane.components.scenario_result.sha256
                or accepted.oracle_sha256 != lane.components.actionable_decisions.sha256
                or accepted.custody_sha256 != custody_sha256
                or ((representative or "scenario_run_id" in proof)
                    and proof.get("scenario_run_id") != accepted.run_id)):
            raise AdapterUnavailable()
        original.append(OriginalLane.model_validate({
            "path": lane.policy, "profile": lane.profile, "run_id": accepted.run_id,
            "result_sha256": lane.components.scenario_result.sha256,
            "oracle_sha256": lane.components.actionable_decisions.sha256,
            "custody_sha256": custody_sha256,
        }))
    reconstructed = StudyProvenance.model_validate({
        "qualification_id": reg.qualification_sha256, "status_authority_sha256": authority,
        "dataset_id": source.dataset_id, "source_content_hash": source.content_hash,
        "source_diagnostic_id": source.diagnostic_id,
        "original_audit_sha256": source.independent_audit_sha256,
        "matrix_sha256": source.matrix_sha256, "strategy_id": identity.strategy_id,
        "strategy_version": identity.strategy_version, "config_hash": identity.config_hash,
        "engine_calculation_version": identity.engine_calculation_version,
        "producer_revision": source.producer_revision,
        "verifier_revision": source.verifier_revision,
        "is_start": selection.is_start, "is_end": selection.is_end, "lanes": original,
    })
    if reconstructed.canonical() != identity.canonical():
        raise AdapterUnavailable()
    parsed = AuthenticView.model_validate_json(raw)
    context_end = (utc(parsed.candles[-1].bucket_start) + timedelta(minutes=1)).isoformat()
    volume_unit = (selection.candle_binding.volume_unit
                   if selection.disclosure.allow_context_volume else "UNAVAILABLE")
    if (parsed.decision.signal_interval_end != selection.selected_decision_end
            or parsed.candles[0].bucket_start != selection.context_start
            or context_end != selection.context_end
            or parsed.units.price_unit != selection.candle_binding.price_unit
            or parsed.units.price_basis != selection.candle_binding.price_basis
            or parsed.units.volume_unit != volume_unit):
        raise AdapterUnavailable()
    view = parsed.model_dump(exclude={"schema_id", "provenance", "view_id",
                                      "certainty", "execution_valid", "window"})
    for policy in selection.disclosure.lanes:
        lane = view["lanes"][policy.profile][policy.policy]
        if not {"membership", "state", "reason"} <= set(policy.fields):
            raise AdapterUnavailable()
        if lane["membership"] == "CREATED":
            for field in ("entry_price", "modeled_stop_price", "modeled_target_price",
                          "exit_price", "r"):
                if field not in policy.fields and lane[field] != WITHHELD_R:
                    raise AdapterUnavailable()
            lane["r"] = WITHHELD_R
            required = {"terminal_event_bucket", "valid_until_boundary", "strategy_cutoff_boundary"}
            if not required <= set(policy.fields):
                raise AdapterUnavailable()
            if (lane["state"] == "CLOSED"
                    and not {"entry_bucket", "exit_bucket"} <= set(policy.fields)):
                raise AdapterUnavailable()
        elif "blocking_state" not in policy.fields:
            raise AdapterUnavailable()
    if {(v.policy, v.profile) for v in selection.disclosure.lanes} != LANES:
        raise AdapterUnavailable()
    binding = {
        "schema": "sf367-chart-binding-v1", "registration_sha256": digest(reg_raw),
        "receipt_sha256": reg.receipt_sha256, "payload_sha256": reg.payload_sha256,
        "selection_sha256": reg.selection_sha256, "qualification_id": reg.qualification_sha256,
        "status_authority_sha256": authority,
        "study_provenance_sha256": digest(identity.canonical().encode()),
        "creator_revision": receipt.creator_revision,
    }
    key = digest(encoded({
        "domain": "sf367-chart-source-v1", "classification": "AUTHENTIC",
        "dataset_id": identity.dataset_id, "source_content_hash": identity.source_content_hash,
        "source_diagnostic_id": identity.source_diagnostic_id,
        "original_audit_sha256": identity.original_audit_sha256,
    }))
    require_current_qualification(store, case, identity.qualification_id)
    require_current_qualification(store, anchor_case, identity.qualification_id)
    if (authority_identity(store, anchor_case) != authority or store.load(case) != raw
            or os.path.lexists(store.root / "projection.revoked")):
        raise AdapterUnavailable()
    return projection(identity.study_id(), "AUTHENTIC", key, binding, view)


def admitted_chart(connection: Connection, store: ArtifactStore, case: str,
                   *, publish: bool = False, representative: bool = False) -> tuple[str, str, bool]:
    """One registered chart only; caller owns commit and fresh reconciliation."""
    sid = reconcile_inventory(connection, store, case)
    rows, _, _, raw = _load(connection, sid)
    if raw is None:
        raise AdapterUnavailable()
    identity = StudyProvenance.model_validate_json(raw)
    expected = registered_projection(store, case, identity, representative=representative)
    key = expected["decision_end"]
    created = publish_chart(connection, sid, expected) if publish else False
    if read_chart(connection, sid, key, rows, "AUTHENTIC", expected)["status"] != "AVAILABLE":
        raise AdapterUnavailable()
    require_current_qualification(store, case, identity.qualification_id)
    if (authority_identity(store, case) != identity.status_authority_sha256
            or registered_projection(store, case, identity, representative=representative)
            != expected):
        raise AdapterUnavailable()
    return sid, key, created


def current_qualification(connection: Connection, study_id: str, qid: str) -> None:
    if connection.scalar(sa.select(qualifications.c.valid).select_from(
        studies.join(qualifications),
    ).where(studies.c.study_id == study_id, studies.c.qualification_id == qid)) is not True:
        raise AdapterUnavailable()
