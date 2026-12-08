"""SF-335 fictional-only contract and chart-entry tests.

No original source is opened, no protected adapter is invoked.
"""
from dataclasses import replace
from decimal import Decimal

import pytest

from signalforge.explorer.fictional import (
    DECISION_ID,
    SCENARIOS,
    Event,
    EvidenceError,
    fixture,
    validate,
)


def test_four_lane_one_decision_end_to_end():
    candles, lanes = fixture()
    assert len(candles) == 7
    assert tuple(item.scenario for item in lanes) == SCENARIOS
    assert {item.decision_id for item in lanes} == {DECISION_ID}
    assert [(item.membership, item.state) for item in lanes] == [
        ("CREATED", "CLOSED"), ("CREATED", "CLOSED"),
        ("BLOCKED", "BLOCKED"), ("CREATED", "EXPIRED"),
    ]
    assert [event.action for event in lanes[0].events] == ["ENTRY", "TARGET"]
    assert [event.action for event in lanes[1].events] == ["ENTRY", "STOP"]
    assert lanes[2].events == ()
    assert [event.action for event in lanes[3].events] == ["EXPIRY"]
    assert all(item.opportunity_id != DECISION_ID for item in lanes)


def test_ambiguous_candle_has_both_stop_and_target_but_distinct_modeled_outcomes():
    candles, lanes = fixture()
    ambiguous = next(c for c in candles if c.at == "2025-11-03T10:02:00Z")
    assert ambiguous.low < lanes[0].stop < lanes[0].target < ambiguous.high
    assert lanes[0].events[-1].action == "TARGET"
    assert lanes[1].events[-1].action == "STOP"
    # This is only a scenario assumption, never evidence of tick chronology.
    assert lanes[0].explanation != lanes[1].explanation


def test_invalid_decision_join_rejected():
    candles, lanes = fixture()
    modified = (replace(lanes[0], decision_id="another-decision"),) + lanes[1:]
    with pytest.raises(EvidenceError, match="UNVERIFIED_DECISION_JOIN"):
        validate(candles, modified)


def test_duplicate_lane_rejected():
    candles, lanes = fixture()
    with pytest.raises(EvidenceError, match="MISSING_OR_DUPLICATE_SCENARIO"):
        validate(candles, lanes[:3] + (lanes[0],))


def test_oos_and_is_boundary_rows_denied_even_when_mixed():
    candles, lanes = fixture()
    for at in ["2026-07-01T00:00:00Z", "2026-10-29T12:00:00Z"]:
        with pytest.raises(EvidenceError, match="INVALID_CANDLE_CHRONOLOGY_OR_WINDOW"):
            validate(candles + (replace(candles[-1], at=at),), lanes)


def test_missing_or_invalid_candle_data_denied():
    candles, lanes = fixture()
    with pytest.raises(EvidenceError, match="INVALID_OHLCV"):
        validate(candles[:2] + (replace(candles[2], high=Decimal("1")),) + candles[3:], lanes)
    with pytest.raises(EvidenceError, match="NONFINITE_CANDLE"):
        validate(candles[:2] + (replace(candles[2], close=Decimal("NaN")),) + candles[3:], lanes)


def test_blocked_cannot_fabricate_trades():
    candles, lanes = fixture()
    modified = lanes[:2] + (replace(lanes[2], opportunity_id="fake-trade"),) + lanes[3:]
    with pytest.raises(EvidenceError, match="FABRICATED_BLOCKED_TRADE"):
        validate(candles, modified)


def test_expired_cannot_fabricate_entry_or_fill():
    candles, lanes = fixture()
    modified = lanes[:3] + (replace(lanes[3], events=(
        Event("2025-11-03T10:01:00Z", "ENTRY", Decimal("107"), "fabricated"),
        *lanes[3].events,
    )),)
    with pytest.raises(EvidenceError, match="INVALID_EXPIRY"):
        validate(candles, modified)


def test_contradictory_or_early_events_denied():
    candles, lanes = fixture()
    contradictory = replace(lanes[0], events=lanes[0].events + (
        Event("2025-11-03T10:03:00Z", "STOP", Decimal("99"), "duplicate terminal"),
    ))
    with pytest.raises(EvidenceError, match="CONTRADICTORY_TERMINAL_EVENTS"):
        validate(candles, (contradictory,) + lanes[1:])
    early = replace(lanes[0], events=(
        Event("2025-11-03T09:59:00Z", "ENTRY", Decimal("102"), "early"), *lanes[0].events[1:],
    ))
    with pytest.raises(EvidenceError, match="EVENT_OUTSIDE_WINDOW_OR_ORDER"):
        validate(candles, (early,) + lanes[1:])


def test_ui_entry_path_uses_same_fixture_and_plotly_candles():
    pytest.importorskip("plotly")
    from signalforge.explorer.app import make_figure
    candles, lanes = fixture()
    fig = make_figure(candles, lanes[0])
    assert fig.data[0].type == "candlestick"
    assert fig.data[1].type == "bar"
    assert len(fig.data[0].x) == 7
    assert any(trace.type == "scatter" for trace in fig.data)
    blocked = make_figure(candles, lanes[2])
    assert not any(trace.type == "scatter" for trace in blocked.data)


def test_no_external_input_entry_points():
    import inspect

    from signalforge.explorer import app, fictional
    assert tuple(inspect.signature(app.main).parameters) == ()
    assert tuple(inspect.signature(fictional.fixture).parameters) == ()
    assert not hasattr(app, "load_historical")
    assert not hasattr(fictional, "load_historical")
