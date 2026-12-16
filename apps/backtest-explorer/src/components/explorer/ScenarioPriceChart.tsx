import { useEffect, useRef } from "react";
import type { IChartApi, SeriesMarker, Time, UTCTimestamp } from "lightweight-charts";
import { PATH_LABEL, PROFILE_LABEL } from "@/signalforge/data";
import type { ExplorerCase, ModeledEvent, PriceLevel, ScenarioOutcome } from "@/signalforge/types";
import { PriceLevelSummary } from "./PriceLevelSummary";

// Canvas colours cannot read CSS variables, so they are fixed here to match the design tokens.
const C = {
  text: "#475569",
  grid: "#eef0f3",
  border: "#dfe3e8",
  upBody: "#ffffff",
  upLine: "#475569",
  downBody: "#64748b",
  signalUp: "#dbe6fb",
  signalDown: "#3b63c4",
  signalLine: "#3b63c4",
  trigger: "#b7791f",
  signalStop: "#8a8f98",
  entry: "#1f2937",
  stop: "#c0392b",
  target: "#2f855a",
  volume: "#cbd2db",
  volumeHi: "#94a3b8",
  blocked: "#6b7280",
} as const;

type StyleName = "Solid" | "Dashed" | "Dotted";
const isUtc = (n: number): n is UTCTimestamp => Number.isFinite(n);

const LEVEL_STYLE: Record<PriceLevel["kind"], { color: string; style: StyleName; width: 1 | 2 }> = {
  trigger: { color: C.trigger, style: "Dashed", width: 1 },
  signalStop: { color: C.signalStop, style: "Dashed", width: 1 },
  entry: { color: C.entry, style: "Solid", width: 2 },
  stop: { color: C.stop, style: "Solid", width: 2 },
  target: { color: C.target, style: "Solid", width: 2 },
  exit: { color: C.entry, style: "Dotted", width: 1 },
};

type Swatch = "solid" | "dashed" | "dotted" | "up" | "down" | "circle" | "box";
type LegendItem = readonly [label: string, color: string, swatch: Swatch];

function levelStyle(level: PriceLevel) {
  const style = LEVEL_STYLE[level.kind];
  return level.basis === "raw" && level.kind !== "trigger" && level.kind !== "signalStop"
    ? { ...style, style: "Dashed" as const }
    : style;
}

type ChartEvent = ModeledEvent & { bucketIndex: number; marker: NonNullable<ModeledEvent["marker"]> };

function hasMarker(event: ModeledEvent): event is ChartEvent {
  return event.bucketIndex !== null && event.marker !== undefined
    && (
      !["crossing", "entryFill", "exitFill"].includes(event.marker)
      || event.markerPrice !== undefined
    );
}

function chartLegend(outcome: ScenarioOutcome): LegendItem[] {
  const exitColor = outcome.tone === "positive" ? C.target : C.stop;
  const eventItems: Record<NonNullable<ModeledEvent["marker"]>, LegendItem> = {
    signal: ["Signal confirmed", C.signalLine, "box"],
    blocked: ["Blocked decision", C.blocked, "box"],
    expiry: ["Unfilled expiry", C.trigger, "box"],
    crossing: ["Crossing / base price", C.signalStop, "circle"],
    entryFill: ["Modeled entry fill", C.entry, "up"],
    exitFill: ["Modeled exit fill", exitColor, "down"],
  };
  const items: LegendItem[] = [["Signal interval candles", C.signalUp, "box"]];
  for (const level of outcome.levels) {
    const { color, style } = levelStyle(level);
    items.push([level.label, color, style === "Dotted" ? "dotted" : style === "Dashed" ? "dashed" : "solid"]);
  }
  for (const event of outcome.events) {
    if (hasMarker(event)) items.push(eventItems[event.marker]);
  }
  return [...new Map(items.map((item) => [item[0], item])).values()];
}

function LegendSwatch({ color, kind }: { color: string; kind: Swatch }) {
  if (kind === "solid") return <span className="inline-block h-0.5 w-4" style={{ background: color }} />;
  if (kind === "dashed") return <span className="inline-block w-4 border-t-2 border-dashed" style={{ borderColor: color }} />;
  if (kind === "dotted") return <span className="inline-block w-4 border-t-2 border-dotted" style={{ borderColor: color }} />;
  if (kind === "circle") return <span className="inline-block size-2 rounded-full" style={{ background: color }} />;
  if (kind === "up") return <span className="inline-block size-0 border-x-[5px] border-b-[8px] border-x-transparent" style={{ borderBottomColor: color }} />;
  if (kind === "down") return <span className="inline-block size-0 border-x-[5px] border-t-[8px] border-x-transparent" style={{ borderTopColor: color }} />;
  return <span className="inline-block size-2.5 border" style={{ background: color, borderColor: color }} />;
}

export function ScenarioPriceChart({ fcase, outcome }: { fcase: ExplorerCase; outcome: ScenarioOutcome }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let chart: IChartApi | null = null;
    let cancelled = false;

    void import("lightweight-charts").then((lc) => {
      if (cancelled) return;
      const toTime = (i: number): Time => {
        const t = fcase.candles[i]?.time;
        if (t === undefined || !isUtc(t)) throw new Error("Invalid candle time");
        return t;
      };
      chart = lc.createChart(el, {
        autoSize: true,
        layout: { background: { color: "#ffffff" }, textColor: C.text, fontSize: 11, panes: { separatorColor: C.border } },
        grid: { vertLines: { color: C.grid }, horzLines: { color: C.grid } },
        rightPriceScale: { borderColor: C.border, scaleMargins: { top: 0.08, bottom: 0.08 } },
        timeScale: { borderColor: C.border, timeVisible: true, secondsVisible: false, rightOffset: 2, lockVisibleTimeRangeOnResize: true },
        localization: { priceFormatter: (p: number) => p.toLocaleString("en-US", { maximumFractionDigits: 1 }) },
        crosshair: { mode: lc.CrosshairMode.Normal },
      });

      const d = fcase.decision;
      const inSignal = (i: number) => i >= d.signalStartIndex && i < d.signalStartIndex + 5;
      const candles = chart.addSeries(lc.CandlestickSeries, {
        upColor: C.upBody,
        downColor: C.downBody,
        borderUpColor: C.upLine,
        borderDownColor: C.downBody,
        wickUpColor: C.upLine,
        wickDownColor: C.downBody,
        priceLineVisible: false,
        lastValueVisible: false,
      });
      candles.setData(
        fcase.candles.map((c, i) => ({
          time: toTime(i),
          open: c.open,
          high: c.high,
          low: c.low,
          close: c.close,
          ...(inSignal(i)
            ? {
                color: c.close >= c.open ? C.signalUp : C.signalDown,
                borderColor: C.signalLine,
                wickColor: C.signalLine,
              }
            : {}),
        })),
      );

      const modeledPrices = new Set(outcome.levels.filter((l) => l.basis === "modeled").map((l) => l.price));
      for (const lvl of outcome.levels) {
        const st = levelStyle(lvl);
        // A raw level sharing a modeled level's price would print a colliding axis label.
        const hidden = lvl.basis === "raw" && modeledPrices.has(lvl.price);
        const line = chart.addSeries(lc.LineSeries, {
          color: st.color,
          lineWidth: st.width,
          lineStyle: lc.LineStyle[st.style],
          priceLineVisible: false,
          crosshairMarkerVisible: false,
          lastValueVisible: !hidden,
          title: hidden ? "" : lvl.label,
        });
        const pts = [];
        for (let i = lvl.fromIndex; i <= lvl.toIndex; i++) pts.push({ time: toTime(i), value: lvl.price });
        line.setData(pts);
      }

      const markers: SeriesMarker<Time>[] = [];
      for (const e of outcome.events) {
        if (!hasMarker(e)) continue;
        const time = toTime(e.bucketIndex);
        switch (e.marker) {
          case "signal":
            markers.push({ time, position: "aboveBar", shape: "square", color: C.signalLine, text: "Signal", size: 0.6 });
            break;
          case "crossing":
            if (e.markerPrice !== undefined)
              markers.push({ time, position: "atPriceMiddle", price: e.markerPrice, shape: "circle", color: C.signalStop, text: "Crossing (base)", size: 0.8 });
            break;
          case "entryFill":
            if (e.markerPrice !== undefined)
              markers.push({ time, position: "atPriceBottom", price: e.markerPrice, shape: "arrowUp", color: C.entry, text: "Entry fill" });
            break;
          case "exitFill":
            if (e.markerPrice !== undefined)
              markers.push({ time, position: "atPriceTop", price: e.markerPrice, shape: "arrowDown", color: outcome.tone === "positive" ? C.target : C.stop, text: "Exit fill" });
            break;
          case "expiry":
            markers.push({ time, position: "aboveBar", shape: "square", color: C.trigger, text: "Expired — no fill", size: 0.8 });
            break;
          case "blocked":
            markers.push({ time, position: "aboveBar", shape: "square", color: C.blocked, text: "Blocked — not created", size: 0.8 });
            break;
        }
      }
      lc.createSeriesMarkers(candles, markers.toSorted((a, b) => Number(a.time) - Number(b.time)));

      if (fcase.candles.every((c) => c.volume !== null)) {
        const vol = chart.addSeries(
          lc.HistogramSeries,
          { priceFormat: { type: "volume" }, priceLineVisible: false, lastValueVisible: false },
          1,
        );
        vol.setData(fcase.candles.flatMap((c, i) => c.volume === null ? [] :
          [{ time: toTime(i), value: c.volume, color: inSignal(i) ? C.volumeHi : C.volume }]));
        chart.panes()[1]?.setHeight(90);
      }
      chart.timeScale().fitContent();
    });

    return () => {
      cancelled = true;
      chart?.remove();
    };
  }, [fcase, outcome]);

  const { path, profile } = outcome.assumptions;
  return (
    <section aria-labelledby="chart-heading" className="overflow-hidden rounded-md border bg-card">
      <div className="flex flex-wrap items-start justify-between gap-2 px-4 pt-3">
        <div className="min-w-0">
          <h2 id="chart-heading" className="text-sm font-semibold">Price movement and modeled events</h2>
          <p className="text-xs text-muted-foreground">{fcase.evidence
            ? `Admitted traded-source UTC candles. Price unit: ${fcase.evidence.priceUnit}; volume: ${fcase.evidence.volumeUnit === "CONTRACT_COUNT" ? "contract count" : "unavailable (histogram hidden)"}. Axis values are rounded; fills and path order are modeled, not observed.`
            : "Separate illustrative candles — these did not generate the transcribed outcomes. UTC bucket placement is illustrative; volume uses invented units. Intraminute order is assumed."}</p>
        </div>
        <div className="flex shrink-0 items-center gap-1.5 text-xs">
          <span className="text-muted-foreground">Showing</span>
          <span className="rounded border bg-muted px-1.5 py-0.5 font-medium">{PATH_LABEL[path]}</span>
          <span className="rounded border bg-muted px-1.5 py-0.5 font-medium">{PROFILE_LABEL[profile]}</span>
        </div>
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 px-4 pb-2 pt-2 text-[11px] text-muted-foreground" aria-label="Chart legend">
        {chartLegend(outcome).map(([label, color, kind]) => (
          <li key={label} className="flex items-center gap-1.5">
            <LegendSwatch color={color} kind={kind} />
            {label}
          </li>
        ))}
      </ul>
      <div ref={ref} className="h-[300px] w-full sm:h-[460px]" data-testid="price-chart" />
      <PriceLevelSummary outcome={outcome} decision={fcase.decision} />
    </section>
  );
}
