"""SF-335 fictional runner and real Streamlit entry-path regression tests."""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from signalforge.explorer.fictional import (
    DECISION_CASES,
    IS_END,
    SCENARIOS,
    EvidenceError,
    fixture,
    validate,
)


@pytest.mark.parametrize("case", DECISION_CASES)
def test_existing_synthetic_oracle_and_four_lane_identity(case: str) -> None:
    example = fixture(case)
    assert len(example.lanes) == 4
    assert tuple(lane.scenario for lane in example.lanes) == SCENARIOS
    assert all(lane.signal_end.isoformat() == example.decision_id for lane in example.lanes)
    assert len(example.source_identity) == 64
    assert len(example.configuration_identity) == 64
    assert example.candles


def test_s01_reference_ambiguity_and_null_unfilled_expiry() -> None:
    example = fixture("S01")
    ohlc, olhc, *_ = example.lanes
    assert ohlc.state == "CLOSED"
    assert ohlc.reason == "STOP"
    assert ohlc.entry == Decimal("90490.4")
    assert ohlc.exit == Decimal("89500")
    assert ohlc.gross_r == Decimal("-1")
    assert olhc.state == "EXPIRED"
    assert olhc.reason == "PRE_ENTRY_INVALIDATION"
    assert all(value is None for value in (
        olhc.entry, olhc.entry_bucket, olhc.target, olhc.exit, olhc.gross_r,
    ))


def test_s02_reference_target_stop_and_gap_entry() -> None:
    example = fixture("S02")
    ohlc, olhc, *_ = example.lanes
    assert ohlc.raw_trigger == olhc.raw_trigger == Decimal("90490.4")
    assert ohlc.entry == olhc.entry == Decimal("90500")
    assert ohlc.stop == olhc.stop == Decimal("89500")
    assert ohlc.target == olhc.target == Decimal("92000")
    assert ohlc.reason == "TARGET" and ohlc.gross_r == Decimal("1.5")
    assert olhc.reason == "STOP" and olhc.gross_r == Decimal("-1")
    assert ohlc.trace_available and olhc.trace_available


def test_f1_causal_blockers_and_distinct_local_identities() -> None:
    example = fixture("F1")
    assert [lane.membership for lane in example.lanes] == [
        "CREATED", "CREATED", "BLOCKED", "BLOCKED",
    ]
    for lane in example.lanes[2:]:
        assert lane.blocking_opportunity_id is not None
        assert lane.blocking_state == "OPEN"
        assert lane.opportunity_id is None and lane.entry is None


def test_wrong_decision_or_lane_is_rejected() -> None:
    evidence = fixture("S02")
    bad_lane = replace(
        evidence.lanes[0],
        signal_end=evidence.lanes[0].signal_end + timedelta(minutes=5),
    )
    with pytest.raises(EvidenceError, match="UNVERIFIED_DECISION_JOIN"):
        validate(replace(evidence, lanes=(bad_lane, *evidence.lanes[1:])))
    with pytest.raises(EvidenceError, match="INVALID_FOUR_LANE_SET"):
        validate(replace(evidence, lanes=(evidence.lanes[0],) * 4))


def test_single_mixed_oos_row_fails_closed() -> None:
    evidence = fixture("S02")
    bad = replace(
        evidence,
        candles=evidence.candles + (replace(evidence.candles[-1], at=IS_END),),
    )
    with pytest.raises(EvidenceError, match="INCOMPLETE_CANDLE_SEQUENCE_OR_OOS"):
        validate(bad)


def test_missing_candle_and_invalid_price_denied() -> None:
    evidence = fixture("S02")
    with pytest.raises(EvidenceError, match="INCOMPLETE_CANDLE_SEQUENCE_OR_OOS"):
        validate(replace(evidence, candles=evidence.candles[:2] + evidence.candles[3:]))
    malformed = replace(evidence.candles[2], high=Decimal("-1"))
    with pytest.raises(EvidenceError, match="INVALID_FICTIONAL_OHLCV"):
        validate(replace(
            evidence,
            candles=evidence.candles[:2] + (malformed,) + evidence.candles[3:],
        ))


def test_blocked_and_expired_cannot_fabricate_fills() -> None:
    s01 = fixture("S01")
    invalid = replace(s01.lanes[1], entry=Decimal("100"))
    with pytest.raises(EvidenceError, match="FABRICATED_EXPIRED_FILL"):
        validate(replace(s01, lanes=(s01.lanes[0], invalid, *s01.lanes[2:])))
    f1 = fixture("F1")
    fake = replace(f1.lanes[2], target=Decimal("100"))
    with pytest.raises(EvidenceError, match="FABRICATED_BLOCKED_OPPORTUNITY"):
        validate(replace(f1, lanes=(*f1.lanes[:2], fake, f1.lanes[3])))


@pytest.mark.parametrize("case", DECISION_CASES)
def test_plotly_each_lane_including_unfilled_and_blocked(case: str) -> None:
    from signalforge.explorer.app import make_figure

    evidence = fixture(case)
    for lane in evidence.lanes:
        figure = make_figure(evidence, lane)
        assert figure.data[0].type == "candlestick"
        assert figure.data[1].type == "bar"
        assert len(figure.data[0].x) == len(evidence.candles)


def test_real_streamlit_app_entry_path() -> None:
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_file(
        Path(__file__).resolve().parents[1] / "signalforge/explorer/app.py"
    ).run(timeout=90)
    assert not app.exception
    assert "Fictional Backtest Explorer" in app.title[0].value
    assert len(app.radio) == 2
    app.radio[1].set_value("BTC_OLHC_PATH_V1 / REFERENCE_RAW").run(timeout=90)
    assert not app.exception


def test_closed_missing_levels_or_out_of_order_lifecycle_denied() -> None:
    evidence = fixture("S02")
    lane = evidence.lanes[0]
    with pytest.raises(EvidenceError, match="INCOMPLETE_CLOSED_LIFECYCLE"):
        validate(replace(evidence, lanes=(replace(lane, target=None), *evidence.lanes[1:])))
    with pytest.raises(EvidenceError, match="CONTRADICTORY_CLOSED_LEVELS"):
        validate(replace(
            evidence, lanes=(replace(lane, stop=Decimal("100000")), *evidence.lanes[1:]),
        ))
    with pytest.raises(EvidenceError, match="INVALID_ENTRY_TERMINAL_ORDER"):
        validate(replace(
            evidence,
            lanes=(replace(lane, entry_bucket=lane.signal_end - timedelta(minutes=1)),
                   *evidence.lanes[1:]),
        ))


def test_trace_price_and_causal_membership_denials() -> None:
    evidence = fixture("S02")
    lane = evidence.lanes[0]
    assert lane.trace_available and lane.events
    forged_event = {**lane.events[0], "modeled_base": None}
    with pytest.raises(EvidenceError, match="INCOMPLETE_TRACE_PRICE"):
        validate(replace(
            evidence,
            lanes=(replace(lane, events=(forged_event, *lane.events[1:])),
                   *evidence.lanes[1:]),
        ))
    f1 = fixture("F1")
    blocked = f1.lanes[2]
    with pytest.raises(EvidenceError, match="INVALID_BLOCKED_LIFECYCLE"):
        validate(replace(
            f1,
            lanes=(*f1.lanes[:2], replace(blocked, state="CLOSED"), f1.lanes[3]),
        ))


def test_full_source_hash_not_exposed_in_app() -> None:
    from streamlit.testing.v1 import AppTest

    example = fixture("S02")
    app = AppTest.from_file(
        Path(__file__).resolve().parents[1] / "signalforge/explorer/app.py"
    ).run(timeout=90)
    assert not app.exception
    assert example.source_identity not in str(app)
