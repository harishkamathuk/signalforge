"""SF-308 four-set, IS-only modeled gross-R from detached, T2-attested saved bytes.

Private full-file structural admission precedes the projection. No bars, strategy
runner, funding/fee assumptions, OOS economic metrics or private trade export.
Economic release is a separate owner gate; this module is calculation-only.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from signalforge.research.scenario_reportability import (
    _decode_canonical,
    _economics,
    _items,
    _map,
    _number,
    _source_quality,
    _strict_reference,
    _utc,
)
from signalforge.research.sf308_historical_identity import POLICIES, PROFILES
from signalforge.research.sf308_is_comparison import (
    SavedSet,
    _checked_set,
    compare_saved_is_only,
)

MIN_Q = 100
MATERIAL_R = Decimal("0.10")
CONTRACT = "sf308-four-set-is-gross-r-v1"


def _is_pair(manifest: dict[str, Any], result: dict[str, Any],
             population: dict[str, int]) -> dict[str, object]:
    windows = _map(manifest["session_and_window"], "window")
    begin = _utc(windows["is_start"])
    split = _utc(windows["oos_start"])
    expected = int((split - begin).total_seconds() // 300)
    observed = result["is_observed"]
    if type(observed) is not int or observed != expected:
        raise ValueError("INVALID_IS_GRID")
    contained: list[dict[str, Any]] = []
    classification = {
        "CLOSED": 0, "EXPIRED": 0, "REJECTED": 0,
        "OPEN": 0, "ARMED": 0,
    }
    for row in _items(result["outcomes"], "outcomes"):
        signaled = _utc(row["signal_interval_end"])
        if not begin < signaled <= split:
            continue
        terminal = _utc(row["terminal_event_bucket"])
        entry = row["entry_bucket"]
        exit_bucket = row["exit_bucket"]
        entered = entry is not None and _utc(entry) < split
        if terminal >= split and not (
            terminal == split and row["state"] == "EXPIRED"
            and row["reason"] == "VALIDITY_WINDOW_END"
        ):
            classification["OPEN" if entered else "ARMED"] += 1
            continue
        state = row["state"]
        if state not in ("CLOSED", "EXPIRED", "REJECTED"):
            raise ValueError("INVALID_CUTOFF_LIFECYCLE")
        classification[state] += 1
        if state == "CLOSED":
            if (
                not entered or exit_bucket is None
                or _utc(exit_bucket) >= split
                or _utc(entry) >= split
            ):
                raise ValueError("CROSS_WINDOW_CLOSED")
            contained.append(row)
    a = population["created_opportunities"]
    b = population["blocked_actionable_signals"]
    q = len(contained)
    if a != sum(classification.values()) or q != classification["CLOSED"] or q > a:
        raise ValueError("UNRECONCILED_COHORT")
    gross = _economics(contained, expected, observed)
    duration_values = gross["holding_span_1m_buckets_sorted"]
    if not isinstance(duration_values, list) or not all(
        type(value) is int and value > 0 for value in duration_values
    ):
        raise ValueError("INVALID_HOLDING_DISTRIBUTION")
    durations: list[int] = duration_values
    duration = {
        "status": "UNDEFINED", "reason": "NO_CLOSED_TRADES",
    } if not durations else {
        "status": "DEFINED",
        "minimum_1m_buckets": durations[0],
        "maximum_1m_buckets": durations[-1],
        "average_1m_buckets": str(
            Decimal(sum(durations)) / Decimal(len(durations))
        ),
    }
    exclusion = None if a == 0 else Decimal(a - q) / Decimal(a)
    fraction = {
        "status": "UNDEFINED", "reason": "NO_CREATED_OPPORTUNITIES",
    } if exclusion is None else {
        "status": "DEFINED", "value": str(exclusion),
    }
    # OOS source/strict masks and model outcomes never reach the release dict.
    return {
        "certainty": "SCENARIO_CONDITIONED",
        "created_opportunities_a": a,
        "blocked_actionable_signals_b": b,
        "total_actionable_a_plus_b": a + b,
        "qualified_is_contained_closed_q": q,
        "excluded_or_censored_x": a - q,
        "exclusion_fraction": fraction,
        "cutoff_lifecycle": {
            "CLOSED": q, "EXPIRED": classification["EXPIRED"],
            "REJECTED": classification["REJECTED"],
            "right_censored_open": classification["OPEN"],
            "right_censored_armed": classification["ARMED"],
        },
        "expected_5m_decisions": expected,
        "observed_5m_decisions": observed,
        "total_gross_modeled_r": gross["sum_gross_r"],
        "average_r_expectancy": gross["average_r_expectancy"],
        "win_rate": gross["win_rate"],
        "profit_factor_r": gross["profit_factor_r"],
        "maximum_cumulative_r_drawdown": gross["maximum_cumulative_r_drawdown"],
        "frequency_per_1000_expected_5m_decisions": (
            gross["frequency_per_1000_expected_5m_decisions"]
        ),
        "holding_duration_1m_buckets": duration,
        "modeled_exit_reason_counts": gross["exit_reason_counts"],
    }


def classify_four(pairs: dict[tuple[str, str], dict[str, object]]) -> str:
    """Owner-approved precedence after independent integrity/science admission."""
    if set(pairs) != {(p, f) for p in POLICIES for f in PROFILES}:
        raise ValueError("INCOMPLETE_FOUR_SET")
    gross_totals: list[tuple[Decimal, int]] = []
    for key in ((p, f) for p in POLICIES for f in PROFILES):
        row = pairs[key]
        a, q = row["created_opportunities_a"], row["qualified_is_contained_closed_q"]
        if type(a) is not int or type(q) is not int or a < 0 or q < 0 or q > a:
            raise ValueError("INVALID_COHORT")
        fraction = _map(row["exclusion_fraction"], "exclusion")
        avg = _map(row["average_r_expectancy"], "average")
        if a == 0 or q < MIN_Q or fraction.get("status") != "DEFINED":
            return "INCONCLUSIVE"
        # Compare exact integer exclusions: never use a rounded X/A display.
        if 4 * (a - q) > a:
            return "INCONCLUSIVE"
        if avg.get("status") != "DEFINED":
            return "INCONCLUSIVE"
        # Compare total R against Q×materiality, not potentially rounded mean.
        gross_totals.append((_number(row["total_gross_modeled_r"]), q))
    if all(total >= MATERIAL_R * q for total, q in gross_totals):
        return "POSITIVE"
    if all(total <= -MATERIAL_R * q for total, q in gross_totals):
        return "NEGATIVE"
    return "INCONCLUSIVE"


def _expectancy_difference(
    left: dict[str, object], right: dict[str, object],
) -> dict[str, object]:
    a = _map(left["average_r_expectancy"], "left_mean")
    b = _map(right["average_r_expectancy"], "right_mean")
    if a.get("status") != "DEFINED" or b.get("status") != "DEFINED":
        return {"status": "UNDEFINED", "reason": "CONSTITUENT_UNDEFINED"}
    return {
        "status": "DEFINED",
        "value": str(_number(a["value"]) - _number(b["value"])),
    }


def reconstruct_four_is_saved(
    sets: dict[tuple[str, str], SavedSet], *, revision: str,
    synthetic_test_only: bool = False,
) -> dict[str, object]:
    """Compute only IS gross aggregates after exact four-set T2/IS verification.

    Does NOT grant reporting or protected access. Caller must separately prove
    an authenticated study-specific release before emitting this result.
    """
    compare_saved_is_only(sets, revision=revision, synthetic_test_only=synthetic_test_only)
    pairs: dict[tuple[str, str], dict[str, object]] = {}
    for policy in POLICIES:
        for profile in PROFILES:
            evidence = sets[(policy, profile)]
            manifest, population, _signals = _checked_set(
                (policy, profile), evidence, revision,
                synthetic_test_only=synthetic_test_only,
            )
            saved = _decode_canonical(evidence.result)
            result = _map(saved["result"], "result")
            row = _is_pair(manifest, result, population)
            windows = _map(manifest["session_and_window"], "windows")
            begin, split, finish = (
                _utc(windows[key])
                for key in ("is_start", "oos_start", "measured_end")
            )
            bounds = {"IS": (begin, split), "OOS": (split, finish)}
            only_is = frozenset({"IS"})
            row["is_source_quality"] = _source_quality(
                _decode_canonical(evidence.source), bounds,
                qualified_windows=only_is,
            )["IS"]
            row["is_independent_strict"] = _strict_reference(
                _decode_canonical(evidence.strict), bounds, manifest,
                qualified_windows=only_is,
            )["IS"]
            pairs[(policy, profile)] = row

    outcome = classify_four(pairs)
    return {
        "contract": CONTRACT,
        "status": "SYNTHETIC_TEST_ONLY" if synthetic_test_only
            else "UNRELEASED_PROTECTED_RESEARCH",
        "classification": outcome,
        "window": "IS",
        "oos": "SEALED",
        "certainty": "SCENARIO_CONDITIONED",
        "execution_valid": False,
        "economic_basis": "GROSS_MODELED_R_NOT_NET_PROFITABILITY",
        "four_combinations": {
            profile: {policy: pairs[(policy, profile)] for policy in POLICIES}
            for profile in PROFILES
        },
        "assumption_sensitivity": {
            "basis": "INDEPENDENT_NON_POOLED_RESULTS",
            "path_ohlc_minus_olhc_by_profile": {
                profile: _expectancy_difference(
                    pairs[(POLICIES[0], profile)], pairs[(POLICIES[1], profile)],
                )
                for profile in PROFILES
            },
            "raw_reference_minus_adverse_by_path": {
                policy: _expectancy_difference(
                    pairs[(policy, PROFILES[0])], pairs[(policy, PROFILES[1])],
                )
                for policy in POLICIES
            },
        },
    }
