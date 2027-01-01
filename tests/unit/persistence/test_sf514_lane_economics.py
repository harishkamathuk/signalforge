"""Unit tests for SF-514 (D-ECON-1-R1) eligibility-before-access and exact R fidelity."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from decimal import Decimal
from typing import Any

import pytest

from signalforge.persistence.research_lane_economics import (
    SOURCE_FIELD,
    SOURCE_SCHEMA,
    compute_overlay_sha256,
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
    """REV-ECON-R1-01: Guarded fixtures raise if 'r' is touched on EXPIRED or censored rows."""
    # 1. Boundary-censored outcome (terminal_event_bucket >= IS_END): must NOT touch 'r'.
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
            "oos_exit_reason": "SECRET_OOS",
        },
        forbidden_keys=frozenset({"r", "oos_exit_reason"}),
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
