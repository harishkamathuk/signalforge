"""Fictional integration: independent custody and complete IS cohort preparation.

No authentic entry point or accepted integrated scientific verdict exists here.
Temporary opaque all-window graphs are discarded before returning permitted IS
fields. Existing representative admission retains its original verifier.
"""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import localcontext
from typing import Any, Literal

from pydantic import model_validator

from signalforge.explorer import saved_evidence
from signalforge.explorer.artifact import ArtifactStore, digest, encoded, read_private
from signalforge.explorer.contracts import AdapterUnavailable, StrictModel
from signalforge.explorer.inspection_scope import ProjectionSelection
from signalforge.explorer.population_canonical import canonical_bytes
from signalforge.explorer.population_saved_prototype import _Scope, validate_shapes
from signalforge.explorer.private_io import ApprovedReader
from signalforge.explorer.scope import LANES, Hex64, LaneKey, utc
from signalforge.persistence.research_inventory import Projection, _digest, _validate
from signalforge.persistence.research_provenance import OriginalLane
from signalforge.research.historical_execution import HistoricalExecutionAssumptionProfile
from signalforge.research.prospective_saved_verifier import _verify_v2_structure
from signalforge.research.scenario_execution import ScenarioAssumptionSet
from signalforge.research.sf308_science_v2 import cross_lane_decision_causes


class _IntegratedScope(_Scope):
    def contained(self, row: dict[str, Any]) -> bool:
        # SF308's accepted population classification explicitly admits expiry
        # at the split after the final IS minute. No OOS candle/event is used.
        boundary_expiry = (
            self.start < utc(row["signal_interval_end"]) < self.split
            and row["state"] == "EXPIRED"
            and row["reason"] == "VALIDITY_WINDOW_END"
            and utc(row["terminal_event_bucket"]) == utc(row["valid_until_boundary"]) == self.split
            and row["entry_bucket"] is None
            and row["exit_bucket"] is None
        )
        candidate = super().contained(row) or boundary_expiry
        if not candidate:
            return False
        signal, valid, terminal = (
            utc(row[k])
            for k in (
                "signal_interval_end",
                "valid_until_boundary",
                "terminal_event_bucket",
            )
        )
        cutoff = utc(row["strategy_cutoff_boundary"]) if row["strategy_cutoff_boundary"] else None
        from datetime import timedelta

        if valid != signal + timedelta(minutes=5):
            return False
        if row["reason"] == "VALIDITY_WINDOW_END":
            return terminal == valid and (cutoff is None or cutoff >= valid)
        return True


class PopulationPins(StrictModel):
    """Independently retained fictional study/selection/run identities, never authority."""

    schema_id: Literal[
        "sf367-population-fictional-pins-v1", "sf367-population-authentic-pins-v1",
    ] = "sf367-population-fictional-pins-v1"
    classification: Literal["FICTIONAL", "AUTHENTIC"] = "FICTIONAL"
    study_id: Hex64
    qualification_id: Hex64
    authority_sha256: Hex64
    selection_sha256: Hex64
    inventory_sha256: Hex64
    parent_bindings_sha256: Hex64
    # Authentic population pins are tied to the accepted canonical store/case and
    # source key. A digest supplied by the caller is never itself authority.
    anchor_case: str | None = None
    source_key: Hex64 | None = None
    study_provenance_sha256: Hex64 | None = None
    manifest_sha256: Hex64 | None = None
    lanes: tuple[OriginalLane, ...]

    @model_validator(mode="after")
    def check_lanes(self) -> "PopulationPins":
        """Require all four independently pinned, distinct original runs."""
        keys = [(v.path, v.profile) for v in self.lanes]
        if keys != sorted(LANES) or len({v.run_id for v in self.lanes}) != 4:
            raise AdapterUnavailable()
        authentic = self.classification == "AUTHENTIC"
        if ((self.schema_id == "sf367-population-authentic-pins-v1") != authentic
                or (self.anchor_case is not None) != authentic
                or (self.source_key is not None) != authentic
                or (self.study_provenance_sha256 is not None) != authentic
                or (self.manifest_sha256 is not None) != authentic):
            raise AdapterUnavailable()
        if authentic:
            import re

            if re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", self.anchor_case or "") is None:
                raise AdapterUnavailable()
        return self


def population_pins_payload(pins: PopulationPins) -> dict[str, object]:
    """Preserve byte-for-byte fictional v1 pin identity across auth extension.

    The fictional v1 pins predate the authentic-only metadata fields. Including
    new null defaults would change old receipt digests, making immutable
    fictional registrations unreadable on upgrade.
    """
    if pins.classification == "FICTIONAL":
        return pins.model_dump(mode="json", exclude={
            "anchor_case", "source_key",
            "study_provenance_sha256", "manifest_sha256",
        })
    return pins.model_dump(mode="json")


def fictional_authority_identity(store: ArtifactStore, study_id: str, qualification_id: str) -> str:
    """Bind current fictional store control; this hash supplies no access permission."""
    marker = read_private(store.root / "store.json", 4096)
    return digest(
        encoded(
            {
                "domain": "sf367-fictional-population-control-v1",
                "study_id": study_id,
                "qualification_id": qualification_id,
                "store_sha256": digest(marker),
            }
        )
    )


@dataclass
class PreparedCohort:
    """Process-local permitted IS data only; clear on denial and after use."""

    pins: PopulationPins
    lanes: dict[LaneKey, dict[str, object]]
    causes: dict[str, dict[LaneKey, tuple[str, str | None]]]
    rows: Projection

    def clear(self) -> None:
        """Discard references; Python does not promise physical memory zeroization."""
        self.lanes.clear()
        self.causes.clear()
        self.rows = ()


def prepare_cohort(
    scope: ProjectionSelection,
    reader: ApprovedReader,
    pins: PopulationPins,
    rows: Projection,
    *,
    maximum_component_bytes: int,
    check: Callable[[], None],
    on_conversion: Callable[[], None] = lambda: None,
    resource_check: Callable[[], None] | None = None,
    progress: Callable[[str, int, int], None] = lambda stage, done, total: None,
) -> PreparedCohort:
    """Authenticate all four lanes and IS oracles before any economic conversion.

    The caller must check the existing DB and file qualification/authority at
    checkpoints. Hash equality is not a substitute for the pinned reader's full
    custody/ACK/consumption/attestation checks or independent frozen anchors.
    Fictional manifests require synthetic identity; authentic manifests must
    match the existing admitted original identity with a null fixture marker.
    This internal proof does not establish scientific adoption.
    """
    check()
    _validate(rows)
    if (
        digest(encoded(scope.model_dump(by_alias=True))) != pins.selection_sha256
        or _digest(rows) != pins.inventory_sha256
    ):
        raise AdapterUnavailable()
    saved_evidence.check_anchors(scope)
    historical_audit_sha256 = (
        scope.source_binding.independent_audit_sha256
        if pins.classification == "AUTHENTIC" else None
    )
    used: tuple[set[str], set[str], set[str]] = (set(), set(), set())
    blobs = {}
    scopes: dict[tuple[str, str], _IntegratedScope] = {}
    envelopes: dict[tuple[str, str], dict[str, Any]] = {}
    retained: dict[LaneKey, dict[str, object]] = {}
    try:
        # Custody for every lane finishes before parsing/economic checks on any.
        # Full authority/inventory guard runs at both lane entry and lane exit;
        # per-chunk checks inside reader enforce live authority and resources.
        progress("LANE_CUSTODY", 0, len(scope.sets))
        for index, lane in enumerate(scope.sets, 1):
            check()
            blobs[lane.name] = saved_evidence.authenticate_lane(scope, lane, reader, used)
            check()
            progress("LANE_CUSTODY", index, len(scope.sets))
        if len(blobs) != 4 or any(len(v) != 8 for v in used):
            raise AdapterUnavailable()
        common = None
        invariant = None
        expected = {(v.path, v.profile): v for v in pins.lanes}
        progress("STRUCTURAL_VALIDATION", 0, len(scope.sets))
        for index, lane in enumerate(scope.sets, 1):
            check()
            key = (lane.policy, lane.profile)
            proof = expected[key]
            if (
                proof.result_sha256 != lane.components.scenario_result.sha256
                or proof.oracle_sha256 != lane.components.actionable_decisions.sha256
                or proof.custody_sha256 != digest(encoded(lane.records.model_dump()))
            ):
                raise AdapterUnavailable()
            validator = _IntegratedScope(
                maximum_component_bytes, resource_check or check, on_conversion
            )
            raw = blobs[lane.name]
            envelope = validator.decode(raw["scenario-result.json"])
            manifest, result = envelope["manifest"], envelope["result"]
            fixture = manifest["strategy"]["synthetic_fixture_identity"]
            if pins.classification == "AUTHENTIC":
                # The original producer must have had no synthetic fixture id.
                # The independently bound study provenance is checked by the
                # caller before any candidate bytes are admitted.
                if fixture is not None:
                    raise AdapterUnavailable()
            elif not isinstance(fixture, str) or not fixture.startswith("synthetic-"):
                raise AdapterUnavailable()
            if result["scenario_run_id"] != proof.run_id:
                raise AdapterUnavailable()
            window = manifest["session_and_window"]
            validator.start, validator.split, validator.finish = (
                utc(window[k]) for k in ("is_start", "oos_start", "measured_end")
            )
            if (window["is_start"], window["oos_start"], window["measured_end"]) != (
                scope.is_start,
                scope.is_end,
                saved_evidence.OOS_END.isoformat(),
            ):
                raise AdapterUnavailable()
            validate_shapes(envelope)
            _structural(raw, validator, historical_audit_sha256=historical_audit_sha256)
            # Compare opaque configuration tokens to the existing policy constants;
            # do not decode any outcome to establish profile or strategy identity.
            assumptions = (
                ScenarioAssumptionSet.btc_ohlc_path_v1()
                if lane.policy == "BTC_OHLC_PATH_V1"
                else ScenarioAssumptionSet.btc_olhc_path_v1()
            )
            fills = (
                HistoricalExecutionAssumptionProfile.reference_raw()
                if lane.profile == "REFERENCE_RAW"
                else HistoricalExecutionAssumptionProfile.adverse_raw()
            )
            from signalforge.config.identity import canonical_config_json

            known = {
                "assumptions": {
                    **assumptions.mapping(),
                    "semantic_hash": assumptions.semantic_hash,
                },
                "fills": fills.semantic_mapping(),
            }
            for field, value in known.items():
                with localcontext() as decimal_context:
                    decimal_context.prec = 28
                    expected_configuration = canonical_config_json({field: value}).encode()
                if canonical_bytes({field: manifest[field]}) != expected_configuration:
                    raise AdapterUnavailable()
            identity_manifest = {**manifest, **known}
            oracle = validator.decode(raw["actionable-decisions.json"])
            count = oracle["expected_5m_decisions"]
            from signalforge.explorer.population_canonical import OpaqueNumber

            if not isinstance(count, OpaqueNumber) or count.kind != "int":
                raise AdapterUnavailable()
            oracle["expected_5m_decisions"] = int(count.token[1:-1])
            lane_invariant, actions = saved_evidence._common_identity(
                scope,
                lane,
                identity_manifest,
                oracle,
            )
            if (
                common is not None
                and common != actions
                or invariant is not None
                and invariant != lane_invariant
            ):
                raise AdapterUnavailable()
            common, invariant = actions, lane_invariant
            # The existing causal checker needs metadata from earlier IS blockers,
            # including terminal times beyond the split, never their economics.
            retained[key] = saved_evidence._retain_is(result, None)
            envelopes[key], scopes[key] = envelope, validator
            progress("STRUCTURAL_VALIDATION", index, len(scope.sets))
        if common is None or common != {r[0] for r in rows}:
            raise AdapterUnavailable()
        ledger = cross_lane_decision_causes(
            retained,
            common,
            is_start=utc(scope.is_start),
            oos_start=utc(scope.is_end),
        )
        # Index outcomes by opportunity_id per lane, failing closed on duplicates.
        outcomes_by_id: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
        for lane_key, envelope in envelopes.items():
            lane_index: dict[str, dict[str, Any]] = {}
            for row in envelope["result"]["outcomes"]:
                oid_key = row["opportunity_id"]
                if oid_key in lane_index:
                    raise AdapterUnavailable()
                lane_index[oid_key] = row
            outcomes_by_id[lane_key] = lane_index
        # Reconcile the immutable admitted categorical inventory without prices/R.
        progress("INVENTORY_RECONCILIATION", 0, len(rows))
        for index, (stamp, path, profile, category) in enumerate(rows, 1):
            membership, oid = ledger[stamp][path, profile]
            outcome = outcomes_by_id[path, profile].get(oid) if oid is not None else None
            actual = (
                "BLOCKED" if membership == "BLOCKED" else _category(outcome, scopes[path, profile])
            )
            if actual != category:
                raise AdapterUnavailable()
            if index % 100 == 0 or index == len(rows):
                progress("INVENTORY_RECONCILIATION", index, len(rows))
        check()
        # Only now can all-window-authenticated, independently classified IS
        # outcomes undergo numerical checks. The proposed scientific verdict is
        # never emitted, even on success; adoption still requires 04.66 and 00.
        permitted = {(p.policy, p.profile): set(p.fields) for p in scope.disclosure.lanes}
        progress("IS_NUMERICAL_VALIDATION", 0, len(scope.sets))
        for index, lane in enumerate(scope.sets, 1):
            key = (lane.policy, lane.profile)
            validator = scopes[key]
            validator.economic_phase = True
            _structural(
                blobs[lane.name], validator,
                historical_audit_sha256=historical_audit_sha256,
            )
            by_id = outcomes_by_id[key]
            outcomes = retained[key]["outcomes"]
            if not isinstance(outcomes, list):
                raise AdapterUnavailable()
            for row in outcomes:
                original = by_id[row["opportunity_id"]]
                if validator.contained(original):
                    for field in (
                        "entry_price",
                        "exit_price",
                        "modeled_stop_price",
                        "modeled_target_price",
                    ):
                        token = original[field]
                        row[field] = (
                            None
                            if token is None or field not in permitted[key]
                            else validator.number(token)
                        )
                    row["r"] = None  # Numeric R is checked transiently, never retained.
            progress("IS_NUMERICAL_VALIDATION", index, len(scope.sets))
        check()
        return PreparedCohort(pins, retained, ledger, rows)
    except BaseException:
        retained.clear()
        raise
    finally:
        blobs.clear()
        envelopes.clear()
        scopes.clear()


def _structural(
    raw: dict[str, bytes], validator: _Scope, *,
    historical_audit_sha256: str | None = None,
) -> None:
    result = _verify_v2_structure(
        raw["scenario-result.json"],
        raw["source-quality.json"],
        raw["strict-reference.json"],
        science_scope="SCENARIO_V2_IS",
        historical_audit_sha256=historical_audit_sha256,
        _population=validator,
    )
    if result != "FICTIONAL_POPULATION_T1_INTERNAL_V1":
        raise AdapterUnavailable()


def _category(row: dict[str, Any] | None, validator: _Scope) -> str:
    if row is None:
        raise AdapterUnavailable()
    terminal = utc(row["terminal_event_bucket"])
    if terminal > validator.split or (
        terminal == validator.split
        and not (row["state"] == "EXPIRED" and row["reason"] == "VALIDITY_WINDOW_END")
    ):
        return "CENSORED"
    if row["state"] == "CLOSED":
        return str(row["reason"])
    return "EXPIRED" if row["state"] == "EXPIRED" else "UNSUPPORTED"
