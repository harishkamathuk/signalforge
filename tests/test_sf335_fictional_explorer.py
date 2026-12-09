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
    fictional_active_split_noninterference,
    fictional_oos_noninterference,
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


@pytest.mark.parametrize("case", DECISION_CASES)
def test_real_streamlit_app_all_four_lanes(case: str) -> None:
    from streamlit.testing.v1 import AppTest

    entrypoint = Path(__file__).resolve().parents[1] / "signalforge/explorer/app.py"
    app = AppTest.from_file(entrypoint).run(timeout=90)
    assert not app.exception
    assert "Fictional Backtest Explorer" in app.title[0].value
    assert len(app.radio) == 2
    app.radio[0].set_value(case).run(timeout=90)
    evidence = fixture(case)
    for path, profile in SCENARIOS:
        app.radio[1].set_value(f"{path} / {profile}").run(timeout=90)
        assert not app.exception
        selected = next(lane for lane in evidence.lanes
                        if lane.scenario == (path, profile))
        assert app.metric[0].value == selected.membership
        assert app.metric[1].value == selected.state
        expected_r = (
            "Unavailable / no fill" if selected.gross_r is None
            else str(selected.gross_r)
        )
        assert app.metric[2].value == expected_r
        assert len(app.table) == 1
        table = app.table[0].value
        assert len(table) == 4
        assert selected.reason in table["Terminal reason"].tolist()
        if selected.membership == "BLOCKED":
            assert "Verified" in table["Causal blocker"].tolist()
        if selected.state == "EXPIRED":
            value = table.loc[
                table["Scenario"] == f"{path} / {profile}", "Gross modeled R"
            ].iloc[0]
            assert value == "Unavailable / no fill"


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


def test_positive_aligned_candles_and_complete_signal_denials() -> None:
    evidence = fixture("S02")
    bar = evidence.candles[2]
    cases = (
        replace(bar, open=Decimal("0")),
        replace(bar, low=Decimal("-1")),
        replace(bar, at=bar.at + timedelta(seconds=1)),
    )
    for invalid in cases:
        modified = replace(
            evidence,
            candles=(*evidence.candles[:2], invalid, *evidence.candles[3:]),
        )
        with pytest.raises(EvidenceError):
            validate(modified)
    signal_bucket = evidence.lanes[0].signal_end - timedelta(minutes=2)
    incomplete = replace(
        evidence,
        candles=tuple(bar for bar in evidence.candles if bar.at != signal_bucket),
    )
    with pytest.raises(EvidenceError):
        validate(incomplete)


def test_blocker_id_and_causal_membership_forgery_denied() -> None:
    evidence = fixture("F1")
    blocked = evidence.lanes[2]
    assert blocked.blocking_opportunity_id is not None
    for forged in (
        replace(blocked, blocking_opportunity_id="synthetic-fake-blocker"),
        replace(blocked, membership="CREATED", opportunity_id="synthetic-fake"),
    ):
        with pytest.raises(EvidenceError, match="FORGED_CAUSAL_MEMBERSHIP"):
            validate(replace(
                evidence, lanes=(*evidence.lanes[:2], forged, evidence.lanes[3]),
            ))
    with pytest.raises(EvidenceError, match="FORGED_CAUSAL_MEMBERSHIP"):
        validate(replace(
            evidence,
            lanes=(
                *evidence.lanes[:2],
                replace(blocked, blocking_state="ARMED"),
                evidence.lanes[3],
            ),
        ))
    with pytest.raises(EvidenceError, match="MISSING_CAUSAL_ORACLE_MEMBERSHIP"):
        validate(replace(evidence, causal_memberships=()))


def test_wrong_entry_terminal_bucket_and_trace_crossing_denied() -> None:
    evidence = fixture("S02")
    original = evidence.lanes[0]
    with pytest.raises(EvidenceError, match="INVALID_TERMINAL_BUCKET"):
        validate(replace(
            evidence,
            lanes=(replace(original, terminal_bucket=IS_END), *evidence.lanes[1:]),
        ))
    assert original.trace_available and original.events
    changed_event = {
        **original.events[0],
        "to_level": Decimal("999999"),
        "modeled_base": Decimal("999999"),
        "ordering": "ASSUMED",
    }
    with pytest.raises(EvidenceError, match="TRACE_CROSSING_OUTSIDE_CANDLE"):
        validate(replace(
            evidence,
            lanes=(replace(original, events=(changed_event, *original.events[1:])),
                   *evidence.lanes[1:]),
        ))


def test_exact_split_expiry_and_censored_states_are_distinct() -> None:
    from types import SimpleNamespace

    from signalforge.explorer.fictional import _lane

    evidence = fixture("S01")
    old = evidence.lanes[1]
    split = old.signal_end + timedelta(minutes=5)
    assert old.state == "EXPIRED"
    # Boundary classification uses saved outcome semantics, no simulator.
    expired = SimpleNamespace(
        signal_interval_end=old.signal_end,
        signal_interval_start=old.signal_start,
        opportunity_id=old.opportunity_id,
        terminal_event_bucket=split,
        state="EXPIRED", reason="VALIDITY_WINDOW_END",
        entry_price=None, entry_bucket=None, exit_price=None, r=None,
        modeled_stop_price=old.stop, modeled_target_price=None,
        valid_until_boundary=split,
    )
    result = SimpleNamespace(outcomes=(expired,), trace=())
    lane = _lane(
        result, ("CREATED", old.opportunity_id), old.signal_end, split,
        old.scenario, "S01",
    )
    assert lane.state == "EXPIRED" and lane.terminal_bucket == split
    for state in ("OPEN", "ARMED"):
        entered = old.signal_end + timedelta(minutes=1) if state == "OPEN" else None
        censored = SimpleNamespace(**{
            **vars(expired),
            "state": state,
            "reason": "DATASET_END",
            "terminal_event_bucket": split + timedelta(minutes=1),
            "entry_bucket": entered,
            "entry_price": Decimal("90490.4") if entered else None,
        })
        censored_result = SimpleNamespace(outcomes=(censored,), trace=())
        output = _lane(
            censored_result, ("CREATED", old.opportunity_id), old.signal_end,
            split, old.scenario, "S01",
        )
        assert output.state == "IS_CUTOFF_" + state
        assert output.entry is output.exit is output.gross_r is None


def test_fictional_oos_change_cannot_affect_permitted_is_projection() -> None:
    assert fictional_oos_noninterference("S02")


def test_adverse_crossing_is_distinct_from_profile_adjusted_fill() -> None:
    from signalforge.explorer.app import make_figure

    evidence = fixture("S02")
    for lane in evidence.lanes[2:]:
        assert lane.scenario[1] == "ADVERSE_RAW"
        figure = make_figure(evidence, lane)
        traces = list(figure.data)
        fill_markers = [trace for trace in traces
                        if "modeled fill" in (trace.name or "")]
        if lane.entry is not None:
            assert any("ENTRY modeled fill" in trace.name for trace in fill_markers)
            assert float(lane.entry) in [
                float(trace.y[0]) for trace in fill_markers
            ]
        crossings = [trace for trace in traces if "crossing/base" in (trace.name or "")]
        if lane.trace_available:
            assert crossings
            if lane.entry is not None:
                assert any(
                    float(trace.y[0]) != float(lane.entry)
                    for trace in crossings
                )


def test_armed_stop_visible_without_invented_expiry_fill() -> None:
    from signalforge.explorer.app import make_figure

    evidence = fixture("S01")
    lane = evidence.lanes[1]
    assert lane.state == "EXPIRED"
    figure = make_figure(evidence, lane)
    assert not any(
        "modeled fill" in (trace.name or "")
        for trace in figure.data
    )
    assert any(
        shape.y0 == float(lane.stop)
        for shape in figure.layout.shapes
    )


def test_positive_modeled_levels_and_is_view_hash_are_binding() -> None:
    evidence = fixture("S02")
    lane = evidence.lanes[0]
    with pytest.raises(EvidenceError, match="INVALID_POSITIVE_MODELED_LEVEL"):
        validate(replace(
            evidence,
            lanes=(replace(lane, stop=Decimal("-1")), *evidence.lanes[1:]),
        ))
    with pytest.raises(EvidenceError, match="NONFINITE_MODELED_R"):
        validate(replace(
            evidence,
            lanes=(replace(lane, gross_r=Decimal("NaN")), *evidence.lanes[1:]),
        ))
    bar = evidence.candles[0]
    # Internally valid OHLC with a different digest must not be displayed.
    changed = replace(bar, volume=bar.volume + 1)
    with pytest.raises(EvidenceError, match="CHANGED_IS_PROJECTION_IDENTITY"):
        validate(replace(evidence, candles=(changed, *evidence.candles[1:])))


def test_open_at_split_fictional_oos_noninterference() -> None:
    """Opposite post-split modeled outcomes, but identical permitted IS view."""
    proof = fictional_active_split_noninterference()
    assert proof == {
        "post_split_outcomes_differ": True,
        "permitted_is_views_identical": True,
        "at_split_state": "IS_CUTOFF_OPEN",
        "presentation_id_stable": True,
        "null_terminal_economics": True,
    }


def test_armed_overlay_ends_at_entry_minute_bucket() -> None:
    from signalforge.explorer.app import armed_overlay_end, make_figure

    example = fixture("S02")
    lane = example.lanes[0]
    assert lane.entry_bucket == lane.signal_end
    figure = make_figure(example, lane)
    # An immediate modeled entry has zero whole-minute ARMED duration.
    assert not any(
        shape.line.dash == "dot"
        and shape.y0 in (float(lane.raw_trigger), float(lane.stop))
        for shape in figure.layout.shapes
    )
    later = lane.signal_end + timedelta(minutes=2)
    terminal = lane.signal_end + timedelta(minutes=5)
    # This separate fictional boundary check does not alter the saved lane.
    # If a setup enters later, ARMED cannot extend into the OPEN period.
    assert armed_overlay_end(
        later, terminal, terminal, terminal,
    ) == later
    assert armed_overlay_end(
        None, terminal, terminal, terminal,
    ) == terminal
