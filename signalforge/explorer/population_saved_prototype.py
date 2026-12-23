"""Fictional-only SF367 review harness; not an operative admission path.

Reuse the existing structural/causal verifier with explicit opaque identity and
economic-scope hooks. Legacy callers never install these hooks. This proof does
not authenticate custody, admit a study, confer qualification or publish data.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from typing import Any, Literal

from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.population_canonical import OpaqueNumber, OpaqueText, decode, identity
from signalforge.research.prospective_saved_verifier import EvidenceBlocked, _verify_v2_structure
from signalforge.research.scenario_reportability import (
    _reconcile_saved_actions,
    _require,
    _utc,
)


@dataclass(frozen=True)
class PrototypeVerdict:
    """Limited T1 fictional proof; never equivalent to legacy COMPLETE."""

    disposition: Literal["FICTIONAL_POPULATION_T1_PROTOTYPE_V1"] = (
        "FICTIONAL_POPULATION_T1_PROTOTYPE_V1"
    )
    custody: Literal["NOT_VERIFIED"] = "NOT_VERIFIED"
    oos_economics: Literal["NOT_VERIFIED"] = "NOT_VERIFIED"
    full_window_r: Literal["NOT_VERIFIED"] = "NOT_VERIFIED"
    execution_valid: Literal[False] = False
    lifecycle_dispositions: tuple[str, ...] = ()


class _Scope:
    identity = staticmethod(identity)

    def __init__(self, maximum_bytes: int, check: Callable[[], None],
                 on_conversion: Callable[[], None]) -> None:
        self.maximum_bytes = maximum_bytes
        self.check = check
        self.on_conversion = on_conversion
        self.economic_phase = False
        self.start: datetime
        self.split: datetime
        self.finish: datetime

    def decode(self, raw: bytes) -> dict[str, Any]:
        tree = decode(raw, maximum_bytes=self.maximum_bytes, check=self.check)
        counts = {
            "is_observed", "oos_observed", "unsupported", "attempted_outcome_count",
            "attempted_trace_count", "event_count", "blocked_actionable_count",
            "holding_span_1m_buckets", "expected_intervals", "eligible_intervals",
            "VALID", "MISSING", "CORRUPT", "REPAIRED", "SUBSTITUTED",
            "window_1m_expected", "known_eligible", "known_ineligible", "expected_eligible",
            "eligibility_indeterminate", "assessed", "unassessed", "ambiguous",
        }

        def metadata(value: Any, path: tuple[str, ...]) -> Any:
            if isinstance(value, OpaqueNumber) and value.kind == "int":
                # Numeric metadata is interpreted only at contract-owned paths.
                allowed = (
                    len(path) == 2 and path[0] == "result" and path[1] in counts
                    or path == ("result", "outcomes", "holding_span_1m_buckets")
                    or len(path) == 3 and path[0] == "windows" and path[1] in ("IS", "OOS")
                    and path[2] in ("expected_intervals", "eligible_intervals")
                    or len(path) == 4 and path[0] == "windows" and path[1] in ("IS", "OOS")
                    and path[2] == "primary_disposition_counts"
                    and path[3] in ("VALID", "MISSING", "CORRUPT", "REPAIRED", "SUBSTITUTED")
                    or len(path) == 4 and path[:2] == ("strict_coverage_proof", "windows")
                    and path[2] in ("IS", "OOS") and path[3] in counts
                )
                return int(value.token[1:-1]) if allowed else value
            if isinstance(value, dict):
                return {k: metadata(v, (*path, k)) for k, v in value.items()}
            if isinstance(value, list):
                return [metadata(v, path) for v in value]
            return value
        result: dict[str, Any] = metadata(tree, ())
        return result

    def companion(self, raw: bytes, pin: object, kind: str, run: str,
                  legacy: str) -> dict[str, Any]:
        _require(sha256(raw).hexdigest() == pin, "COMPANION_HASH_MISMATCH")
        value = self.decode(raw)
        common = {"schema_version", "scenario_run_id", "scenario_result_v1_id",
                  "producer_id", "unit", "assessment", "windows"}
        _require(set(value) == common | ({"strict_coverage_proof"}
                                         if kind == "strict-reference" else set()),
                 "UNKNOWN_COMPANION_FIELDS")
        _require(set(value["windows"]) == {"IS", "OOS"}, "UNKNOWN_COMPANION_WINDOWS")
        for window in value["windows"].values():
            _require(set(window) == (
                {"expected_intervals", "primary_disposition_counts", "primary_dispositions_1m"}
                if kind == "source-quality" else
                {"eligible_intervals", "assessed_1m_mask", "ambiguous_interval_starts"}
            ), "UNKNOWN_COMPANION_WINDOW_FIELDS")
        if kind == "strict-reference":
            proof = value["strict_coverage_proof"]
            _require(set(proof) == {
                "version", "producer_id", "continuation_policy", "strict_result_id",
                "strict_calculation_version", "strict_terminated_early", "stop",
                "end_terminal_uncertainty", "binding", "windows",
            } and set(proof["windows"]) == {"IS", "OOS"}, "UNKNOWN_STRICT_PROOF_FIELDS")
            for window in proof["windows"].values():
                _require(set(window) == {
                    "window_1m_expected", "eligibility_1m_mask", "assessed_1m_mask",
                    "known_eligible", "known_ineligible", "eligibility_indeterminate",
                    "expected_eligible", "assessed", "ambiguous", "unassessed", "status",
                    "incomplete_reasons",
                }, "UNKNOWN_STRICT_PROOF_WINDOW_FIELDS")
        _require(value.get("schema_version") == "scenario-" + kind + "-v1"
                 and value.get("scenario_run_id") == run
                 and value.get("scenario_result_v1_id") == legacy,
                 "COMPANION_IDENTITY_MISMATCH")
        return value

    def eligible(self, row: dict[str, Any]) -> bool:
        return self.economic_phase and self.contained(row)

    def contained(self, row: dict[str, Any]) -> bool:
        # Eligibility uses only independently checked temporal/state metadata.
        # A split-crossing outcome cannot be promoted by plausible prices/R.
        return (self.start < _utc(row["signal_interval_end"]) < self.split
                and _utc(row["terminal_event_bucket"]) < self.split
                and ((row["state"] == "CLOSED" and row["reason"] in ("STOP", "TARGET"))
                     or (row["state"] == "EXPIRED" and row["reason"] in (
                         "PRE_ENTRY_INVALIDATION", "VALIDITY_WINDOW_END")))
                and all(t is None or self.start <= _utc(t) < self.split
                        for t in (row["entry_bucket"], row["exit_bucket"])))

    def number(self, value: object) -> Decimal:
        self.check()
        self.on_conversion()
        if isinstance(value, (OpaqueNumber, OpaqueText)):
            value = value.token[1:-1].decode("ascii")
        if type(value) not in (str, int):
            raise AdapterUnavailable()
        assert isinstance(value, (str, int))
        result = Decimal(value)
        if not result.is_finite():
            raise AdapterUnavailable()
        return result

    def materialize(self, value: Any) -> Any:
        if isinstance(value, (OpaqueNumber, OpaqueText)):
            return self.number(value)
        if isinstance(value, dict):
            return {k: self.materialize(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.materialize(v) for v in value]
        return value

    def reconcile(self, result: dict[str, Any], outcomes: list[dict[str, Any]],
                  start: datetime, finish: datetime, fills: dict[str, Any]) -> None:
        rows = result["trace"]
        _require(isinstance(rows, list), "INVALID_TRACE")
        actions = []
        row_buckets: list[datetime] = []
        previous = None
        for row in rows:
            self.check()
            at = _utc(row["bucket_start"])
            _require(start <= at < finish and (previous is None or previous <= at),
                     "INVALID_TRACE_BUCKET_ORDER")
            previous = at
            row_buckets.append(at)
            kind = row["action"]
            _require(set(row) == {"bucket_start", "action", "ordering", "from_level",
                                  "to_level", "modeled_base"}, "UNKNOWN_TRACE_FIELDS")
            _require(all(isinstance(row[k], (OpaqueNumber, OpaqueText, str, int))
                         and not isinstance(row[k], bool) for k in ("from_level", "to_level")),
                     "INVALID_TRACE_VALUE_SHAPE")
            if kind == "ASSUMED_SEGMENT":
                _require(row["ordering"] == "ASSUMED" and row["modeled_base"] is None,
                         "INVALID_ASSUMED_SEGMENT")
            else:
                _require(kind in ("ENTRY", "STOP", "TARGET", "INVALIDATION")
                         and row["ordering"] in ("ASSUMED", "OBSERVED_OPEN")
                         and isinstance(row["modeled_base"], (OpaqueNumber, OpaqueText, str, int)),
                         "INVALID_TRACE_ACTION")
                actions.append((at, kind))
        expected = []
        owners = []
        for outcome in outcomes:
            events = []
            if outcome["entry_bucket"] is not None:
                events.append((outcome["entry_bucket"], "ENTRY"))
            elif outcome["state"] == "REJECTED":
                events.append((outcome["attempted_entry_bucket"], "ENTRY"))
            if outcome["state"] == "CLOSED":
                events.append((outcome["exit_bucket"], outcome["reason"]))
            elif outcome["reason"] == "PRE_ENTRY_INVALIDATION":
                events.append((outcome["terminal_event_bucket"], "INVALIDATION"))
            for stamp, kind in events:
                expected.append((_utc(stamp), kind))
                owners.append(outcome)
        _require(actions == expected and result["event_count"] == len(actions)
                 and result["attempted_trace_count"] == len(rows), "TRACE_ACTION_MISMATCH")
        selected = [row for row in outcomes if self.contained(row)]
        selected_actions = iter(owners)
        # Pre-parse outcome ownership intervals once and sort by start when not
        # already ordered, so the active-set sweep over monotonically ordered
        # row_buckets is exact (including overlap/AMBIGUOUS_TRACE_OWNER checks).
        intervals = [
            (
                _utc(o["signal_interval_end"]),
                _utc(o["terminal_event_bucket"]) + (
                    timedelta(0) if o["reason"] == "VALIDITY_WINDOW_END"
                    else timedelta(minutes=1)
                ),
                o,
            )
            for o in outcomes
        ]
        if any(intervals[i][0] > intervals[i + 1][0] for i in range(len(intervals) - 1)):
            intervals.sort(key=lambda item: item[0])
        interval_index = 0
        active_owners: list[tuple[datetime, datetime, dict[str, Any]]] = []
        selected_trace = []
        for row, at in zip(rows, row_buckets, strict=True):
            if row["action"] == "ASSUMED_SEGMENT":
                # Unowned segments are not economic evidence for an eligible
                # lifecycle. All segments still undergo metadata checks above.
                while interval_index < len(intervals) and intervals[interval_index][0] <= at:
                    active_owners.append(intervals[interval_index])
                    interval_index += 1
                active_owners = [item for item in active_owners if item[1] > at]
                _require(len(active_owners) <= 1, "AMBIGUOUS_TRACE_OWNER")
                include = bool(active_owners and self.contained(active_owners[0][2]))
            else:
                include = self.contained(next(selected_actions))
            if include and self.economic_phase:
                selected_trace.append(self.materialize(row))
        subset = {"trace": selected_trace, "attempted_trace_count": len(selected_trace),
                  "event_count": sum(r["action"] != "ASSUMED_SEGMENT" for r in selected_trace)}
        if selected and self.economic_phase:
            _reconcile_saved_actions(subset, self.materialize(selected), start, self.split,
                                     self.materialize(fills))


def verify_fictional_saved_bytes(
    result: bytes, source: bytes, strict: bytes, *,
    expected_sha256: tuple[str, str, str], maximum_component_bytes: int,
    check: Callable[[], None], on_conversion: Callable[[], None],
) -> PrototypeVerdict:
    """Prove T1 grammar, identity, causal checks and contained economics on fixtures.

    This API intentionally refuses authentic manifests. Expected hashes prove
    equality to caller-supplied pins, not independent custody or qualification.
    No production entry point calls it; scientific adoption remains on HOLD.
    """
    try:
        check()
        if (type(maximum_component_bytes) is not int
                or any(type(v) is not bytes or not 0 < len(v) <= maximum_component_bytes
                       for v in (result, source, strict))):
            raise AdapterUnavailable()
        if tuple(sha256(v).hexdigest() for v in (result, source, strict)) != expected_sha256:
            raise AdapterUnavailable()
        scope = _Scope(maximum_component_bytes, check, on_conversion)
        envelope = scope.decode(result)
        manifest = envelope["manifest"]
        fixture = manifest["strategy"]["synthetic_fixture_identity"]
        if not isinstance(fixture, str) or not fixture.startswith("synthetic-"):
            raise AdapterUnavailable()
        window = manifest["session_and_window"]
        scope.start, scope.split, scope.finish = (
            _utc(window[k]) for k in ("is_start", "oos_start", "measured_end")
        )
        validate_shapes(envelope)
        # Finish the entire structural/causal pass before any economic check.
        # Reuse immutable bytes in a second pass; no original inputs are reopened.
        for economic_phase in (False, True):
            scope.economic_phase = economic_phase
            verdict = _verify_v2_structure(result, source, strict,
                                           science_scope="SCENARIO_V2_IS", _population=scope)
            if verdict != "FICTIONAL_POPULATION_T1_INTERNAL_V1":
                raise AdapterUnavailable()
        check()
        dispositions = tuple(
            "CONTAINED_IS_CANDIDATE" if scope.eligible(row) else
            "OUTSIDE_IS" if _utc(row["signal_interval_end"]) >= scope.split else
            "BOUNDARY_CENSORED" if _utc(row["terminal_event_bucket"]) >= scope.split else
            "UNSUPPORTED" for row in envelope["result"]["outcomes"]
        )
        return PrototypeVerdict(lifecycle_dispositions=dispositions)
    except (EvidenceBlocked, ValueError, TypeError, KeyError, AttributeError,
            ArithmeticError, RecursionError, MemoryError):
        raise AdapterUnavailable() from None


def validate_shapes(envelope: dict[str, Any]) -> None:
    """Validate closed outcome shapes without evaluating any economic token."""
    outcomes = envelope["result"]["outcomes"]
    _require(set(envelope["result"]) == {
        "mode", "schema_version", "scenario_run_id", "execution_valid", "certainty",
        "replay_verified", "is_observed", "oos_observed", "unsupported", "failure",
        "failure_bucket", "event_count", "terminal_active_state", "attempted_outcome_count",
        "attempted_trace_count", "blocked_actionable_count", "failure_opportunity_id",
        "failure_signal_interval_start", "last_complete_bucket", "method_status", "outcomes",
        "trace", "blocked_decisions", "report_contract", "companion_sha256",
    }, "UNKNOWN_RESULT_FIELDS")
    for blocked in envelope["result"]["blocked_decisions"]:
        _require(set(blocked) == {"interval_start", "interval_end",
                                 "blocking_opportunity_id", "blocking_state"},
                 "UNKNOWN_BLOCKED_FIELDS")
    outcome_fields = {
        "opportunity_id", "certainty", "state", "reason", "entry_bucket", "exit_bucket",
        "entry_price", "exit_price", "r", "holding_span_1m_buckets",
        "signal_interval_start", "signal_interval_end", "valid_until_boundary",
        "strategy_cutoff_boundary", "terminal_event_bucket", "attempted_entry_bucket",
        "modeled_stop_price", "modeled_target_price",
    }
    for row in outcomes:
        _require(set(row) == outcome_fields, "UNKNOWN_OUTCOME_FIELDS")
        if row["state"] == "CLOSED":
            _require(all(isinstance(row[k], (OpaqueNumber, OpaqueText)) for k in (
                "entry_price", "exit_price", "r", "modeled_stop_price",
                "modeled_target_price")), "INVALID_CLOSED_ECONOMIC_SHAPE")
        if row["state"] == "EXPIRED":
            _require(all(row[k] is None for k in (
                "entry_price", "exit_price", "r", "modeled_target_price")),
                "NONFILL_ECONOMIC_SHAPE")
