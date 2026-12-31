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

    # 7. Missing nested cutoff_lifecycle key rejected.
    bad_cutoff = copy.deepcopy(base)
    del next(iter(bad_cutoff["scenario_sets"].values()))["cutoff_lifecycle"]["right_censored_open"]
    k_raw, k_digest = _encode(bad_cutoff)
    with pytest.raises(ValueError, match="cutoff_lifecycle missing required keys"):
        parse_v3_economics_bundle(
            k_raw,
            expected_report_sha256=k_digest,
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

    # 10. AC-LOCAL-02: Invalid maximum_cumulative_r_drawdown shapes/values rejected.
    for bad_dd in (
        {"status": "DEFINED", "value": "4.25"},
        {"value": "-1.0", "basis": "MODELED_CLOSE_BUCKET_ORDER", "reason": None},
        {"value": "4.25", "basis": "WRONG_BASIS", "reason": None},
        {"value": "4.25", "basis": "MODELED_CLOSE_BUCKET_ORDER", "reason": "OTHER"},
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
