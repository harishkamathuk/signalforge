"""SF-335 fictional-only Streamlit/Plotly opportunity explorer.

Launch with: streamlit run signalforge/explorer/app.py --server.address 127.0.0.1
Never accepts a real-data path, uploads, query parameters, or network sources.
"""
from __future__ import annotations

from typing import Any

from signalforge.explorer.fictional import (
    DECISION_END,
    DECISION_ID,
    SCENARIOS,
    SOURCE_ID,
    Candle,
    Lane,
    fixture,
)


def make_figure(candles: tuple[Candle, ...], lane: Lane) -> Any:
    """Construct a chart from *validated fictional* inputs only."""
    import plotly.graph_objects as go  # type: ignore[import-not-found]
    from plotly.subplots import make_subplots  # type: ignore[import-not-found]

    # Validate all four lane records at the source fixture boundary in main().
    figure = make_subplots(
        rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.04,
        row_heights=[0.76, 0.24],
    )
    x = [c.at for c in candles]
    figure.add_trace(go.Candlestick(
        x=x, open=[float(c.open) for c in candles],
        high=[float(c.high) for c in candles],
        low=[float(c.low) for c in candles],
        close=[float(c.close) for c in candles],
        name="Invented 1m candles", increasing_line_color="#27a69a",
        decreasing_line_color="#e57373",
    ), row=1, col=1)
    figure.add_trace(go.Bar(
        x=x, y=[float(c.volume) for c in candles],
        name="Invented volume (arbitrary units)", marker_color="#7294bc",
    ), row=2, col=1)
    for label, value, color in (
        ("Modeled entry", lane.entry, "#64b5f6"),
        ("Modeled stop", lane.stop, "#ef5350"),
        ("Modeled target", lane.target, "#66bb6a"),
    ):
        if value is not None:
            figure.add_hline(
                y=float(value), line_color=color, line_dash="dash",
                annotation_text=label + " (fictional)", row=1, col=1,
            )
    symbols = {"ENTRY": "triangle-up", "TARGET": "star", "STOP": "x",
               "INVALIDATION": "diamond", "EXPIRY": "circle"}
    for event in lane.events:
        if event.price is None:
            # Expiry is a timeline event with no traded price: annotate, do not
            # position an invented exit/fill on the price axis.
            figure.add_shape(type="line", x0=event.at, x1=event.at,
                             y0=0, y1=1, xref="x", yref="paper",
                             line={"dash": "dot", "color": "#fbc02d"})
            figure.add_annotation(x=event.at, y=0.95, xref="x", yref="paper",
                                  text=event.action + " (no fill)", showarrow=False)
            continue
        figure.add_trace(go.Scatter(
            x=[event.at], y=[float(event.price)], mode="markers+text",
            marker={"symbol": symbols[event.action], "size": 14},
            text=[event.action + " (modeled)"], textposition="top center",
            name=event.action + " — fictional modeled event",
            hovertemplate="%{text}<extra></extra>",
        ), row=1, col=1)
    figure.add_shape(type="line", x0=DECISION_END, x1=DECISION_END,
                     y0=0, y1=1, xref="x", yref="paper",
                     line={"dash": "dot", "color": "#ffd54f"})
    figure.add_annotation(x=DECISION_END, y=1.0, xref="x", yref="paper",
                          text="Actionable 5m decision (UTC)", showarrow=False)
    figure.update_layout(
        template="plotly_dark", height=660, xaxis_rangeslider_visible=False,
        margin={"item": 20, "r": 20, "t": 35, "b": 10},
        legend={"orientation": "h", "y": 1.13},
        title="Invented candle values; modeled events are NOT observed fills",
    )
    figure.update_yaxes(title_text="Fictional BTCUSD price", row=1, col=1)
    figure.update_yaxes(title_text="Arbitrary units", row=2, col=1)
    figure.update_xaxes(title_text="UTC minute start", row=2, col=1)
    return figure


def render(st: Any) -> None:
    """Real application entry path, constrained to the code-owned fictional fixture."""
    candles, lanes = fixture()  # validates whole four-lane fixture before UI
    st.set_page_config(page_title="SignalForge — Fictional Explorer",
                       layout="wide", initial_sidebar_state="expanded")
    st.title("SignalForge · Backtest Explorer")
    st.warning(
        "FICTIONAL TEST DATA ONLY · Modeled scenarios, not observed intraminute "
        "paths or executable trades."
    )
    st.caption(
        "No historical source access, indicator reconstruction, OOS queries, "
        "exports or external services."
    )
    st.sidebar.header("One verified fictional decision")
    st.sidebar.text("Decision: " + DECISION_ID)
    st.sidebar.text("Completed candle: " + DECISION_END)
    selected = st.sidebar.radio("Scenario", SCENARIOS, index=0)
    lane = next(item for item in lanes if item.scenario == selected)
    st.subheader(selected)
    col1, col2, col3 = st.columns(3)
    col1.metric("Decision membership", lane.membership)
    col2.metric("Modeled state", lane.state)
    col3.metric("Scenario opportunity ID", lane.opportunity_id or "Not created")
    st.plotly_chart(make_figure(candles, lane), use_container_width=True,
                    config={"displaylogo": False, "modeBarButtonsToRemove":
                            ["toImage", "sendDataToCloud"]})
    st.markdown("#### Why did this happen?")
    st.write(lane.explanation)
    st.caption("Indicators: unavailable — no fictional indicator snapshot is supplied.")
    st.caption("Volume: invented arbitrary units, not authenticated traded exchange volume.")
    if lane.events:
        st.markdown("#### Modeled event timeline")
        for event in lane.events:
            price = "no fill / no price" if event.price is None else str(event.price)
            st.write(event.at + " · " + event.action + " · " + price + " · " + event.reason)
    else:
        st.info("No modeled entry or exit: this actionable decision was BLOCKED.")
    st.markdown("#### All four scenarios — same completed-candle decision identity")
    st.table([
        {"scenario": item.scenario, "decision": item.decision_id,
         "membership": item.membership, "state": item.state,
         "modeled_terminal": next((e.action for e in item.events
                                   if e.action in {"STOP", "TARGET", "EXPIRY", "INVALIDATION"}),
                                  "NONE")}
        for item in lanes
    ])
    st.caption("All four scenarios share decision " + DECISION_ID +
               ". Individual opportunity IDs are NOT used to join lanes. " +
               "A blocked decision is not a trade.")
    st.caption("Source: " + SOURCE_ID +
               " · OHLC/OLHC order is hypothetical · execution_valid=false · OOS SEALED.")


def main() -> None:
    import streamlit as st  # type: ignore[import-not-found]
    render(st)


if __name__ == "__main__":
    main()
