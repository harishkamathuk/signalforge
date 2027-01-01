import { useEffect, useMemo, useRef, useState } from 'react';
import { Check, Crosshair, GitCompareArrows, Maximize2, Minus, Plus, RotateCcw } from 'lucide-react';
import type { IChartApi, SeriesMarker, UTCTimestamp } from 'lightweight-charts';
import { Button } from '@/components/ui/button';
import { loadChartLibrary } from '../explorer/loadChartLibrary';
import { toneBar, toneText } from '../explorer/tone';
import { laneLabel, paths, profiles } from '@/research/connected-contract';
import type { Chart, ChartView, Lane, PriceField, RField } from '@/research/chart-contract';
import {
  buildStrategyLifecycleAnnotations,
  deriveStrategyCandles,
  type DerivedStrategyCandle,
  type StrategyTimeframeResult,
  type StudyProvenance,
} from '@/research/strategy-candles';
import { StrategyCoverageNotices } from './StrategyCoverageNotices';
import { cn } from '@/lib/utils';
import notice from '../../../licenses/lightweight-charts-NOTICE.txt?raw';

const choices = profiles.flatMap(profile => paths.map(path => ({ profile, path })));
const fields = [
  ['entry_price', 'Entry', '#93c5fd'], ['modeled_stop_price', 'Stop', '#fb7185'],
  ['modeled_target_price', 'Target', '#34d399'], ['exit_price', 'Exit', '#fbbf24'],
] as const;

type Tone = 'positive' | 'negative' | 'pending' | 'neutral';

function utc(seconds: number): seconds is UTCTimestamp {
  return Number.isSafeInteger(seconds);
}

function buildPriceValidator(view: ChartView) {
  const seen = new Map<number, string>();
  function price(text: string) {
    const [whole = '', fraction = ''] = text.split('.');
    const normalized = whole.replace(/^0+(?=\d)/, '') + '.' + fraction.replace(/0+$/, '');
    const n = Number(text);
    if (!Number.isFinite(n) || n <= 0 || (seen.has(n) && seen.get(n) !== normalized)) {
      throw new Error('UNREPRESENTABLE_PRICE');
    }
    seen.set(n, normalized);
    return n;
  }
  for (const { profile, path } of choices) {
    const lane = view.lanes[profile][path];
    if (lane.membership === 'CREATED') for (const [key] of fields) {
      const field = lane[key];
      if (field.status === 'SAVED') price(field.value);
    }
  }
  return price;
}

// Check every lane together, so switching lanes cannot hide a precision collision.
export function coordinates(view: ChartView) {
  const price = buildPriceValidator(view);
  return view.candles.map(c => {
    const time = Date.parse(c.bucket_start) / 1000;
    if (!utc(time)) throw new Error('INVALID_BUCKET');
    return { time, open: price(c.open), high: price(c.high), low: price(c.low), close: price(c.close), volume: c.volume };
  });
}

// Anchors completed 5m strategy candles at interval_start (open-labelled) while
// applying the exact same precision-collision guard across all lanes and bars.
export function strategyCoordinates(view: ChartView, candles: ReadonlyArray<DerivedStrategyCandle>) {
  const price = buildPriceValidator(view);
  return candles.map(c => {
    const time = Date.parse(c.interval_start) / 1000;
    if (!utc(time)) throw new Error('INVALID_BUCKET');
    return { time, open: price(c.open), high: price(c.high), low: price(c.low), close: price(c.close), volume: c.volume };
  });
}

function describe(field: PriceField | RField) {
  return field.status === 'SAVED' ? field.value : field.status + ' / ' + field.reason_code;
}

function describeLaneRBadge(lane: Lane): string {
  if (lane.membership === 'BLOCKED') return 'No fill';
  const r = lane.r;
  if (r.status === 'SAVED') return `${r.value}R`;
  if (r.status === 'NOT_APPLICABLE') return 'No fill';
  if (r.status === 'WITHHELD') {
    return r.reason_code === 'BOUNDARY_CENSORED' ? 'R censored' : 'R withheld';
  }
  return 'R unavailable';
}

function laneTone(lane: Lane): Tone {
  if (lane.membership === 'BLOCKED') return 'neutral';
  if (lane.state === 'EXPIRED') return 'pending';
  return lane.reason === 'TARGET' ? 'positive' : 'negative';
}

function laneHeadline(lane: Lane): string {
  if (lane.membership === 'BLOCKED') return 'BLOCKED · ' + lane.blocking_state;
  return lane.state === 'CLOSED' ? lane.reason : 'EXPIRED · ' + lane.reason;
}

function bucketDurationMinutes(lane: Lane): number | null {
  if (lane.membership !== 'CREATED' || lane.state !== 'CLOSED' || !lane.entry_bucket || !lane.exit_bucket) {
    return null;
  }
  const diff = Math.round((Date.parse(lane.exit_bucket) - Date.parse(lane.entry_bucket)) / 60_000);
  return Number.isFinite(diff) && diff >= 0 ? diff : null;
}

function hasLaneDisagreement(view: ChartView): boolean {
  const outcomes = new Set(
    choices.map(({ profile, path }) => {
      const lane = view.lanes[profile][path];
      return lane.membership === 'BLOCKED' ? 'BLOCKED' : lane.state + ':' + lane.reason;
    }),
  );
  return outcomes.size > 1;
}

function ConnectedTimeline({ view, lane }: { view: ChartView; lane: Lane }) {
  type Step = { title: string; bucket: string; detail: string; dot: string };
  const steps: Step[] = [
    {
      title: 'Signal interval',
      bucket: `${view.decision.signal_interval_start} – ${view.decision.signal_interval_end}`,
      detail: '5-minute IS decision boundary',
      dot: 'bg-signal',
    },
  ];
  if (lane.membership === 'BLOCKED') {
    steps.push({
      title: 'Blocked',
      bucket: view.decision.signal_interval_end,
      detail: `${lane.reason} · ${lane.blocking_state}`,
      dot: 'bg-neutral-state',
    });
  } else {
    if (lane.entry_bucket) {
      steps.push({
        title: 'Modeled entry',
        bucket: lane.entry_bucket,
        detail: `Entry ${describe(lane.entry_price)}`,
        dot: 'bg-foreground',
      });
    }
    steps.push({
      title: lane.state === 'EXPIRED' ? 'Expired' : 'Modeled exit',
      bucket: lane.exit_bucket ?? lane.terminal_event_bucket,
      detail: `${lane.state} · ${lane.reason}`,
      dot: lane.state === 'EXPIRED' ? 'bg-pending' : lane.reason === 'TARGET' ? 'bg-positive' : 'bg-negative',
    });
  }
  const lifecycleLabel = lane.membership === 'BLOCKED'
    ? 'SIGNAL → BLOCKED'
    : lane.entry_bucket
      ? `SIGNAL → CREATED → OPEN → ${lane.state}`
      : `SIGNAL → CREATED → ${lane.state}`;
  return <section aria-label="Decision timeline" className="rounded-md border bg-card">
    <div className="flex flex-wrap items-baseline justify-between gap-2 border-b px-4 py-2.5">
      <h4 className="text-xs font-semibold">Decision timeline</h4>
      <span className="font-mono text-[11px] text-muted-foreground">{lifecycleLabel}</span>
    </div>
    <ol className="grid gap-0 sm:grid-flow-col sm:auto-cols-fr">
      {steps.map((step, i) => (
        <li key={`${step.title}-${i}`} className="relative min-w-0 border-b px-4 py-3 sm:border-b-0 sm:border-r sm:last:border-r-0">
          <div className="flex items-center gap-2">
            <span className={cn('size-2 shrink-0 rounded-full', step.dot)} aria-hidden />
            <span className="text-xs font-medium">{step.title}</span>
          </div>
          <div className="mt-1 break-all font-mono text-[10px] text-muted-foreground">{step.bucket}</div>
          <p className="mt-1 text-[11px] leading-snug text-muted-foreground">{step.detail}</p>
        </li>
      ))}
    </ol>
    {lane.membership === 'CREATED' && (
      <dl aria-label="Validity boundaries" className="flex flex-wrap gap-x-6 gap-y-1 border-t bg-secondary/20 px-4 py-2 text-[10px] text-muted-foreground">
        <div className="flex items-center gap-1.5">
          <dt className="font-medium text-foreground">Valid until boundary:</dt>
          <dd className="font-mono">{lane.valid_until_boundary}</dd>
        </div>
        <div className="flex items-center gap-1.5">
          <dt className="font-medium text-foreground">Strategy cutoff boundary:</dt>
          <dd className="font-mono">{lane.strategy_cutoff_boundary ?? 'None'}</dd>
        </div>
      </dl>
    )}
    <p className="border-t px-4 py-2 text-[10px] text-muted-foreground">
      Events are assigned to one-minute buckets. Ordering within a minute is a modeling assumption, not an observed timestamp.
    </p>
  </section>;
}

function ConnectedScenarioGrid({
  view, selected, onSelect,
}: {
  view: ChartView; selected: number; onSelect: (index: number) => void;
}) {
  const disagree = hasLaneDisagreement(view);
  return <section aria-label="Four-scenario comparison" className="mt-4">
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
      <h4 className="text-xs font-semibold">Execution scenario comparison</h4>
      {disagree && (
        <span className="flex items-center gap-1.5 text-[10px] text-pending">
          <GitCompareArrows className="size-3.5" />Scenario disagreement
        </span>
      )}
    </div>
    <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
      {choices.map((item, i) => {
        const lane = view.lanes[item.profile][item.path];
        const active = i === selected;
        const tone = laneTone(lane);
        const durationMin = bucketDurationMinutes(lane);
        return (
          <Button
            key={laneLabel(item)}
            variant="ghost"
            aria-label={laneLabel(item)}
            aria-pressed={active}
            onClick={() => onSelect(i)}
            className={cn(
              'scenario-option h-auto min-w-0 flex-col items-stretch gap-0 whitespace-normal rounded border bg-card p-3 text-left font-normal',
              active ? 'border-primary/60 bg-primary/5' : 'hover:border-muted-foreground/40',
            )}
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-medium">{laneLabel(item)}</span>
              {active ? (
                <Check className="size-3.5 text-primary" />
              ) : (
                <span className="text-[9px] text-muted-foreground">
                  {item.path === 'BTC_OHLC_PATH_V1' ? 'O → H → L → C' : 'O → L → H → C'}
                </span>
              )}
            </div>
            <div className="mt-2 flex items-start justify-between gap-3">
              <span className={cn('text-xs font-medium', toneText[tone])}>{laneHeadline(lane)}</span>
              <span className="shrink-0 font-mono text-[10px] text-muted-foreground">
                {describeLaneRBadge(lane)}
              </span>
            </div>
            {lane.membership === 'CREATED' ? (
              <p className="mt-2 border-t pt-1.5 font-mono text-[10px] text-muted-foreground">
                Entry: {describe(lane.entry_price)} · Exit: {describe(lane.exit_price)}
              </p>
            ) : (
              <p className="mt-2 border-t pt-1.5 text-[10px] text-muted-foreground">
                {lane.reason} · {lane.blocking_state}
              </p>
            )}
            <div
              className="mt-2 border-t pt-1.5 text-[9px] text-muted-foreground"
              title="Elapsed one-minute buckets, not an exact intraminute timestamp"
            >
              Duration: {lane.membership === 'BLOCKED' || lane.state === 'EXPIRED'
                ? 'Not applicable · no modeled fill'
                : durationMin !== null
                  ? `~${durationMin} min · modeled buckets`
                  : 'Unavailable · bucket duration not determinable'}
            </div>
          </Button>
        );
      })}
    </div>
    <p className="mt-2 text-[10px] leading-relaxed text-muted-foreground">
      Alternative modeled outcomes of one decision, not four independent historical trades. Modeled R is gross (before costs), scenario-conditioned, and does not establish execution validity.
    </p>
  </section>;
}

function ModeledLane({ lane }: { lane: Lane }) {
  if (lane.membership === 'BLOCKED') return <p className="py-3 text-xs">BLOCKED · {lane.reason} · {lane.blocking_state}</p>;
  return <div className="py-3 text-sm">
    <p className="font-semibold">Modeled · {lane.state} · {lane.reason}</p>
    <dl className="my-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {fields.map(([key, label, color]) => <div key={key} className="rounded border bg-background p-3">
        <dt className="text-xs" style={{ color }}>Modeled {label}</dt>
        <dd className="mt-1 break-all font-mono text-xs">{describe(lane[key])}</dd>
      </div>)}
    </dl>
    <p className="text-xs">
      Gross modeled R · {describe(lane.r)}
    </p>
    <p className="mt-0.5 text-[11px] text-muted-foreground">
      Before costs · scenario-conditioned · execution validity not established.
    </p>
    <p className="mt-1 break-words text-xs text-muted-foreground">
      {lane.entry_bucket && <>Entry bucket {lane.entry_bucket} · </>}
      {lane.exit_bucket ? 'Exit' : 'Expiry'} bucket {lane.terminal_event_bucket} · Valid until {lane.valid_until_boundary}
      {lane.strategy_cutoff_boundary && <> · Cutoff {lane.strategy_cutoff_boundary}</>}
    </p>
  </div>;
}

type VisibleUtcRange = { contextKey: string; from: number; to: number };

function CandlePanel({
  view,
  lane,
  label,
  timeframe,
  strategy,
  rangeContextKey,
  visibleRangeRef,
  onTimeframe,
}: {
  view: ChartView;
  lane: Lane;
  label: string;
  timeframe: '5m' | '1m';
  strategy: StrategyTimeframeResult;
  rangeContextKey: string;
  visibleRangeRef: { current: VisibleUtcRange | null };
  onTimeframe: (next: '5m' | '1m') => void;
}) {
  const element = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [failed, setFailed] = useState(false);
  const [crosshair, setCrosshair] = useState(true);
  const crosshairRef = useRef(true);
  const isStrategyView = timeframe === '5m' && strategy.status === 'AVAILABLE';
  const [index, setIndex] = useState(() => (isStrategyView ? strategy.candles.findIndex(c => c.is_signal_candle) : 0));
  const safeIndex = isStrategyView
    ? Math.min(Math.max(0, index), Math.max(0, strategy.candles.length - 1))
    : Math.min(Math.max(0, index), Math.max(0, view.candles.length - 1));
  const strategyCandle = isStrategyView ? strategy.candles[safeIndex] : undefined;
  const candle = !isStrategyView ? view.candles[safeIndex] : undefined;
  const hasVolume = isStrategyView
    ? view.units.volume_unit !== 'UNAVAILABLE' && strategy.candles.every(c => c.volume !== null)
    : view.units.volume_unit !== 'UNAVAILABLE' && view.candles.every(c => c.volume !== null);
  const annotations = useMemo(
    () => (isStrategyView ? buildStrategyLifecycleAnnotations(view, lane, strategy) : null),
    [isStrategyView, view, lane, strategy],
  );

  useEffect(() => {
    const container = element.current;
    if (!container) return;
    let disposed = false;
    let chart: IChartApi | undefined;
    loadChartLibrary().then(lc => {
      if (disposed) return;
      const data = isStrategyView
        ? strategyCoordinates(view, strategy.candles)
        : coordinates(view);
      chart = lc.createChart(container, {
        autoSize: true, layout: { background: { color: '#111827' }, textColor: '#cbd5e1' },
        rightPriceScale: { mode: lc.PriceScaleMode.Normal },
        timeScale: { timeVisible: true, secondsVisible: false },
        localization: { priceFormatter: (n: number) => String(n) },
        grid: { vertLines: { color: '#1e293b' }, horzLines: { color: '#1e293b' } },
        crosshair: {
          mode: lc.CrosshairMode.Normal,
          vertLine: { visible: crosshairRef.current, labelVisible: crosshairRef.current },
          horzLine: { visible: crosshairRef.current, labelVisible: crosshairRef.current },
        },
      });
      chartRef.current = chart;
      const series = chart.addSeries(lc.CandlestickSeries, { priceLineVisible: false, lastValueVisible: false });
      series.setData(data.map(({ time, open, high, low, close }) => ({ time, open, high, low, close })));
      if (hasVolume && lc.HistogramSeries) {
        const volumeSeries = chart.addSeries(lc.HistogramSeries, {
          priceFormat: { type: 'volume' }, priceLineVisible: false, lastValueVisible: false,
        }, 1);
        volumeSeries.setData(data.map(d => ({
          time: d.time,
          value: d.volume ?? 0,
          color: d.close >= d.open ? 'rgba(52, 211, 153, 0.35)' : 'rgba(251, 113, 133, 0.35)',
        })));
        chart.panes?.()[1]?.setHeight(64);
      }
      // Mark saved buckets only. On the 5m strategy view, annotate events on
      // their containing completed 5m candle with exact 1m UTC timestamps;
      // events in omitted incomplete intervals are surfaced in the chart
      // lifecycle callout rather than snapped backward onto earlier bars.
      const markers: SeriesMarker<UTCTimestamp>[] = [];
      function mark(bucket: string, text: string, color: string) {
        const time = Date.parse(bucket) / 1000;
        if (utc(time)) markers.push({ time, text, color, position: 'aboveBar', shape: 'square', size: 0.6 });
      }
      if (isStrategyView && annotations) {
        for (const m of annotations.markers) {
          if (utc(m.time)) {
            markers.push({ time: m.time, text: m.text, color: m.color, position: m.position, shape: 'square', size: 0.6 });
          }
        }
      } else {
        mark(view.decision.signal_interval_end, lane.membership === 'BLOCKED' ? 'Blocked' : 'Decision', '#cbd5e1');
        if (lane.membership === 'CREATED') {
          if (lane.entry_bucket) mark(lane.entry_bucket, 'Modeled entry', '#93c5fd');
          mark(lane.terminal_event_bucket, lane.state === 'EXPIRED' ? 'Expired' : 'Modeled exit', '#fbbf24');
        }
      }
      if (lane.membership === 'CREATED') {
        for (const [key, fieldLabel, color] of fields) {
          const field = lane[key];
          if (field.status !== 'SAVED') continue;
          series.createPriceLine({ price: Number(field.value), color, lineStyle: lc.LineStyle.Dashed,
            axisLabelVisible: false, title: 'Modeled ' + fieldLabel });
        }
      }
      lc.createSeriesMarkers(series, markers);
      chart.subscribeCrosshairMove(event => {
        if (disposed || !event.time) return;
        const i = data.findIndex(c => c.time === event.time);
        if (i >= 0) setIndex(i);
      });
      // Preserve visible UTC time-range intent across 5m <-> 1m mode switches
      // where representable; consume/clear immediately so mismatched contexts
      // cannot resurrect a stale range on A -> B -> A navigation.
      const savedRange = visibleRangeRef.current;
      visibleRangeRef.current = null;
      const firstTime = data[0]?.time;
      const lastTime = data[data.length - 1]?.time;
      let rangeApplied = false;
      if (
        savedRange &&
        savedRange.contextKey === rangeContextKey &&
        data.length >= 2 &&
        firstTime !== undefined &&
        lastTime !== undefined
      ) {
        const clampedFrom = Math.max(savedRange.from, firstTime);
        const clampedTo = Math.min(savedRange.to, lastTime);
        if (clampedFrom < clampedTo && utc(clampedFrom) && utc(clampedTo)) {
          try {
            chart.timeScale().setVisibleRange?.({ from: clampedFrom, to: clampedTo });
            rangeApplied = true;
          } catch {
            rangeApplied = false;
          }
        }
      }
      if (!rangeApplied) {
        chart.timeScale().fitContent();
      }
    }).catch(() => {
      if (!disposed) {
        if (chartRef.current === chart) chartRef.current = null;
        chart?.remove();
        chart = undefined;
        setFailed(true);
      }
    });
    return () => {
      disposed = true;
      if (chartRef.current === chart) chartRef.current = null;
      chart?.remove();
    };
  }, [view, lane, hasVolume, isStrategyView, strategy, annotations, rangeContextKey, visibleRangeRef]);

  useEffect(() => {
    crosshairRef.current = crosshair;
    try {
      chartRef.current?.applyOptions({
        crosshair: {
          vertLine: { visible: crosshair, labelVisible: crosshair },
          horzLine: { visible: crosshair, labelVisible: crosshair },
        },
      });
    } catch {
      setFailed(true);
    }
  }, [crosshair]);

  const zoom = (factor: number) => {
    const chart = chartRef.current;
    const range = chart?.timeScale().getVisibleLogicalRange();
    if (!chart || !range) return;
    const middle = (range.from + range.to) / 2;
    const half = (range.to - range.from) * factor / 2;
    chart.timeScale().setVisibleLogicalRange({ from: middle - half, to: middle + half });
  };

  const switchTimeframe = (next: '5m' | '1m') => {
    if (next === timeframe) return;
    // Always clear any prior saved range before capturing so a null, invalid,
    // or throwing capture falls back cleanly to fitContent() instead of
    // restoring a stale viewport.
    visibleRangeRef.current = null;
    try {
      const currentRange = chartRef.current?.timeScale().getVisibleRange?.();
      if (
        currentRange &&
        typeof currentRange.from === 'number' &&
        typeof currentRange.to === 'number' &&
        currentRange.from < currentRange.to
      ) {
        visibleRangeRef.current = {
          contextKey: rangeContextKey,
          from: currentRange.from,
          to: currentRange.to,
        };
      }
    } catch {
      visibleRangeRef.current = null;
    }
    onTimeframe(next);
  };

  const resetView = () => {
    visibleRangeRef.current = null;
    chartRef.current?.timeScale().fitContent();
  };

  return <div className="rounded border bg-card">
    <div className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-2.5">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-semibold">
          {isStrategyView ? 'Derived 5m strategy candles' : 'Observed 1m candles'}
        </span>
        <span className="border-l pl-2 font-mono text-[10px] text-muted-foreground">{view.units.price_unit} · {view.units.price_basis}</span>
        <span className="rounded bg-secondary px-1.5 py-0.5 text-[10px] text-muted-foreground">{label}</span>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Chart timeframe" className="flex items-center rounded border bg-background p-0.5">
          <Button
            variant={timeframe === '5m' ? 'secondary' : 'ghost'}
            size="sm"
            className="h-6 px-2 text-[10px]"
            aria-pressed={timeframe === '5m'}
            disabled={strategy.status !== 'AVAILABLE'}
            onClick={() => switchTimeframe('5m')}
          >
            5m Strategy
          </Button>
          <Button
            variant={timeframe === '1m' ? 'secondary' : 'ghost'}
            size="sm"
            className="h-6 px-2 text-[10px]"
            aria-pressed={timeframe === '1m'}
            onClick={() => switchTimeframe('1m')}
          >
            1m Execution
          </Button>
        </div>
        {!failed && (
          <div className="flex items-center gap-0.5">
            <Button variant="ghost" size="icon" className="size-7 text-muted-foreground" title="Zoom in" aria-label="Zoom in" onClick={() => zoom(0.75)}><Plus className="size-3.5" /></Button>
            <Button variant="ghost" size="icon" className="size-7 text-muted-foreground" title="Zoom out" aria-label="Zoom out" onClick={() => zoom(1.3)}><Minus className="size-3.5" /></Button>
            <Button variant="ghost" size="icon" className="size-7 text-muted-foreground" title="Reset chart" aria-label="Reset chart" onClick={resetView}><RotateCcw className="size-3.5" /></Button>
            <Button variant="ghost" size="icon" className="size-7 text-muted-foreground" title="Fit all candles" aria-label="Fit all candles" onClick={resetView}><Maximize2 className="size-3.5" /></Button>
            <Button variant={crosshair ? 'secondary' : 'ghost'} size="icon" className="size-7" aria-label="Toggle crosshair" title="Toggle crosshair" aria-pressed={crosshair} onClick={() => setCrosshair(!crosshair)}><Crosshair className="size-3.5" /></Button>
          </div>
        )}
      </div>
    </div>
    {failed ? (
      <p role="alert" className="px-4 py-4 text-sm text-negative">Chart unavailable. Exact prices could not be displayed safely.</p>
    ) : (
      <>
        <p className="px-4 pt-2 text-[11px] text-muted-foreground">
          {isStrategyView
            ? `Derived 5-minute strategy candles (open-labelled; signal candle plus completed retrospective lifecycle) · UTC · ${view.units.price_unit} · ${view.units.price_basis} · Linear scale · Dashed lines are modeled levels${hasVolume ? ` · Volume pane (${view.units.volume_unit})` : ' · Volume UNAVAILABLE'}`
            : `Observed 1-minute candles · UTC · ${view.units.price_unit} · ${view.units.price_basis} · Linear scale · Dashed lines are modeled levels${hasVolume ? ` · Volume pane (${view.units.volume_unit})` : ' · Volume UNAVAILABLE'}`}
        </p>
        <StrategyCoverageNotices
          view={view}
          strategy={strategy}
          isStrategyView={isStrategyView}
          annotations={annotations}
          strategyCandle={strategyCandle}
          candle={candle}
        />
        <div ref={element} className="price-canvas w-full" aria-label="Saved candle chart" />
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t px-4 py-2 text-[9px] text-muted-foreground" aria-label="Chart legend">
          {(isStrategyView
            ? [['Signal candle', 'bg-signal'], ['Stop', 'bg-negative'], ['Target', 'bg-positive'], ['Entry / Exit lines', 'bg-foreground']]
            : [['Signal interval', 'bg-signal'], ['Modeled entry', 'bg-foreground'], ['Stop', 'bg-negative'], ['Target', 'bg-positive']]
          ).map(([legendLabel, color]) => (
            <span key={legendLabel} className="flex items-center gap-1.5">
              <span className={cn('h-0.5 w-3', color)} />{legendLabel}
            </span>
          ))}
          <span className="ml-auto">
            {isStrategyView
              ? 'Open-labelled at interval start; containing-bar annotations carry exact 1m UTC times and never snap omitted-tail events backward'
              : 'Intraminute ordering assumed'}
          </span>
        </div>
        <p aria-label="Chart attribution" className="whitespace-pre-line break-words border-t px-4 py-2 text-[10px] text-muted-foreground">{notice}</p>
        <div className="border-t px-4">
          <ModeledLane lane={lane} />
        </div>
      </>
    )}
  </div>;
}

export function ConnectedChart({ chart, study }: { chart: Chart; study?: StudyProvenance | null }) {
  const [selected, setSelected] = useState(0);
  const [requestedTimeframe, setRequestedTimeframe] = useState<'5m' | '1m'>('5m');
  const visibleRangeRef = useRef<VisibleUtcRange | null>(null);
  const view = chart.status === 'AVAILABLE' ? chart.view : null;
  const studyId = study?.study_id ?? null;
  const strategyId = study?.strategy_id ?? null;
  const strategyVersion = study?.strategy_version ?? null;
  // Memoise on primitive provenance fields + stable view identity so unchanged
  // 10s renewals never recreate the chart canvas in either 5m or 1m mode.
  const strategy = useMemo<StrategyTimeframeResult | null>(() => {
    if (!view) return null;
    const provenance = studyId === null ? null : { study_id: studyId, strategy_id: strategyId, strategy_version: strategyVersion };
    return deriveStrategyCandles(provenance, view);
  }, [studyId, strategyId, strategyVersion, view]);
  if (chart.status === 'UNAVAILABLE' || !view || !strategy) {
    return <p className="mt-4 rounded border bg-card p-4 text-sm">Saved chart · UNAVAILABLE / {chart.status === 'UNAVAILABLE' ? chart.reason_code : 'UNSUPPORTED'}</p>;
  }
  const choice = choices[selected];
  if (!choice) return null;
  const lane = view.lanes[choice.profile][choice.path];
  const timeframe: '5m' | '1m' = strategy.status === 'AVAILABLE' ? requestedTimeframe : '1m';
  const rangeContextKey = `${studyId ?? ''}|${view.decision.signal_interval_start}|${view.decision.signal_interval_end}`;
  return <section className="mt-4 min-w-0 space-y-4" aria-label="Saved decision chart">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h3 className="text-sm font-semibold">Saved decision context</h3>
        <p className="text-xs text-muted-foreground">Signal interval · {view.decision.signal_interval_start} – {view.decision.signal_interval_end}</p>
      </div>
      <span className={cn('inline-flex items-center gap-1.5 rounded bg-secondary px-2 py-1 text-[10px] font-medium', toneText[laneTone(lane)])}>
        <span className={cn('size-1.5 rounded-full', toneBar[laneTone(lane)])} />
        {laneLabel(choice)} · {laneHeadline(lane)}
      </span>
    </div>
    <CandlePanel
      key={`${selected}-${timeframe}`}
      view={view}
      lane={lane}
      label={laneLabel(choice)}
      timeframe={timeframe}
      strategy={strategy}
      rangeContextKey={rangeContextKey}
      visibleRangeRef={visibleRangeRef}
      onTimeframe={setRequestedTimeframe}
    />
    <ConnectedScenarioGrid view={view} selected={selected} onSelect={setSelected} />
    <ConnectedTimeline view={view} lane={lane} />
    <details className="rounded border bg-card p-3 text-xs text-muted-foreground">
      <summary className="cursor-pointer font-medium text-foreground">Signal field availability</summary>
      <dl className="mt-2 space-y-1">{([['Raw trigger', view.decision.raw_trigger], ['Signal stop', view.decision.signal_stop],
        ['Indicators', view.decision.indicators], ['Exact trace', view.decision.exact_trace]] as const)
        .map(([label, field]) => <div className="flex flex-wrap gap-2" key={label}>
          <dt className="font-medium text-foreground">{label}</dt><dd>{describe(field)}</dd>
        </div>)}</dl>
    </details>
  </section>;
}
