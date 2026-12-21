"""Authenticate and select one saved IS decision without historical replay.

The existing path-based reader is intentionally not invoked: its implicit
receipt-derived reads would escape the new exact allowlist/budget. Reuse its
receipt, ACK and attestation contracts over independently pinned bytes instead.
"""

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any

from scripts import sf308_protected_v2_custody as custody
from scripts.sf308_is_private_disclosure import (
    ACCEPTED_MATRIX_SHA256,
    ACCEPTED_ORIGINAL_SET_IDENTITIES,
    APPROVED_HISTORICAL_REVISION,
)
from signalforge.config.identity import config_hash
from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable
from signalforge.explorer.inspection_scope import InspectionSelection, ProjectionSelection
from signalforge.explorer.private_io import ApprovedReader
from signalforge.explorer.scope import ApprovedScope, LaneKey, SavedSet, strict_json, utc
from signalforge.research.btc_raw_diagnostic_input import (
    FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
    FROZEN_FIVE_MINUTE_CLOSE_SHA256,
    FROZEN_ORIGINAL_AUDIT_SHA256,
    FROZEN_PROVISIONAL_REPORT_SHA256,
)
from signalforge.research.historical_execution import HistoricalExecutionAssumptionProfile
from signalforge.research.prospective_saved_verifier import verify_scenario_v2_saved_structure
from signalforge.research.scenario_execution import ScenarioAssumptionSet
from signalforge.research.scenario_reportability import (
    _decode_canonical,
    _map,
    _source_quality,
    _strict_reference,
)
from signalforge.research.sf308_science_v2 import (
    ORACLE_SCHEMA,
    SCIENCE_CONTRACT,
    cross_lane_decision_causes,
)

OOS_END = datetime(2026, 10, 30, tzinfo=UTC)
_EXPECTED_FIXTURE_IDENTITY: str | None = None


def _require(condition: bool) -> None:
    if not condition:
        raise AdapterUnavailable()


def _record(raw: bytes) -> dict[str, Any]:
    value = strict_json(raw)
    if not isinstance(value, dict):
        raise AdapterUnavailable()
    return value


def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def check_anchors(scope: ApprovedScope | ProjectionSelection) -> None:
    """Check independent accepted original identities before any original IO."""
    s = scope.source_binding
    _require(
        s.content_hash == FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH
        and s.diagnostic_id == FROZEN_PROVISIONAL_REPORT_SHA256
        and s.independent_audit_sha256 == FROZEN_ORIGINAL_AUDIT_SHA256
        and s.matrix_sha256 == ACCEPTED_MATRIX_SHA256
        and s.producer_revision == s.verifier_revision == APPROVED_HISTORICAL_REVISION
    )
    for lane in scope.sets:
        r = lane.records
        _require({
            "worker_receipt_sha256": r.worker_receipt.sha256,
            "parent_ack_sha256": r.producer_ack.sha256,
            "source_replay_attestation_sha256": r.source_replay_attestation.sha256,
            "verifier_parent_ack_sha256": r.verifier_ack.sha256,
        } == ACCEPTED_ORIGINAL_SET_IDENTITIES[lane.name])


def _check_consumed(raw: bytes, kind: str, permit: str, nonce: str) -> None:
    record = _record(raw)
    _require(
        record.get("schema") == "sf308-protected-permit-consumption-v1"
        and record.get("kind") == kind
        and record.get("permit_sha256") == permit
        and record.get("verifier_nonce") == nonce
    )


def authenticate_lane(
    scope: ApprovedScope | ProjectionSelection, lane: SavedSet, reader: ApprovedReader,
    used: tuple[set[str], set[str], set[str]],
) -> dict[str, bytes]:
    """Authenticate complete pinned components and custody without economic decoding."""
    s, c, r, name = scope.source_binding, lane.components, lane.records, lane.name
    reader.require_absent(name + ".staging")
    reader.check_membership(name)
    reader.check_membership(name + ".verified")
    blobs = {
        "source-quality.json": reader.read(c.source_quality.relative_path),
        "strict-reference.json": reader.read(c.strict_reference.relative_path),
        "scenario-result.json": reader.read(c.scenario_result.relative_path),
        "actionable-decisions.json": reader.read(c.actionable_decisions.relative_path),
    }
    worker_raw = reader.read(r.worker_receipt.relative_path)
    ack_raw = reader.read(r.producer_ack.relative_path)
    att_raw = reader.read(r.source_replay_attestation.relative_path)
    verifier_raw = reader.read(r.verifier_ack.relative_path)
    worker, ack, parent = map(_record, (worker_raw, ack_raw, verifier_raw))
    lineage = {
        "source_generation": "generation-0001",
        "independent_audit_sha256": FROZEN_ORIGINAL_AUDIT_SHA256,
        "source_diagnostic_id": FROZEN_PROVISIONAL_REPORT_SHA256,
        "dataset_content_hash": FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
        "five_minute_close_sha256": FROZEN_FIVE_MINUTE_CLOSE_SHA256,
    }
    execution, verification = worker.get("execution_grant_sha256"), parent.get("permit_sha256")
    _require(isinstance(execution, str) and isinstance(verification, str))
    assert isinstance(execution, str) and isinstance(verification, str)
    # Derive expected names only for equality to the pre-approved pinned names;
    # never open a receipt-selected path.
    _require(r.execution_consumed.relative_path == f"execution-consumed-{execution}.json")
    _require(r.verification_consumed.relative_path == f"verify-consumed-{verification}.json")
    for record, permit in ((worker, execution), (parent, verification)):
        for seen, value in zip(used, (record.get("scope"), record.get("nonce"), permit),
                               strict=True):
            if not isinstance(value, str) or not value or value in seen:
                raise AdapterUnavailable()
            seen.add(value)
    _require(worker == custody.worker_receipt(
        revision=s.producer_revision, policy=lane.policy, profile=lane.profile,
        source_kind=custody.SOURCE_KIND, nonce=worker["nonce"], scope=worker["scope"],
        source_identity=s.content_hash, matrix_sha256=s.matrix_sha256, blobs=blobs,
        source_lineage=lineage, execution_grant_sha256=execution,
    ))
    _require(ack == custody.parent_ack(
        name=name, worker=worker_raw, revision=s.producer_revision,
        nonce=worker["nonce"], scope=worker["scope"],
    ))
    _require(
        parent.get("schema") == "sf308-verifier-parent-ack-v1"
        and parent.get("name") == name
        and parent.get("scope_confirmed_inactive") is True
        and parent.get("verifier_revision") == s.verifier_revision
        and parent.get("attestation_sha256") == _digest(att_raw)
    )
    _check_consumed(reader.read(r.execution_consumed.relative_path),
                    "execution", execution, "scenario-" + name)
    _check_consumed(reader.read(r.verification_consumed.relative_path),
                    "verify", verification, parent["nonce"])
    # Construct expected bytes in memory only; this is comparison with the
    # pre-existing detached attestation, not creation of fresh replay proof.
    _record(att_raw)
    custody.require_attestation(att_raw, expected=custody.verifier_attestation(
        permit_sha256=verification, revision=s.verifier_revision,
        source_identity=s.content_hash, matrix_sha256=s.matrix_sha256,
        policy=lane.policy, profile=lane.profile, worker_bytes=worker_raw,
        ack_bytes=ack_raw, blobs=blobs,
    ))
    return blobs


def _read_lane(
    scope: ApprovedScope | ProjectionSelection, lane: SavedSet, reader: ApprovedReader,
    used: tuple[set[str], set[str], set[str]],
    provenance: dict[str, object] | None = None,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    s, name = scope.source_binding, lane.name
    blobs = authenticate_lane(scope, lane, reader, used)
    _require(verify_scenario_v2_saved_structure(
        blobs["scenario-result.json"], blobs["source-quality.json"],
        blobs["strict-reference.json"], historical_audit_sha256=s.independent_audit_sha256,
    ) == "COMPLETE")
    envelope = _decode_canonical(blobs["scenario-result.json"])
    manifest = _map(envelope["manifest"], "manifest")
    result = _map(envelope["result"], "result")
    oracle = _decode_canonical(blobs["actionable-decisions.json"])
    window = manifest["session_and_window"]
    _require((window["is_start"], window["oos_start"], window["measured_end"])
             == (IS_START.isoformat(), IS_END.isoformat(), OOS_END.isoformat()))
    bounds = {"IS": (IS_START, IS_END), "OOS": (IS_END, OOS_END)}
    _source_quality(_decode_canonical(blobs["source-quality.json"]), bounds,
                    qualified_windows=frozenset({"IS"}))
    strict = _strict_reference(_decode_canonical(blobs["strict-reference.json"]),
                               bounds, manifest, qualified_windows=frozenset())
    _require(_map(strict["IS"], "strict_is")["assessment"] in (
        "COMPLETE", "ASSESSED_ZERO_ELIGIBLE", "ELIGIBLE_UNASSESSED",
        "ELIGIBILITY_INDETERMINATE",
    ))
    if provenance is not None:
        provenance[name] = {"strict_is_assessment": _map(strict["IS"], "strict_is")["assessment"],
                            "source_quality": "VALIDATED_IS", "execution_valid": False}
    return manifest, result, oracle


def _common_identity(
    scope: ApprovedScope | ProjectionSelection, lane: SavedSet,
    manifest: dict[str, Any], oracle: dict[str, Any],
) -> tuple[dict[str, Any], set[str]]:
    s = scope.source_binding
    strategy, source = manifest["strategy"], manifest["source"]
    assumptions = (ScenarioAssumptionSet.btc_ohlc_path_v1()
                   if lane.policy == "BTC_OHLC_PATH_V1"
                   else ScenarioAssumptionSet.btc_olhc_path_v1())
    fills = (HistoricalExecutionAssumptionProfile.reference_raw()
             if lane.profile == "REFERENCE_RAW"
             else HistoricalExecutionAssumptionProfile.adverse_raw())
    _require(manifest["assumptions"] == {
        **assumptions.mapping(), "semantic_hash": assumptions.semantic_hash,
    } and manifest["fills"] == fills.semantic_mapping())
    _require(source["dataset_id"] == s.dataset_id and source["content_hash"] == s.content_hash
             and source["source_diagnostic_id"] == s.diagnostic_id
             and manifest["implementation"]["revision"] == s.producer_revision
             and strategy["id"] == "btc_momentum_baseline_v0"
             and strategy["version"] == "0.1.0-experimental"
             and strategy["engine_calculation_version"] == "engine-v1"
             and strategy["synthetic_fixture_identity"] == _EXPECTED_FIXTURE_IDENTITY
             and manifest["implementation"]["scenario_calculation_version"]
                 == assumptions.calculation_version)
    expected = {
        "schema_version": ORACLE_SCHEMA, "science_contract": SCIENCE_CONTRACT,
        "source_dataset_id": s.dataset_id, "source_content_hash": s.content_hash,
        "source_diagnostic_id": s.diagnostic_id, "strategy_id": strategy["id"],
        "strategy_version": strategy["version"], "strategy_config_hash": strategy["config_hash"],
        "engine_calculation_version": strategy["engine_calculation_version"],
        "repository_revision": s.producer_revision,
        "synthetic_fixture_identity": _EXPECTED_FIXTURE_IDENTITY,
        "is_start": scope.is_start, "oos_start": scope.is_end,
    }
    _require(all(oracle.get(k) == v for k, v in expected.items()))
    _require(oracle.get("oracle_id") == config_hash({
        "domain": ORACLE_SCHEMA, "evidence": {k: v for k, v in oracle.items() if k != "oracle_id"},
    }))
    visited, actions = oracle["visited_5m_decision_ends"], oracle["actionable_5m_decision_ends"]
    count = (IS_END - IS_START) // timedelta(minutes=5)
    _require(type(visited) is list and type(actions) is list
             and oracle.get("expected_5m_decisions") == count and len(visited) == count
             and all(t == (IS_START + timedelta(minutes=5 * (i + 1))).isoformat()
                     for i, t in enumerate(visited))
             and all(type(a) is str for a in actions))
    _require(len(actions) == len(set(actions)) and set(actions) <= set(visited))
    invariant = {k: manifest[k] for k in (
        "source", "strategy", "session_and_window", "resource_policy",
        "resource_policy_semantic_hash",
    )}
    # Calculation identity is path-specific, not a cross-lane invariant.
    invariant["implementation"] = {
        k: v for k, v in manifest["implementation"].items()
        if k != "scenario_calculation_version"
    }
    return invariant, set(actions)


def _retain_is(result: dict[str, Any], selected: str | None) -> dict[str, object]:
    # Retain only IS decision cohorts and the lifecycle fields needed by the
    # existing causal checker. Earlier IS blockers may terminate after split;
    # the terminal time is private checker input, never a browser field.
    causal_keys = (
        "opportunity_id", "signal_interval_start", "signal_interval_end", "state", "reason",
        "terminal_event_bucket", "entry_bucket", "exit_bucket",
        "valid_until_boundary", "strategy_cutoff_boundary",
    )
    economic_keys = ("entry_price", "modeled_stop_price", "modeled_target_price", "exit_price", "r")

    def retain(row: dict[str, Any]) -> dict[str, Any]:
        answer = {k: row[k] for k in causal_keys}
        # Only the selected contained outcome can carry economics beyond the
        # all-window verifier. Earlier blockers retain only causal lifecycle.
        if row["signal_interval_end"] == selected and (
            utc(row["terminal_event_bucket"]) < IS_END
        ):
            answer.update({k: row[k] for k in economic_keys})
        return answer
    blocked_keys = ("interval_start", "interval_end", "blocking_opportunity_id", "blocking_state")
    return {
        "outcomes": [retain(row) for row in result["outcomes"]
                     if IS_START < utc(row["signal_interval_end"]) <= IS_END],
        "blocked_decisions": [
            {k: row[k] for k in blocked_keys} for row in result["blocked_decisions"]
            if IS_START < utc(row["interval_end"]) <= IS_END
        ],
    }


def _admit_cohort(
    scope: ApprovedScope | ProjectionSelection, reader: ApprovedReader,
    *, provenance: dict[str, object] | None, include_selected_economics: bool,
) -> tuple[dict[LaneKey, dict[str, object]], set[str]]:
    check_anchors(scope)
    reader.require_absent(".sf308-protected-active.json")
    reader.require_absent(".sf308-verifier-active.json")
    used: tuple[set[str], set[str], set[str]] = (set(), set(), set())
    lanes: dict[LaneKey, dict[str, object]] = {}
    base: dict[str, Any] | None = None
    common: set[str] | None = None
    for lane in scope.sets:
        manifest, result, oracle = _read_lane(scope, lane, reader, used, provenance)
        invariant, actions = _common_identity(scope, lane, manifest, oracle)
        if provenance is not None:
            provenance[lane.name] = {
                "classifications": provenance.get(lane.name),
                "strategy": manifest["strategy"], "implementation": manifest["implementation"],
                "source": manifest["source"], "session_and_window": manifest["session_and_window"],
                "scenario_run_id": result["scenario_run_id"],
                "result_sha256": lane.components.scenario_result.sha256,
                "oracle_sha256": lane.components.actionable_decisions.sha256,
            }
        _require(base is None or invariant == base)
        _require(common is None or actions == common)
        base, common = invariant, actions
        lanes[(lane.policy, lane.profile)] = _retain_is(
            result, scope.selected_decision_end if include_selected_economics else None,
        )
        del manifest, result, oracle
    _require(all(len(s) == 8 for s in used) and common is not None)
    assert common is not None
    reader.require_absent(".sf308-protected-active.json")
    reader.require_absent(".sf308-verifier-active.json")
    return lanes, common


def admit_saved_lanes(
    scope: ApprovedScope | ProjectionSelection, reader: ApprovedReader,
    *, provenance: dict[str, object] | None = None,
) -> tuple[dict[LaneKey, dict[str, object]], dict[LaneKey, tuple[str, str | None]]]:
    """Authenticate complete saved cohorts before selecting the approved exact key."""
    lanes, common = _admit_cohort(scope, reader, provenance=provenance,
                                  include_selected_economics=True)
    ledger = cross_lane_decision_causes(lanes, common, is_start=IS_START, oos_start=IS_END)
    selected = ledger.get(scope.selected_decision_end)
    if selected is None:
        raise AdapterUnavailable()
    reader.require_absent(".sf308-protected-active.json")
    reader.require_absent(".sf308-verifier-active.json")
    return lanes, selected


def admit_inventory_cohort(
    scope: InspectionSelection, reader: ApprovedReader,
    *, provenance: dict[str, object],
) -> tuple[dict[LaneKey, dict[str, object]], set[str]]:
    """Retain authenticated IS causal inputs only; caller must project and reconcile."""
    lanes, common = _admit_cohort(scope, reader, provenance=provenance,
                                  include_selected_economics=False)
    if scope.selected_decision_end not in common:
        raise AdapterUnavailable()
    cross_lane_decision_causes(lanes, common, is_start=IS_START, oos_start=IS_END)
    reader.require_absent(".sf308-protected-active.json")
    reader.require_absent(".sf308-verifier-active.json")
    return lanes, common
