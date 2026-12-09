"""Local SF-335 fictional-only Streamlit explorer; no private-data reader."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from signalforge.explorer.fictional import (
    DECISION_CASES,
    SCENARIOS,
    Example,
    Lane,
    fixture,
    validate,
)


def armed_overlay_end(
    signal_end: Any,
    entry_bucket: Any,
    terminal_bucket_end: Any,
    valid_until: Any,
    last_candle_end: Any,
) -> Any:
    """Return exclusive ARMED boundary; minute bucket is not an exact tick."""
    return min(
        entry_bucket or terminal_bucket_end or valid_until or last_candle_end,
        last_candle_end,
    )


def make_figure(example: Example, lane: Lane) -> Any:
    """Plot synthetic OHLCV and clearly separate modeled events."""
    import plotly.graph_objects as go  # type: ignore[import-untyped]
    from plotly.subplots import make_subplots  # type: ignore[import-untyped]

    validate(example)
    figure = make_subplots(
        rows=2, cols=1, shared_xaxes=True,
        vertical_spacing=0.04, row_heights=[0.78, 0.22],
    )
    candles = example.candles
    x = [bar.at for bar in candles]
    figure.add_trace(go.Candlestick(
        x=x,
        open=[float(bar.open) for bar in candles],
        high=[float(bar.high) for bar in candles],
        low=[float(bar.low) for bar in candles],
        close=[float(bar.close) for bar in candles],
        name="Synthetic observed-format candles",
    ), row=1, col=1)
    figure.add_trace(go.Bar(
        x=x, y=[bar.volume for bar in candles],
        name="Invented volume (arbitrary units)",
    ), row=2, col=1)
    last_candle_end = x[-1] + timedelta(minutes=1)
    if lane.signal_start is not None:
        figure.add_vrect(
            x0=lane.signal_start, x1=lane.signal_end,
            fillcolor="lightblue", opacity=0.10,
            line_width=0, row=1, col=1,
        )
    # The pending trigger and signal-owned stop exist while ARMED, including
    # pre-entry invalidation/expiry. An unfilled state has NO modeled fill.
    # Terminal event buckets are one-minute STARTS, not event instants.
    # Extend modeled level visibility through the event's minute bucket,
    # except exact validity-boundary expiry where no event candle exists.
    bucket_end = (
        lane.terminal_bucket + timedelta(minutes=1)
        if lane.terminal_bucket is not None
        and lane.terminal_bucket < last_candle_end
        and lane.reason != "VALIDITY_WINDOW_END"
        else lane.terminal_bucket
    )
    # ARMED ceases at the modeled entry *minute bucket*. We cannot
    # infer an intraminute crossing instant from completed one-minute bars.
    armed_end = armed_overlay_end(
        lane.signal_end, lane.entry_bucket, bucket_end,
        lane.valid_until, last_candle_end,
    )
    for name, value, color in (
        ("Raw trigger while ARMED", lane.raw_trigger, "orange"),
        ("Signal stop while ARMED", lane.stop, "tomato"),
    ):
        if value is not None and armed_end > lane.signal_end:
            figure.add_shape(
                type="line", x0=lane.signal_end, x1=armed_end,
                y0=float(value), y1=float(value),
                line={"dash": "dot", "color": color}, row=1, col=1,
            )
            figure.add_annotation(
                x=armed_end, y=float(value), text=name,
                showarrow=False, row=1, col=1,
            )
    # Position levels start only with the modeled entry and cease on exit.
    if lane.entry is not None and lane.entry_bucket is not None:
        end = min(bucket_end or last_candle_end, last_candle_end)
        for label, level, color in (
            ("Modeled entry", lane.entry, "deepskyblue"),
            ("Modeled stop", lane.stop, "tomato"),
            ("Modeled target", lane.target, "limegreen"),
        ):
            if level is not None:
                figure.add_shape(
                    type="line", x0=lane.entry_bucket, x1=end,
                    y0=float(level), y1=float(level),
                    line={"color": color, "dash": "dash"}, row=1, col=1,
                )
                figure.add_annotation(
                    x=end, y=float(level),
                    text=label, showarrow=False, row=1, col=1,
                )
    if lane.trace_available:
        for event in lane.events:
            action = str(event["action"])
            bucket = event["bucket_start"]
            # Trace to_level and modeled_base are the assumed/observed
            # crossing reference, NOT the profile-adjusted modeled fill.
            figure.add_trace(go.Scatter(
                x=[bucket], y=[float(event["modeled_base"])],
                mode="markers", marker={"symbol": "circle-open", "size": 11},
                name=action + " crossing/base · " + str(event["ordering"]),
                hovertemplate=(
                    action + " crossing/base %{y}<br>1m bucket: %{x}"
                    + "<br>Ordering: " + str(event["ordering"])
                    + "<br>NOT modeled execution fill<extra></extra>"
                ),
            ), row=1, col=1)
    for name, bucket, value, color in (
        ("ENTRY modeled fill", lane.entry_bucket, lane.entry, "deepskyblue"),
        ("EXIT modeled fill", lane.terminal_bucket, lane.exit, "magenta"),
    ):
        if bucket is not None and value is not None:
            figure.add_trace(go.Scatter(
                x=[bucket], y=[float(value)], mode="markers",
                marker={"symbol": "diamond", "size": 13, "color": color},
                name=name + " (RAW profile adjusted)",
                hovertemplate=(
                    name + " %{y}<br>1m event bucket: %{x}"
                    + "<br>Modeled, not observed fill<extra></extra>"
                ),
            ), row=1, col=1)
    figure.add_shape(
        type="line", x0=lane.signal_end, x1=lane.signal_end,
        y0=0, y1=1, xref="x", yref="paper",
        line={"dash": "dot", "color": "gold"},
    )
    figure.update_layout(
        template="plotly_dark", height=660,
        xaxis_rangeslider_visible=False,
        margin={"l": 35, "r": 40, "t": 35, "b": 30},
        title="Fictional OHLCV · scenario-modeled paths and fills (not observed)",
        legend={"orientation": "h", "y": 1.14},
    )
    figure.update_yaxes(title_text="Fictional BTCUSD price", row=1, col=1)
    figure.update_yaxes(title_text="Arbitrary volume units", row=2, col=1)
    figure.update_xaxes(title_text="UTC one-minute bucket start", row=2, col=1)
    return figure


def _price(value: object) -> str:
    """Display true null as unavailable, never as zero economics."""
    return "Unavailable / no fill" if value is None else str(value)


def render(st: Any) -> None:
    """Run the real loopback-only user experience from code-owned fictional input."""
    st.set_page_config(
        page_title="SignalForge — Fictional Explorer", layout="wide",
    )
    st.title("SignalForge · Fictional Backtest Explorer")
    st.warning("FICTIONAL DATA ONLY · no observed tick ordering or real fills")
    st.caption("No historical access, historical replay, OOS, indicators or exports.")
    case = st.sidebar.radio("Existing test case", DECISION_CASES, index=0)
    example = fixture(case)
    st.sidebar.caption("Verified synthetic decision: " + example.decision_id)
    choices = [f"{path} / {profile}" for path, profile in SCENARIOS]
    selected = st.sidebar.radio("Path / RAW assumptions", choices, index=0)
    lane = example.lanes[choices.index(selected)]
    first, second, third = st.columns(3)
    first.metric("Actionable membership", lane.membership)
    second.metric("Modeled state", lane.state)
    third.metric("Gross modeled R", _price(lane.gross_r))
    st.plotly_chart(
        make_figure(example, lane),
        width="stretch",
        config={
            "displaylogo": False,
            "modeBarButtonsToRemove": ["toImage", "sendDataToCloud"],
        },
    )
    st.subheader("Why this scenario differs")
    st.write("Reason:", lane.reason)
    st.write("Lifecycle boundary:", lane.terminal_bucket or "IS cutoff / not terminal")
    st.write("Raw strategy trigger:", _price(lane.raw_trigger))
    st.write(
        "Modeled entry:", _price(lane.entry),
        "· Signal stop:", _price(lane.stop),
        "· Target:", _price(lane.target),
        "· Modeled exit:", _price(lane.exit),
    )
    st.write("Lane-local opportunity:", "Created" if lane.opportunity_id else "Not created")
    if lane.membership == "BLOCKED":
        st.write(
            "Blocked by prior opportunity:", "Verified prior active setup",
            "· state at decision:", lane.blocking_state,
        )
    if not lane.trace_available:
        st.info("Event trace attribution unavailable for this selected opportunity.")
    else:
        st.caption("Events identify modeled minute buckets, not intraminute timestamps.")
        for event in lane.events:
            st.write(
                event["bucket_start"], event["action"],
                "modeled", event["ordering"],
            )
    st.caption("Indicators unavailable; none have been reconstructed.")
    st.subheader("Same verified fictional decision — four independent lanes")
    st.table([
        {
            "Scenario": f"{item.scenario[0]} / {item.scenario[1]}",
            "Membership": item.membership,
            "State": item.state,
            "Terminal reason": item.reason,
            "Gross modeled R": _price(item.gross_r),
            "Opportunity": "Created" if item.opportunity_id else "—",
            "Causal blocker": "Verified" if item.blocking_opportunity_id else "—",
        }
        for item in example.lanes
    ])
    st.caption("Synthetic source verified in-process; full-window identity not displayed.")
    st.caption("Fictional strategy configuration verified in-process.")
    st.caption("execution_valid=false · OOS SEALED · No historical qualification")


def main() -> None:
    import streamlit as st

    render(st)


if __name__ == "__main__":
    main()
