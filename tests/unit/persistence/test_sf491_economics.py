"""Unit tests for SF-491 V3 IS economics validation and fail-closed invariants."""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any

import pytest

from signalforge.explorer.scope import LANES
from signalforge.persistence.research_economics import (
    ABSENT_FROM_V3_MARKER,
    ABSENT_V3_FIELDS,
    V3_REPORT_SCHEMA,
    parse_v3_economics_bundle,
)
from signalforge.research.sf308_historical_identity import POLICIES, PROFILES
from signalforge.research.sf308_is_economic_report import (
    _expectancy_difference,
    _is_pair,
    classify_four,
)


def make_fictional_v3_report(
    study_id: str = "fictional-sf491-study",
    *,
    classification: str = "INCONCLUSIVE",
) -> dict[str, Any]:
    """Build a producer-faithful fictional sf308-private-owner-is-gross-r-v3 report."""
    lanes: dict[str, Any] = {}
    for idx, (policy, profile) in enumerate(sorted(LANES)):
        lane_key = f"science-{policy.lower()}-{profile.lower()}"
        lanes[lane_key] = {
            "policy": policy,
            "profile": profile,
            "actionable_d": 120,
            "created_a": 100,
            "blocked_b": 20,
            "qualified_is_closed_q": 95,
            "excluded_unresolved_x": 5,
            "coverage_q_over_a": {
                "status": "DEFINED",
                "numerator": 95,
                "denominator": 100,
                "value": "0.95",
                "reason": None,
            },
            "gross_modeled_r_total": f"{12 + idx}.50",
            "gross_modeled_r_mean_per_q": {
                "status": "DEFINED",
                "value": f"0.13{idx}",
            },
            "win_rate": {
                "status": "DEFINED",
                "value": "0.5263",
            },
            "profit_factor_r": {
                "status": "DEFINED",
                "value": "1.3125",
            },
            "frequency_per_1000_expected_5m_decisions": {
                "status": "DEFINED",
                "value": "1.714",
                "unit": "CLOSED_CONTAINED_PER_1000_EXPECTED_5M_DECISIONS",
            },
            "holding_duration_1m_buckets": {
                "status": "DEFINED",
                "minimum_1m_buckets": 5,
                "maximum_1m_buckets": 180,
                "average_1m_buckets": "42.5",
            },
            "cutoff_lifecycle": {
                "CLOSED": 95,
                "EXPIRED": 3,
                "REJECTED": 0,
                "right_censored_open": 1,
                "right_censored_armed": 1,
            },
            "maximum_cumulative_r_drawdown": {
                "value": "4.25",
                "basis": "MODELED_CLOSE_BUCKET_ORDER",
                "reason": None,
            },
            "modeled_exit_reason_counts": {
                "TARGET": 50,
                "STOP": 45,
            },
            "predeclared_screens": {
                "a_positive": True,
                "q_at_least_100": False,
                "four_x_at_most_a": True,
                "signed_positive_0_10_per_q": None,
                "signed_negative_0_10_per_q": None,
            },
        }
    return {
        "schema": V3_REPORT_SCHEMA,
        "science_admission_contract": "sf308-v2-saved-evidence-admission-v1",
        "strict_reference": {
            "scope": "IS_ONLY",
            "basis": "INDEPENDENT_OBSERVATIONAL_REFERENCE_NOT_SCENARIO_EXECUTION",
            "status_by_scenario": {key: "UNKNOWN" for key in sorted(lanes)},
            "execution_eligibility_proven": False,
        },
        "study_id": study_id,
        "attempt_id": "attempt-1",
        "is_start_inclusive": "2025-10-31T00:00:00Z",
        "is_end_exclusive": "2026-07-01T00:00:00Z",
        "oos": "SEALED",
        "execution_valid": False,
        "t09b": "UNPROVEN_NOT_PASS",
        "certainty": "SCENARIO_CONDITIONED",
        "economic_basis": "GROSS_MODELED_PRICE_DISTANCE_R_NOT_NET_OR_EXECUTABLE",
        "classification": classification,
        "scenario_sets": lanes,
        "assumption_sensitivity": {
            "basis": "INDEPENDENT_NON_POOLED_RESULTS",
            "path_ohlc_minus_olhc_by_profile": {
                "REFERENCE_RAW": {"status": "DEFINED", "value": "-0.002"},
                "ADVERSE_RAW": {"status": "DEFINED", "value": "-0.002"},
            },
            "raw_reference_minus_adverse_by_path": {
                "BTC_OHLC_PATH_V1": {"status": "DEFINED", "value": "0.001"},
                "BTC_OLHC_PATH_V1": {"status": "DEFINED", "value": "0.001"},
            },
        },
        "provenance": {
            "strategy": {"id": "btc_momentum_baseline_v0", "version": "0.1.0-experimental"},
            "instrument": "DELTA:BTCUSD",
        },
    }


def _encode(report: dict[str, Any]) -> tuple[bytes, str]:
    raw = json.dumps(report, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return raw, hashlib.sha256(raw).hexdigest()


def test_parse_v3_economics_bundle_preserves_14_fields_and_3_explicit_absent_markers() -> None:
    report = make_fictional_v3_report()
    raw, digest = _encode(report)
    receipt_hash = "b" * 64

    bundle = parse_v3_economics_bundle(
        raw,
        expected_report_sha256=digest,
        receipt_sha256=receipt_hash,
        classification="FICTIONAL",
    )

    assert bundle.report_sha256 == digest
    assert bundle.receipt_sha256 == receipt_hash
    assert bundle.execution_valid is False
    assert bundle.t09b_status == "UNPROVEN_NOT_PASS"
    assert bundle.window_scope == "IS_ONLY"
    assert bundle.oos_status == "SEALED"
    assert bundle.four_set_classification == "INCONCLUSIVE"
    assert bundle.absent_fields == ABSENT_V3_FIELDS
    assert len(bundle.lanes) == 4

    # All three canonical classify_four string outcomes preserve exact identity.
    for outcome in ("POSITIVE", "NEGATIVE", "INCONCLUSIVE"):
        r_out = make_fictional_v3_report(classification=outcome)
        b_raw, b_dig = _encode(r_out)
        parsed_out = parse_v3_economics_bundle(
            b_raw,
            expected_report_sha256=b_dig,
            receipt_sha256=receipt_hash,
            classification="FICTIONAL",
        )
        assert parsed_out.four_set_classification == outcome

    lane_api = bundle.lanes[0].api_payload()
    assert lane_api["gross_modeled_r_total"] == "12.50"
    assert lane_api["cutoff_lifecycle"]["CLOSED"] == 95
    assert lane_api["maximum_cumulative_r_drawdown"] == {
        "value": "4.25",
        "basis": "MODELED_CLOSE_BUCKET_ORDER",
        "reason": None,
    }
    assert lane_api["modeled_exit_reason_counts"] == {"TARGET": 50, "STOP": 45}
    for absent_name in ABSENT_V3_FIELDS:
        assert lane_api[absent_name] == ABSENT_FROM_V3_MARKER


def test_parse_v3_economics_bundle_rejects_tamper_floats_and_scientific_violations() -> None:
    base = make_fictional_v3_report()
    raw, digest = _encode(base)
    receipt_hash = "c" * 64

    # 1. Tampered report SHA-256 rejected.
    with pytest.raises(ValueError, match="Report SHA-256 mismatch"):
        parse_v3_economics_bundle(
            raw,
            expected_report_sha256="0" * 64,
            receipt_sha256=receipt_hash,
            classification="FICTIONAL",
        )

    # 2. Binary float rejected anywhere in payload.
    float_report = copy.deepcopy(base)
    first_lane = next(iter(float_report["scenario_sets"].values()))
    first_lane["win_rate"]["value"] = 0.5263
    f_raw, f_digest = _encode(float_report)
    with pytest.raises(ValueError, match="Binary float forbidden"):
        parse_v3_economics_bundle(
            f_raw,
            expected_report_sha256=f_digest,
            receipt_sha256=receipt_hash,
            classification="FICTIONAL",
        )

    # 3. execution_valid=True rejected.
    exec_report = copy.deepcopy(base)
    exec_report["execution_valid"] = True
    e_raw, e_digest = _encode(exec_report)
    with pytest.raises(ValueError, match="execution_valid == False"):
        parse_v3_economics_bundle(
            e_raw,
            expected_report_sha256=e_digest,
            receipt_sha256=receipt_hash,
            classification="FICTIONAL",
        )

    # 4. Unsealed OOS rejected.
    oos_report = copy.deepcopy(base)
    oos_report["oos"] = "OPEN"
    o_raw, o_digest = _encode(oos_report)
    with pytest.raises(ValueError, match="oos == 'SEALED'"):
        parse_v3_economics_bundle(
            o_raw,
            expected_report_sha256=o_digest,
            receipt_sha256=receipt_hash,
            classification="FICTIONAL",
        )

    # 5. Smuggled absent field rejected (zero silent recalculation).
    smuggled = copy.deepcopy(base)
    next(iter(smuggled["scenario_sets"].values()))["exclusion_fraction"] = "0.05"
    s_raw, s_digest = _encode(smuggled)
    with pytest.raises(ValueError, match="must not silently populate absent fields"):
        parse_v3_economics_bundle(
            s_raw,
            expected_report_sha256=s_digest,
            receipt_sha256=receipt_hash,
            classification="FICTIONAL",
        )

    # 6. Opportunity count invariant violation rejected.
    bad_counts = copy.deepcopy(base)
    next(iter(bad_counts["scenario_sets"].values()))["blocked_b"] = 21
    c_raw, c_digest = _encode(bad_counts)
    with pytest.raises(ValueError, match="opportunity count invariant failed"):
        parse_v3_economics_bundle(
            c_raw,
            expected_report_sha256=c_digest,
            receipt_sha256=receipt_hash,
            classification="FICTIONAL",
        )

    # 7. Invalid cutoff_lifecycle keys (missing or extra) rejected.
    bad_cutoff = copy.deepcopy(base)
    del next(iter(bad_cutoff["scenario_sets"].values()))["cutoff_lifecycle"]["right_censored_open"]
    k_raw, k_digest = _encode(bad_cutoff)
    with pytest.raises(ValueError, match="cutoff_lifecycle keys must equal"):
        parse_v3_economics_bundle(
            k_raw,
            expected_report_sha256=k_digest,
            receipt_sha256=receipt_hash,
            classification="FICTIONAL",
        )
    extra_cutoff = copy.deepcopy(base)
    next(iter(extra_cutoff["scenario_sets"].values()))["cutoff_lifecycle"]["EXTRA"] = 0
    ec_raw, ec_digest = _encode(extra_cutoff)
    with pytest.raises(ValueError, match="cutoff_lifecycle keys must equal"):
        parse_v3_economics_bundle(
            ec_raw,
            expected_report_sha256=ec_digest,
            receipt_sha256=receipt_hash,
            classification="FICTIONAL",
        )

    # 8. Missing or altered t09b scientific status rejected (REV-04).
    missing_t09b = copy.deepcopy(base)
    del missing_t09b["t09b"]
    mt_raw, mt_digest = _encode(missing_t09b)
    with pytest.raises(ValueError, match="t09b == 'UNPROVEN_NOT_PASS'"):
        parse_v3_economics_bundle(
            mt_raw,
            expected_report_sha256=mt_digest,
            receipt_sha256=receipt_hash,
            classification="FICTIONAL",
        )

    altered_t09b = copy.deepcopy(base)
    altered_t09b["t09b"] = "PASS"
    at_raw, at_digest = _encode(altered_t09b)
    with pytest.raises(ValueError, match="t09b == 'UNPROVEN_NOT_PASS'"):
        parse_v3_economics_bundle(
            at_raw,
            expected_report_sha256=at_digest,
            receipt_sha256=receipt_hash,
            classification="FICTIONAL",
        )

    # 9. AC-LOCAL-01: Non-string or non-canonical classification values rejected.
    for bad_cls in ({"outcome": "POSITIVE"}, "", "PASS", None):
        bad_cls_report = copy.deepcopy(base)
        bad_cls_report["classification"] = bad_cls
        bc_raw, bc_digest = _encode(bad_cls_report)
        with pytest.raises(ValueError, match="classification must be one of"):
            parse_v3_economics_bundle(
                bc_raw,
                expected_report_sha256=bc_digest,
                receipt_sha256=receipt_hash,
                classification="FICTIONAL",
            )

    # 10. REV-V3-01: Invalid maximum_cumulative_r_drawdown shapes, unhashable reason,
    # and empty-cohort inconsistencies rejected as ValueError (never TypeError).
    for bad_dd in (
        {"status": "DEFINED", "value": "4.25"},
        {"value": "-1.0", "basis": "MODELED_CLOSE_BUCKET_ORDER", "reason": None},
        {"value": "4.25", "basis": "WRONG_BASIS", "reason": None},
        {"value": "4.25", "basis": "MODELED_CLOSE_BUCKET_ORDER", "reason": "OTHER"},
        {"value": "4.25", "basis": "MODELED_CLOSE_BUCKET_ORDER", "reason": ["EMPTY_COHORT"]},
        {"value": "4.25", "basis": "MODELED_CLOSE_BUCKET_ORDER", "reason": {"k": "v"}},
        {"value": "4.25", "basis": "MODELED_CLOSE_BUCKET_ORDER", "reason": "EMPTY_COHORT"},
    ):
        bad_dd_report = copy.deepcopy(base)
        next(iter(bad_dd_report["scenario_sets"].values()))[
            "maximum_cumulative_r_drawdown"
        ] = bad_dd
        bd_raw, bd_digest = _encode(bad_dd_report)
        with pytest.raises(ValueError, match="maximum_cumulative_r_drawdown"):
            parse_v3_economics_bundle(
                bd_raw,
                expected_report_sha256=bd_digest,
                receipt_sha256=receipt_hash,
                classification="FICTIONAL",
            )

    # 11. REV-V3-02: Strict nested metric, exit-reason, holding-duration, and economic_basis checks.
    bad_basis = copy.deepcopy(base)
    bad_basis["economic_basis"] = "NET_LIVE_PROFITABILITY"
    bb_raw, bb_digest = _encode(bad_basis)
    with pytest.raises(ValueError, match="economic_basis must be"):
        parse_v3_economics_bundle(
            bb_raw,
            expected_report_sha256=bb_digest,
            receipt_sha256=receipt_hash,
            classification="FICTIONAL",
        )

    bad_metric = copy.deepcopy(base)
    next(iter(bad_metric["scenario_sets"].values()))["win_rate"] = {"status": "DEFINED"}
    bm_raw, bm_digest = _encode(bad_metric)
    with pytest.raises(ValueError, match="win_rate DEFINED keys"):
        parse_v3_economics_bundle(
            bm_raw,
            expected_report_sha256=bm_digest,
            receipt_sha256=receipt_hash,
            classification="FICTIONAL",
        )

    bad_exit = copy.deepcopy(base)
    next(iter(bad_exit["scenario_sets"].values()))["modeled_exit_reason_counts"] = {
        "TARGET": 50,
        "STOP": 44,
        "MANUAL": 1,
    }
    be_raw, be_digest = _encode(bad_exit)
    with pytest.raises(ValueError, match="modeled_exit_reason_counts keys must be subset"):
        parse_v3_economics_bundle(
            be_raw,
            expected_report_sha256=be_digest,
            receipt_sha256=receipt_hash,
            classification="FICTIONAL",
        )

    bad_hold = copy.deepcopy(base)
    next(iter(bad_hold["scenario_sets"].values()))["holding_duration_1m_buckets"] = {
        "status": "DEFINED",
        "min": 5,
    }
    bh_raw, bh_digest = _encode(bad_hold)
    with pytest.raises(ValueError, match="holding_duration_1m_buckets DEFINED keys"):
        parse_v3_economics_bundle(
            bh_raw,
            expected_report_sha256=bh_digest,
            receipt_sha256=receipt_hash,
            classification="FICTIONAL",
        )


def _build_producer_generated_v3_report(
    outcomes_per_lane: list[dict[str, Any]],
    *,
    study_id: str = "fictional-producer-generated",
) -> dict[str, Any]:
    """Generate a V3 report using the real producer functions _is_pair/classify_four."""
    manifest = {
        "session_and_window": {
            "is_start": "2025-10-31T00:00:00Z",
            "oos_start": "2026-07-01T00:00:00Z",
        }
    }
    expected_5m = 69984
    pairs: dict[tuple[str, str], dict[str, object]] = {}
    rows: dict[str, Any] = {}
    for policy in POLICIES:
        for profile in PROFILES:
            result = {"is_observed": expected_5m, "outcomes": outcomes_per_lane}
            population = {
                "created_opportunities": len(outcomes_per_lane),
                "blocked_actionable_signals": 0,
            }
            row = _is_pair(manifest, result, population)
            pairs[(policy, profile)] = row
            lane_key = f"science-{policy.lower()}-{profile.lower()}"
            rows[lane_key] = {
                "policy": policy,
                "profile": profile,
                "actionable_d": row["total_actionable_a_plus_b"],
                "created_a": row["created_opportunities_a"],
                "blocked_b": row["blocked_actionable_signals_b"],
                "qualified_is_closed_q": row["qualified_is_contained_closed_q"],
                "excluded_unresolved_x": row["excluded_or_censored_x"],
                "gross_modeled_r_total": row["total_gross_modeled_r"],
                "gross_modeled_r_mean_per_q": row["average_r_expectancy"],
                "win_rate": row["win_rate"],
                "holding_duration_1m_buckets": row["holding_duration_1m_buckets"],
                "profit_factor_r": row["profit_factor_r"],
                "maximum_cumulative_r_drawdown": row["maximum_cumulative_r_drawdown"],
                "frequency_per_1000_expected_5m_decisions": (
                    row["frequency_per_1000_expected_5m_decisions"]
                ),
                "modeled_exit_reason_counts": row["modeled_exit_reason_counts"],
                "cutoff_lifecycle": row["cutoff_lifecycle"],
            }
    return {
        "schema": V3_REPORT_SCHEMA,
        "science_admission_contract": "sf308-v2-saved-evidence-admission-v1",
        "strict_reference": {
            "scope": "IS_ONLY",
            "basis": "INDEPENDENT_OBSERVATIONAL_REFERENCE_NOT_SCENARIO_EXECUTION",
            "status_by_scenario": {k: "UNKNOWN" for k in sorted(rows)},
            "execution_eligibility_proven": False,
        },
        "study_id": study_id,
        "attempt_id": "attempt-1",
        "is_start_inclusive": "2025-10-31T00:00:00Z",
        "is_end_exclusive": "2026-07-01T00:00:00Z",
        "oos": "SEALED",
        "execution_valid": False,
        "t09b": "UNPROVEN_NOT_PASS",
        "certainty": "SCENARIO_CONDITIONED",
        "economic_basis": "GROSS_MODELED_PRICE_DISTANCE_R_NOT_NET_OR_EXECUTABLE",
        "classification": classify_four(pairs),
        "scenario_sets": rows,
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
        "provenance": {
            "strategy": {"id": "btc_momentum_baseline_v0", "version": "0.1.0-experimental"},
            "instrument": "DELTA:BTCUSD",
        },
    }


def test_producer_generated_empty_and_nonempty_cohorts_including_exponent_notation() -> None:
    """REV-V3-01 & REV-V3-02: Actual producer functions round-trip cleanly."""
    receipt_hash = "e" * 64

    # 1. Empty cohort (Q=0): UNDEFINED metrics + EMPTY_COHORT zero drawdown.
    empty_report = _build_producer_generated_v3_report([])
    e_raw, e_digest = _encode(empty_report)
    empty_bundle = parse_v3_economics_bundle(
        e_raw,
        expected_report_sha256=e_digest,
        receipt_sha256=receipt_hash,
        classification="FICTIONAL",
    )
    assert empty_bundle.four_set_classification == "INCONCLUSIVE"
    lane0 = empty_bundle.lanes[0]
    assert lane0.maximum_cumulative_r_drawdown == {
        "value": "0",
        "basis": "MODELED_CLOSE_BUCKET_ORDER",
        "reason": "EMPTY_COHORT",
    }
    assert lane0.win_rate == {"status": "UNDEFINED", "reason": "NO_CLOSED_TRADES", "value": None}
    assert lane0.holding_duration_1m_buckets == {
        "status": "UNDEFINED",
        "reason": "NO_CLOSED_TRADES",
    }

    # 2. Non-empty cohort with tiny negative loss producing exponent-notation drawdown ("1E-7").
    nonempty_outcomes = [
        {
            "signal_interval_end": "2025-11-01T00:05:00Z",
            "entry_bucket": "2025-11-01T00:06:00Z",
            "exit_bucket": "2025-11-01T00:10:00Z",
            "terminal_event_bucket": "2025-11-01T00:10:00Z",
            "state": "CLOSED",
            "reason": "TARGET",
            "r": "1.50",
            "holding_span_1m_buckets": 4,
        },
        {
            "signal_interval_end": "2025-11-01T00:15:00Z",
            "entry_bucket": "2025-11-01T00:16:00Z",
            "exit_bucket": "2025-11-01T00:20:00Z",
            "terminal_event_bucket": "2025-11-01T00:20:00Z",
            "state": "CLOSED",
            "reason": "STOP",
            "r": "-0.0000001",
            "holding_span_1m_buckets": 4,
        },
    ]
    nonempty_report = _build_producer_generated_v3_report(nonempty_outcomes)
    assert (
        nonempty_report["scenario_sets"]["science-btc_ohlc_path_v1-reference_raw"][
            "maximum_cumulative_r_drawdown"
        ]["value"]
        == "1E-7"
    )
    n_raw, n_digest = _encode(nonempty_report)
    nonempty_bundle = parse_v3_economics_bundle(
        n_raw,
        expected_report_sha256=n_digest,
        receipt_sha256=receipt_hash,
        classification="FICTIONAL",
    )
    assert nonempty_bundle.lanes[0].maximum_cumulative_r_drawdown["value"] == "1E-7"
    assert nonempty_bundle.lanes[0].maximum_cumulative_r_drawdown["reason"] is None
    assert nonempty_bundle.lanes[0].modeled_exit_reason_counts == {"STOP": 1, "TARGET": 1}

    # 3. Single tiny-loss producer cohort emitting exponent gross_modeled_r_total == "-1E-7".
    tiny_loss_report = _build_producer_generated_v3_report(
        [
            {
                "signal_interval_end": "2025-11-01T00:05:00Z",
                "entry_bucket": "2025-11-01T00:06:00Z",
                "exit_bucket": "2025-11-01T00:10:00Z",
                "terminal_event_bucket": "2025-11-01T00:10:00Z",
                "state": "CLOSED",
                "reason": "STOP",
                "r": "-0.0000001",
                "holding_span_1m_buckets": 4,
            }
        ]
    )
    assert (
        tiny_loss_report["scenario_sets"]["science-btc_ohlc_path_v1-reference_raw"][
            "gross_modeled_r_total"
        ]
        == "-1E-7"
    )
    t_raw, t_digest = _encode(tiny_loss_report)
    tiny_bundle = parse_v3_economics_bundle(
        t_raw,
        expected_report_sha256=t_digest,
        receipt_sha256=receipt_hash,
        classification="FICTIONAL",
    )
    assert tiny_bundle.lanes[0].gross_modeled_r_total_text == "-1E-7"

    # 4. Valid producer total exceeding 84 characters accepted without truncation.
    long_r = "0." + ("1" * 90)
    assert len(long_r) == 92 > 84
    long_report = _build_producer_generated_v3_report(
        [
            {
                "signal_interval_end": "2025-11-01T00:05:00Z",
                "entry_bucket": "2025-11-01T00:06:00Z",
                "exit_bucket": "2025-11-01T00:10:00Z",
                "terminal_event_bucket": "2025-11-01T00:10:00Z",
                "state": "CLOSED",
                "reason": "TARGET",
                "r": long_r,
                "holding_span_1m_buckets": 4,
            }
        ]
    )
    assert (
        long_report["scenario_sets"]["science-btc_ohlc_path_v1-reference_raw"][
            "gross_modeled_r_total"
        ]
        == long_r
    )
    l_raw, l_digest = _encode(long_report)
    long_bundle = parse_v3_economics_bundle(
        l_raw,
        expected_report_sha256=l_digest,
        receipt_sha256=receipt_hash,
        classification="FICTIONAL",
    )
    assert long_bundle.lanes[0].gross_modeled_r_total_text == long_r

    # 5. NaN, Infinity, and malformed gross_modeled_r_total values rejected.
    for bad_total in ("NaN", "Infinity", "-Infinity", "1E", "--1.0", 1.5):
        bad_rep = copy.deepcopy(tiny_loss_report)
        next(iter(bad_rep["scenario_sets"].values()))["gross_modeled_r_total"] = bad_total
        b_raw, b_digest = _encode(bad_rep)
        with pytest.raises(ValueError):
            parse_v3_economics_bundle(
                b_raw,
                expected_report_sha256=b_digest,
                receipt_sha256=receipt_hash,
                classification="FICTIONAL",
            )
