"""Unit tests for SF-514 (D-ECON-1-R1) eligibility-before-access and exact R fidelity."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from decimal import Decimal
from typing import Any

import pytest

from signalforge.persistence.research_lane_economics import (
    MAX_R_TEXT_LENGTH,
    SOURCE_FIELD,
    SOURCE_SCHEMA,
    LaneEconomicsDisclosureAuthority,
    compute_overlay_sha256,
    extract_lane_economics_from_source_bytes,
    extract_lane_economics_overlay,
)

STUDY_ID = "a" * 64
QUAL_ID = "b" * 64
RESULT_SHA = "c" * 64
DECISION_END = "2026-01-01T00:05:00+00:00"
SIGNAL_START = "2026-01-01T00:00:00+00:00"


class GuardedOutcome(Mapping[str, Any]):
    """Test double that raises if forbidden economic/OOS keys are ever read (REV-ECON-R1-01)."""

    def __init__(self, data: dict[str, Any], *, forbidden_keys: frozenset[str]) -> None:
        self._data = dict(data)
        self._forbidden = forbidden_keys

    def __getitem__(self, key: str) -> Any:
        if key in self._forbidden:
            raise AssertionError(f"INELIGIBLE_ECONOMIC_FIELD_ACCESS: {key!r}")
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)


def _closed_outcome(r_value: object) -> dict[str, Any]:
    return {
        "opportunity_id": "opp-001",
        "signal_interval_start": SIGNAL_START,
        "signal_interval_end": DECISION_END,
        "state": "CLOSED",
        "reason": "TARGET",
        "entry_bucket": "2026-01-01T00:06:00+00:00",
        "exit_bucket": "2026-01-01T00:10:00+00:00",
        "terminal_event_bucket": "2026-01-01T00:10:00+00:00",
        "r": r_value,
    }


def test_eligibility_before_access_never_reads_r_or_oos_on_ineligible_outcomes() -> None:
    """REV-ECON-R1-01 & REV03: Guarded fixtures forbid actual r/reason/entry/exit on OOS rows."""
    # 1. Boundary-censored outcome (terminal_event_bucket > IS_END):
    # must NOT touch actual 'r', 'state', 'reason', 'entry_bucket', or 'exit_bucket'.
    censored = GuardedOutcome(
        {
            "opportunity_id": "opp-censored",
            "signal_interval_start": "2026-06-30T23:50:00+00:00",
            "signal_interval_end": "2026-06-30T23:55:00+00:00",
            "state": "CLOSED",
            "reason": "TARGET",
            "entry_bucket": "2026-06-30T23:56:00+00:00",
            "exit_bucket": "2026-07-01T00:05:00+00:00",
            "terminal_event_bucket": "2026-07-01T00:05:00+00:00",
            "r": "9.99",
        },
        forbidden_keys=frozenset({"r", "state", "reason", "entry_bucket", "exit_bucket"}),
    )
    overlay_censored = extract_lane_economics_overlay(
        censored,
        study_id=STUDY_ID,
        qualification_id=QUAL_ID,
        classification="FICTIONAL",
        decision_end="2026-06-30T23:55:00+00:00",
        path="BTC_OHLC_PATH_V1",
        profile="REFERENCE_RAW",
        result_sha256=RESULT_SHA,
    )
    assert overlay_censored.r_status == "WITHHELD"
    assert overlay_censored.r_reason_code == "BOUNDARY_CENSORED"
    assert overlay_censored.r_text is None
    assert overlay_censored.wire_value() == {
        "status": "WITHHELD",
        "reason_code": "BOUNDARY_CENSORED",
    }

    # 1b. Exact-split boundary (terminal_event_bucket == IS_END) with CLOSED state:
    # must NOT touch 'r', 'reason', 'entry_bucket', or 'exit_bucket'.
    exact_split_closed = GuardedOutcome(
        {
            "opportunity_id": "opp-split-closed",
            "signal_interval_start": "2026-06-30T23:50:00+00:00",
            "signal_interval_end": "2026-06-30T23:55:00+00:00",
            "state": "CLOSED",
            "reason": "STOP",
            "entry_bucket": "2026-06-30T23:56:00+00:00",
            "exit_bucket": "2026-07-01T00:00:00+00:00",
            "terminal_event_bucket": "2026-07-01T00:00:00+00:00",
            "r": "-1.00",
        },
        forbidden_keys=frozenset({"r", "reason", "entry_bucket", "exit_bucket"}),
    )
    overlay_split = extract_lane_economics_overlay(
        exact_split_closed,
        study_id=STUDY_ID,
        qualification_id=QUAL_ID,
        classification="FICTIONAL",
        decision_end="2026-06-30T23:55:00+00:00",
        path="BTC_OHLC_PATH_V1",
        profile="REFERENCE_RAW",
        result_sha256=RESULT_SHA,
    )
    assert overlay_split.r_status == "WITHHELD"
    assert overlay_split.r_reason_code == "BOUNDARY_CENSORED"

    # 2. EXPIRED outcome: must NOT touch 'r'.
    expired = GuardedOutcome(
        {
            "opportunity_id": "opp-expired",
            "signal_interval_start": SIGNAL_START,
            "signal_interval_end": DECISION_END,
            "state": "EXPIRED",
            "reason": "VALIDITY_WINDOW_END",
            "entry_bucket": None,
            "exit_bucket": None,
            "terminal_event_bucket": "2026-01-01T00:10:00+00:00",
            "r": None,
        },
        forbidden_keys=frozenset({"r"}),
    )
    overlay_expired = extract_lane_economics_overlay(
        expired,
        study_id=STUDY_ID,
        qualification_id=QUAL_ID,
        classification="FICTIONAL",
        decision_end=DECISION_END,
        path="BTC_OHLC_PATH_V1",
        profile="ADVERSE_RAW",
        result_sha256=RESULT_SHA,
    )
    assert overlay_expired.r_status == "NOT_APPLICABLE"
    assert overlay_expired.r_reason_code == "NO_FILL"
    assert overlay_expired.r_text is None

    # 3. Exact-split VALIDITY_WINDOW_END expiry (terminal == IS_END) -> NOT_APPLICABLE/NO_FILL.
    split_expired = GuardedOutcome(
        {
            "opportunity_id": "opp-split-exp",
            "signal_interval_start": "2026-06-30T23:50:00+00:00",
            "signal_interval_end": "2026-06-30T23:55:00+00:00",
            "state": "EXPIRED",
            "reason": "VALIDITY_WINDOW_END",
            "entry_bucket": None,
            "exit_bucket": None,
            "terminal_event_bucket": "2026-07-01T00:00:00+00:00",
            "r": None,
        },
        forbidden_keys=frozenset({"r"}),
    )
    overlay_split = extract_lane_economics_overlay(
        split_expired,
        study_id=STUDY_ID,
        qualification_id=QUAL_ID,
        classification="FICTIONAL",
        decision_end="2026-06-30T23:55:00+00:00",
        path="BTC_OLHC_PATH_V1",
        profile="REFERENCE_RAW",
        result_sha256=RESULT_SHA,
    )
    assert overlay_split.r_status == "NOT_APPLICABLE"
    assert overlay_split.r_reason_code == "NO_FILL"


def test_exact_finite_decimal_fidelity_missingness_and_domain_digest() -> None:
    """REV-ECON-R1-02 & REV-ECON-R1-04: Positive/negative/zero/exponent/long strings & digest."""
    long_r = "0." + ("1" * 90)
    samples = [
        ("1.50", "1.50"),
        ("-1.00", "-1.00"),
        ("0", "0"),
        ("-0", "-0"),
        ("-1E-7", "-1E-7"),
        (Decimal("-0.0000001"), "-1E-7"),
        (long_r, long_r),
    ]
    for raw_r, expected_text in samples:
        overlay = extract_lane_economics_overlay(
            _closed_outcome(raw_r),
            study_id=STUDY_ID,
            qualification_id=QUAL_ID,
            classification="FICTIONAL",
            decision_end=DECISION_END,
            path="BTC_OHLC_PATH_V1",
            profile="REFERENCE_RAW",
            result_sha256=RESULT_SHA,
        )
        assert overlay.r_status == "SAVED"
        assert overlay.r_reason_code is None
        assert overlay.r_text == expected_text
        assert overlay.wire_value() == {"status": "SAVED", "value": expected_text}
        assert overlay.source_schema == SOURCE_SCHEMA
        assert overlay.source_field == SOURCE_FIELD

    # Missing 'r' on eligible CLOSED outcome -> truthful UNAVAILABLE / NOT_RECORDED.
    unrecorded = extract_lane_economics_overlay(
        _closed_outcome(None),
        study_id=STUDY_ID,
        qualification_id=QUAL_ID,
        classification="FICTIONAL",
        decision_end=DECISION_END,
        path="BTC_OHLC_PATH_V1",
        profile="REFERENCE_RAW",
        result_sha256=RESULT_SHA,
    )
    assert unrecorded.r_status == "UNAVAILABLE"
    assert unrecorded.r_reason_code == "NOT_RECORDED"
    assert unrecorded.r_text is None

    # Non-finite, binary float, and malformed R values fail closed.
    for bad_r in (1.5, float("nan"), Decimal("NaN"), Decimal("Infinity"), "NaN", "Infinity", "1E"):
        with pytest.raises(ValueError):
            extract_lane_economics_overlay(
                _closed_outcome(bad_r),
                study_id=STUDY_ID,
                qualification_id=QUAL_ID,
                classification="FICTIONAL",
                decision_end=DECISION_END,
                path="BTC_OHLC_PATH_V1",
                profile="REFERENCE_RAW",
                result_sha256=RESULT_SHA,
            )

    # Domain-separated digest changes when any identity or value field changes.
    d1 = compute_overlay_sha256(
        study_id=STUDY_ID,
        qualification_id=QUAL_ID,
        classification="FICTIONAL",
        decision_end=DECISION_END,
        path="BTC_OHLC_PATH_V1",
        profile="REFERENCE_RAW",
        source_schema=SOURCE_SCHEMA,
        source_field=SOURCE_FIELD,
        opportunity_id="opp-001",
        result_sha256=RESULT_SHA,
        r_status="SAVED",
        r_reason_code=None,
        r_text="1.50",
    )
    d2 = compute_overlay_sha256(
        study_id=STUDY_ID,
        qualification_id=QUAL_ID,
        classification="FICTIONAL",
        decision_end=DECISION_END,
        path="BTC_OHLC_PATH_V1",
        profile="REFERENCE_RAW",
        source_schema=SOURCE_SCHEMA,
        source_field=SOURCE_FIELD,
        opportunity_id="opp-002",
        result_sha256=RESULT_SHA,
        r_status="SAVED",
        r_reason_code=None,
        r_text="1.50",
    )
    assert d1 != d2


def test_bounded_source_bytes_extraction_verifies_digest_and_protects_oos(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """COR01 / REV02 & REV03: Canonical type-tagged ['map', ...] opaque decode + OOS protection."""
    import hashlib
    import json

    from signalforge.config.identity import canonical_config_json
    from signalforge.persistence import research_lane_economics as mod
    from signalforge.research.scenario_reportability import _decode_canonical

    doc: dict[str, object] = {
        "scenario_result_id": "d" * 64,
        "manifest": {
            "strategy": {"strategy_id": "btc_momentum_baseline_v0"},
            "session_and_window": {"is_start": "2025-10-31T00:00:00+00:00"},
        },
        "result": {
            "schema_version": SOURCE_SCHEMA,
            "execution_valid": False,
            "certainty": "SCENARIO_CONDITIONED",
            "outcomes": [
                {
                    "opportunity_id": "opp-is-target",
                    "signal_interval_start": SIGNAL_START,
                    "signal_interval_end": DECISION_END,
                    "state": "CLOSED",
                    "reason": "TARGET",
                    "entry_bucket": "2026-01-01T00:06:00+00:00",
                    "exit_bucket": "2026-01-01T00:10:00+00:00",
                    "terminal_event_bucket": "2026-01-01T00:10:00+00:00",
                    "r": Decimal("1.50"),
                },
                {
                    "opportunity_id": "opp-is-exp",
                    "signal_interval_start": "2026-01-01T00:05:00+00:00",
                    "signal_interval_end": "2026-01-01T00:10:00+00:00",
                    "state": "CLOSED",
                    "reason": "STOP",
                    "entry_bucket": "2026-01-01T00:11:00+00:00",
                    "exit_bucket": "2026-01-01T00:14:00+00:00",
                    "terminal_event_bucket": "2026-01-01T00:14:00+00:00",
                    "r": Decimal("-1E-7"),
                },
                {
                    "opportunity_id": "opp-boundary-oos",
                    "signal_interval_start": "2026-06-30T23:50:00+00:00",
                    "signal_interval_end": "2026-06-30T23:55:00+00:00",
                    "state": "CLOSED",
                    "reason": "TARGET",
                    "entry_bucket": "2026-06-30T23:56:00+00:00",
                    "exit_bucket": "2026-07-01T00:05:00+00:00",
                    "terminal_event_bucket": "2026-07-01T00:05:00+00:00",
                    "r": Decimal("99.99"),
                },
            ],
        },
    }
    raw = (canonical_config_json(doc) + "\n").encode("utf-8")
    assert raw.startswith(b'["map",')
    assert _decode_canonical(raw)["result"]["schema_version"] == SOURCE_SCHEMA
    digest = hashlib.sha256(raw).hexdigest()

    # Negative: plain JSON object root (non-canonical) must fail closed.
    plain_obj = json.dumps(
        {"manifest": {}, "result": {"schema_version": SOURCE_SCHEMA, "outcomes": []}}
    ).encode()
    with pytest.raises(ValueError, match="Expected JSON array"):
        extract_lane_economics_from_source_bytes(
            plain_obj,
            expected_result_sha256=hashlib.sha256(plain_obj).hexdigest(),
            study_id=STUDY_ID,
            qualification_id=QUAL_ID,
            classification="AUTHENTIC",
            decision_end=DECISION_END,
            path="BTC_OHLC_PATH_V1",
            profile="REFERENCE_RAW",
        )

    # Negative: unsorted canonical map keys must fail closed.
    unsorted_raw = b'["map",[["result",["map",[]]],["manifest",["map",[]]]]]\n'
    with pytest.raises(ValueError, match="Duplicate or unsorted canonical map key"):
        extract_lane_economics_from_source_bytes(
            unsorted_raw,
            expected_result_sha256=hashlib.sha256(unsorted_raw).hexdigest(),
            study_id=STUDY_ID,
            qualification_id=QUAL_ID,
            classification="AUTHENTIC",
            decision_end=DECISION_END,
            path="BTC_OHLC_PATH_V1",
            profile="REFERENCE_RAW",
        )

    # Negative: wrong canonical tag on 'r' (['str', '1.5'] instead of ['decimal', '1.5']).
    wrong_r_tag = raw.replace(b'["r",["decimal","1.5"]]', b'["r",["str","1.5"]]')
    assert wrong_r_tag != raw
    with pytest.raises(ValueError, match="must be tagged 'decimal' or 'null'"):
        extract_lane_economics_from_source_bytes(
            wrong_r_tag,
            expected_result_sha256=hashlib.sha256(wrong_r_tag).hexdigest(),
            study_id=STUDY_ID,
            qualification_id=QUAL_ID,
            classification="AUTHENTIC",
            decision_end=DECISION_END,
            path="BTC_OHLC_PATH_V1",
            profile="REFERENCE_RAW",
        )

    # Negative: trailing non-whitespace bytes fail closed.
    trailing_raw = raw + b"[]"
    with pytest.raises(ValueError, match="Unexpected trailing data"):
        extract_lane_economics_from_source_bytes(
            trailing_raw,
            expected_result_sha256=hashlib.sha256(trailing_raw).hexdigest(),
            study_id=STUDY_ID,
            qualification_id=QUAL_ID,
            classification="AUTHENTIC",
            decision_end=DECISION_END,
            path="BTC_OHLC_PATH_V1",
            profile="REFERENCE_RAW",
        )

    # Spy on json.loads inside research_lane_economics to prove opaque decoding boundary:
    # neither the full document nor any OOS '99.99' value is ever passed to json.loads.
    decoded_slices: list[str] = []
    real_loads = json.loads

    def spy_loads(s: str, *args: Any, **kwargs: Any) -> Any:
        decoded_slices.append(s)
        return real_loads(s, *args, **kwargs)

    monkeypatch.setattr(mod.json, "loads", spy_loads)

    # 1. Valid IS-contained outcome binds exact opportunity_id, exact Decimal text, and digest,
    #    without ever decoding the sibling OOS outcome's 'r' ("99.99").
    ov, decoded = extract_lane_economics_from_source_bytes(
        raw,
        expected_result_sha256=digest,
        study_id=STUDY_ID,
        qualification_id=QUAL_ID,
        classification="AUTHENTIC",
        decision_end=DECISION_END,
        path="BTC_OHLC_PATH_V1",
        profile="REFERENCE_RAW",
    )
    assert ov.opportunity_id == "opp-is-target"
    assert ov.result_sha256 == digest
    assert ov.r_status == "SAVED"
    assert ov.r_text == "1.5"
    assert "r" in decoded
    assert all("99.99" not in sl for sl in decoded_slices)

    # 1b. Exact exponent-notation canonical decimal ('-1E-7') preserved.
    decoded_slices.clear()
    ov_exp, _ = extract_lane_economics_from_source_bytes(
        raw,
        expected_result_sha256=digest,
        study_id=STUDY_ID,
        qualification_id=QUAL_ID,
        classification="AUTHENTIC",
        decision_end="2026-01-01T00:10:00+00:00",
        path="BTC_OHLC_PATH_V1",
        profile="REFERENCE_RAW",
    )
    assert ov_exp.r_status == "SAVED"
    assert ov_exp.r_text == "-0.0000001"
    assert all("99.99" not in sl for sl in decoded_slices)

    # 2. Boundary-censored outcome NEVER decodes r/state/reason/entry/exit or "99.99".
    decoded_slices.clear()
    ov_oos, decoded_oos = extract_lane_economics_from_source_bytes(
        raw,
        expected_result_sha256=digest,
        study_id=STUDY_ID,
        qualification_id=QUAL_ID,
        classification="AUTHENTIC",
        decision_end="2026-06-30T23:55:00+00:00",
        path="BTC_OHLC_PATH_V1",
        profile="REFERENCE_RAW",
    )
    assert ov_oos.r_status == "WITHHELD"
    assert ov_oos.r_reason_code == "BOUNDARY_CENSORED"
    assert not (set(decoded_oos) & {"r", "state", "reason", "entry_bucket", "exit_bucket"})
    assert all("99.99" not in sl for sl in decoded_slices)
    assert all("2026-06-30T23:56:00+00:00" not in sl for sl in decoded_slices)

    # 3. Digest mismatch fails closed.
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        extract_lane_economics_from_source_bytes(
            raw,
            expected_result_sha256="0" * 64,
            study_id=STUDY_ID,
            qualification_id=QUAL_ID,
            classification="AUTHENTIC",
            decision_end=DECISION_END,
            path="BTC_OHLC_PATH_V1",
            profile="REFERENCE_RAW",
        )


def test_r_text_length_aligned_with_atlas_2048_ceiling() -> None:
    """REV06: Backend and Atlas enforce the exact same 2048-char finite decimal ceiling."""
    at_limit = "1." + ("0" * (MAX_R_TEXT_LENGTH - 3)) + "5"
    assert len(at_limit) == MAX_R_TEXT_LENGTH
    ov = extract_lane_economics_overlay(
        _closed_outcome(at_limit),
        study_id=STUDY_ID,
        qualification_id=QUAL_ID,
        classification="FICTIONAL",
        decision_end=DECISION_END,
        path="BTC_OHLC_PATH_V1",
        profile="REFERENCE_RAW",
        result_sha256=RESULT_SHA,
    )
    assert ov.r_text == at_limit

    over_limit = "1." + ("0" * (MAX_R_TEXT_LENGTH - 2)) + "5"
    assert len(over_limit) == MAX_R_TEXT_LENGTH + 1
    with pytest.raises(ValueError, match="exceeds admitted length limit"):
        extract_lane_economics_overlay(
            _closed_outcome(over_limit),
            study_id=STUDY_ID,
            qualification_id=QUAL_ID,
            classification="FICTIONAL",
            decision_end=DECISION_END,
            path="BTC_OHLC_PATH_V1",
            profile="REFERENCE_RAW",
            result_sha256=RESULT_SHA,
        )


def test_disclosure_authority_contract_validation() -> None:
    """REV01: FULL_ELIGIBLE_IS disabled under SF-514; representative selection mandatory."""
    with pytest.raises(ValueError, match="Only REPRESENTATIVE_SELECTION"):
        LaneEconomicsDisclosureAuthority(
            authority_id="D-ECON-1-R1",
            study_id=STUDY_ID,
            qualification_id=QUAL_ID,
            scope_kind="FULL_ELIGIBLE_IS",  # type: ignore[arg-type]
            allowed_decisions=frozenset({DECISION_END}),
        )

    with pytest.raises(ValueError, match="non-empty allowed_decisions"):
        LaneEconomicsDisclosureAuthority(
            authority_id="D-ECON-1-R1",
            study_id=STUDY_ID,
            qualification_id=QUAL_ID,
            scope_kind="REPRESENTATIVE_SELECTION",
            allowed_decisions=frozenset(),
        )

    flag = {"active": True}
    auth = LaneEconomicsDisclosureAuthority(
        authority_id="D-ECON-1-R1",
        study_id=STUDY_ID,
        qualification_id=QUAL_ID,
        scope_kind="REPRESENTATIVE_SELECTION",
        allowed_decisions=frozenset({DECISION_END}),
        is_active_check=lambda: flag["active"],
    )
    assert auth.is_currently_active() is True
    assert auth.permits_decision(DECISION_END) is True
    assert auth.permits_decision("2026-01-01T00:10:00+00:00") is False
    flag["active"] = False
    assert auth.is_currently_active() is False
