"""T1 bounded synthetic-only, in-memory OHLC/OLHC lifecycle diagnostics.

No persistence, economics, chronology inference, historical method qualification,
or selection of a preferred path is permitted by this module.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, cast

from signalforge.research.scenario_execution import (
    ScenarioAssumptionSet,
    ScenarioMethodStatus,
    ScenarioResearchResult,
)

_POLICIES = {"BTC_OHLC_PATH_V1", "BTC_OLHC_PATH_V1"}
_STATES = ("CLOSED_STOP", "CLOSED_TARGET", "EXPIRED", "REJECTED", "OPEN", "ARMED")


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(f"T1 comparison WITHHELD: {message}")


def _identity(result: ScenarioResearchResult) -> dict[str, Any]:
    manifest = cast(dict[str, Any], result.manifest.mapping())
    assumptions = manifest["assumptions"]
    _require(isinstance(assumptions, dict), "assumption identity")
    _require(assumptions["scenario_id"] in _POLICIES, "registered policy")
    approved = (
        ScenarioAssumptionSet.btc_ohlc_path_v1()
        if assumptions["scenario_id"] == "BTC_OHLC_PATH_V1"
        else ScenarioAssumptionSet.btc_olhc_path_v1()
    )
    _require(
        assumptions == {**approved.mapping(), "semantic_hash": approved.semantic_hash},
        "unregistered or inconsistent five-rule policy",
    )
    _require(result.method_status is ScenarioMethodStatus.INCONCLUSIVE,
             "synthetic method state must remain inconclusive")
    _require(manifest["strategy"]["synthetic_fixture_identity"] is not None,
             "explicit fictional fixture identity")
    _require(
        manifest["source"]["source_diagnostic_id"].startswith("synthetic-"),
        "no protected source comparison",
    )
    _require(not result.execution_valid, "execution-valid result")
    _require(
        result.replay_verified and result.failure is None and result.unsupported == 0,
        "incomplete or failed replay",
    )
    _require(
        result.last_complete_bucket is None and result.failure_bucket is None
        and result.failure_opportunity_id is None,
        "partial failure details",
    )
    windows = manifest["session_and_window"]
    is_start = datetime.fromisoformat(windows["is_start"])
    oos_start = datetime.fromisoformat(windows["oos_start"])
    measured_end = datetime.fromisoformat(windows["measured_end"])
    _require(
        result.is_observed == int((oos_start - is_start) / timedelta(minutes=5))
        and result.oos_observed == int((measured_end - oos_start) / timedelta(minutes=5))
        and measured_end > oos_start > is_start,
        "incomplete declared five-minute decision grid",
    )
    resources = manifest["resource_policy"]
    _require(
        resources["max_states"] == 1
        and resources["max_bars"] >= int((measured_end - is_start) / timedelta(minutes=1))
        and result.event_count <= resources["max_events"]
        and len(result.outcomes) <= resources["max_outcomes"]
        and len(result.trace) + len(result.blocked_decisions)
            <= resources["max_trace_records"],
        "unbounded or exceeded evidence budget",
    )
    _require(
        result.blocked_actionable_count == len(result.blocked_decisions)
        and result.attempted_outcome_count == len(result.outcomes)
        and result.attempted_trace_count == len(result.trace),
        "unreconciled evidence counts",
    )
    return manifest


def _population(
    result: ScenarioResearchResult,
) -> tuple[dict[str, int], dict[tuple[str, str], str]]:
    counts = dict.fromkeys(_STATES, 0)
    signals: dict[tuple[str, str], str] = {}
    entered = 0
    for outcome in result.outcomes:
        if outcome.signal_interval_start is None or outcome.signal_interval_end is None:
            raise ValueError("T1 comparison WITHHELD: missing source signal interval")
        key = (outcome.signal_interval_start.isoformat(),
               outcome.signal_interval_end.isoformat())
        _require(key not in signals, "duplicate source signal interval")
        if outcome.state == "CLOSED":
            _require(outcome.reason in ("STOP", "TARGET"), "unknown close type")
            label = f"CLOSED_{outcome.reason}"
        else:
            _require(outcome.state in ("EXPIRED", "REJECTED", "OPEN", "ARMED"),
                     "unknown outcome")
            label = outcome.state
        counts[label] += 1
        if outcome.entry_price is not None:
            entered += 1
        signals[key] = f"CREATED_{label}"
    for blocked in result.blocked_decisions:
        key = (blocked.interval_start.isoformat(), blocked.interval_end.isoformat())
        _require(key not in signals, "blocked and created same source signal")
        signals[key] = "BLOCKED"
    created = len(result.outcomes)
    blocked_count = len(result.blocked_decisions)
    return {
        "source_actionable_signals": created + blocked_count,
        "created_opportunities": created,
        "blocked_actionable_signals": blocked_count,
        "modeled_entries": entered,
        **counts,
        "right_censored": counts["OPEN"] + counts["ARMED"],
        "opportunity_denominator": created,
        "signal_denominator": created + blocked_count,
    }, signals


def compare_synthetic_paths(
    ohlc: ScenarioResearchResult, olhc: ScenarioResearchResult,
) -> dict[str, object]:
    """Compare independently replay-verified, complete fictional paths; no R metrics.

    Raises before returning any population if any trust, coverage or custody
    assumption is inconsistent. This function does not persist its result.
    """
    a, b = _identity(ohlc), _identity(olhc)
    _require(
        a["assumptions"]["scenario_id"] == "BTC_OHLC_PATH_V1"
        and b["assumptions"]["scenario_id"] == "BTC_OLHC_PATH_V1",
        "expected explicitly ordered OHLC then OLHC policies",
    )
    _require(
        a["mode_and_schema"]["simulator"] == "btc-ohlc-path-scenario-v1"
        and a["implementation"]["scenario_calculation_version"] == "btc-ohlc-path-scenario-v1"
        and b["mode_and_schema"]["simulator"] == "btc-olhc-path-scenario-v1"
        and b["implementation"]["scenario_calculation_version"] == "btc-olhc-path-scenario-v1",
        "contradictory calculation identity",
    )
    for key in ("mode_and_schema", "source", "strategy", "fills",
                "session_and_window", "resource_policy", "resource_policy_semantic_hash",
                "implementation"):
        if key == "mode_and_schema":
            _require(
                {k: v for k, v in a[key].items() if k != "simulator"}
                == {k: v for k, v in b[key].items() if k != "simulator"},
                "different run/schema mode",
            )
        elif key == "implementation":
            _require(
                {k: v for k, v in a[key].items() if k != "scenario_calculation_version"}
                == {k: v for k, v in b[key].items() if k != "scenario_calculation_version"},
                "incompatible implementation inputs",
            )
        else:
            _require(a[key] == b[key], f"mismatched {key}")
    _require(
        a["assumptions"]["semantic_hash"] != b["assumptions"]["semantic_hash"]
        and ohlc.manifest.run_id != olhc.manifest.run_id
        and ohlc.result_id != olhc.result_id,
        "same assumption or result identity",
    )
    left, left_signals = _population(ohlc)
    right, right_signals = _population(olhc)
    _require(
        set(left_signals) == set(right_signals),
        "inconsistent source actionable signal intervals",
    )
    correspondence = [
        {
            "signal_interval_start": key[0],
            "signal_interval_end": key[1],
            "ohlc": left_signals[key],
            "olhc": right_signals[key],
        }
        for key in sorted(left_signals)
    ]
    # Explicit non-economic typed projection. No outcome prices/R, trace,
    # OOS market values, or raw source bytes enter this surface.
    return {
        "status": "SYNTHETIC_DIAGNOSTIC_COMPLETE",
        "historical_method_status": "SCENARIO_METHOD_INCONCLUSIVE",
        "execution_valid": False,
        "source_identity": a["source"]["dataset_id"],
        "ohlc": {"assumption": a["assumptions"], "counts": left},
        "olhc": {"assumption": b["assumptions"], "counts": right},
        "correspondence": correspondence,
    }
