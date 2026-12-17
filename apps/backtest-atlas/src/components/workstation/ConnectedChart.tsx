import { useEffect, useRef, useState } from 'react';
import type { IChartApi, SeriesMarker, UTCTimestamp } from 'lightweight-charts';
import { loadChartLibrary } from '../explorer/loadChartLibrary';
import { laneLabel, paths, profiles } from '@/research/connected-contract';
import type { Chart, ChartView, Lane, PriceField } from '@/research/chart-contract';
import notice from '../../../licenses/lightweight-charts-NOTICE.txt?raw';

const choices = profiles.flatMap(profile => paths.map(path => ({ profile, path })));
const fields = [
  ['entry_price', 'Entry', '#93c5fd'], ['modeled_stop_price', 'Stop', '#fb7185'],
  ['modeled_target_price', 'Target', '#34d399'], ['exit_price', 'Exit', '#fbbf24'],
] as const;

function utc(seconds: number): seconds is UTCTimestamp {
  return Number.isSafeInteger(seconds);
}

// Check every lane together, so switching lanes cannot hide a precision collision.
export function coordinates(view: ChartView) {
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
  return view.candles.map(c => {
    const time = Date.parse(c.bucket_start) / 1000;
    if (!utc(time)) throw new Error('INVALID_BUCKET');
    return { time, open: price(c.open), high: price(c.high), low: price(c.low), close: price(c.close) };
  });
}

function describe(field: PriceField) {
  return field.status === 'SAVED' ? field.value : field.status + ' / ' + field.reason_code;
}

function ModeledLane({ lane }: { lane: Lane }) {
  if (lane.membership === 'BLOCKED') return <p className="py-3">BLOCKED · {lane.reason} · {lane.blocking_state}</p>;
  return <div className="py-3 text-sm">
    <p className="font-semibold">Modeled · {lane.state} · {lane.reason}</p>
    <dl className="grid gap-3 my-3 sm:grid-cols-2 lg:grid-cols-4">
      {fields.map(([key, label, color]) => <div key={key} className="rounded border p-3">
        <dt style={{ color }}>Modeled {label}</dt>
        <dd className="font-mono break-all">{describe(lane[key])}</dd>
      </div>)}
    </dl>
    <p>Gross modeled R · {describe(lane.r)}</p>
    <p className="text-muted-foreground break-words">
      {lane.entry_bucket && <>Entry bucket {lane.entry_bucket} · </>}
      {lane.exit_bucket ? 'Exit' : 'Expiry'} bucket {lane.terminal_event_bucket} · Valid until {lane.valid_until_boundary}
      {lane.strategy_cutoff_boundary && <> · Cutoff {lane.strategy_cutoff_boundary}</>}
    </p>
  </div>;
}

function CandlePanel({ view, lane }: { view: ChartView; lane: Lane }) {
  const element = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  const [index, setIndex] = useState(0);
  const candle = view.candles[index];
  useEffect(() => {
    const container = element.current;
    if (!container) return;
    let disposed = false;
    let chart: IChartApi | undefined;
    loadChartLibrary().then(lc => {
      if (disposed) return;
      const data = coordinates(view);
      chart = lc.createChart(container, {
        autoSize: true, layout: { background: { color: '#111827' }, textColor: '#cbd5e1' },
        rightPriceScale: { mode: lc.PriceScaleMode.Normal },
        timeScale: { timeVisible: true, secondsVisible: false },
        localization: { priceFormatter: (n: number) => String(n) },
        grid: { vertLines: { color: '#1e293b' }, horzLines: { color: '#1e293b' } },
      });
      const series = chart.addSeries(lc.CandlestickSeries, { priceLineVisible: false, lastValueVisible: false });
      series.setData(data);
      // Mark saved buckets only. An event bucket does not establish an
      // intraminute timestamp, direction or observed execution.
      const markers: SeriesMarker<UTCTimestamp>[] = [];
      function mark(bucket: string, text: string, color: string) {
        const time = Date.parse(bucket) / 1000;
        if (utc(time)) markers.push({ time, text, color, position: 'aboveBar', shape: 'square', size: 0.6 });
      }
      mark(view.decision.signal_interval_end, lane.membership === 'BLOCKED' ? 'Blocked' : 'Decision', '#cbd5e1');
      if (lane.membership === 'CREATED') {
        if (lane.entry_bucket) mark(lane.entry_bucket, 'Modeled entry', '#93c5fd');
        mark(lane.terminal_event_bucket, lane.state === 'EXPIRED' ? 'Expired' : 'Modeled exit', '#fbbf24');
        for (const [key, label, color] of fields) {
          const field = lane[key];
          if (field.status !== 'SAVED') continue;
          series.createPriceLine({ price: Number(field.value), color, lineStyle: lc.LineStyle.Dashed,
            axisLabelVisible: false, title: 'Modeled ' + label });
        }
      }
      lc.createSeriesMarkers(series, markers);
      chart.subscribeCrosshairMove(event => {
        if (disposed || !event.time) return;
        const i = data.findIndex(c => c.time === event.time);
        if (i >= 0) setIndex(i);
      });
      chart.timeScale().fitContent();
    }).catch(() => {
      if (!disposed) {
        chart?.remove();
        chart = undefined;
        setFailed(true);
      }
    });
    return () => { disposed = true; chart?.remove(); };
  }, [view, lane]);
  if (failed) return <p role="alert">Chart unavailable. Exact prices could not be displayed safely.</p>;
  return <>
    <p className="my-2 text-xs text-muted-foreground">Observed 1-minute candles · UTC · {view.units.price_unit} · {view.units.price_basis} · Linear scale · Dashed lines are modeled levels</p>
    {candle && <p className="my-2 font-mono text-sm break-words" aria-label="Exact candle">
      {candle.bucket_start} · O {candle.open} · H {candle.high} · L {candle.low} · C {candle.close} · Volume {candle.volume === null ? 'UNAVAILABLE' : candle.volume + ' ' + view.units.volume_unit}
    </p>}
    <div ref={element} className="h-80 min-w-0" aria-label="Saved candle chart" />
    <p aria-label="Chart attribution" className="whitespace-pre-line break-words py-2 text-xs text-muted-foreground">{notice}</p>
    <ModeledLane lane={lane} />
  </>;
}

export function ConnectedChart({ chart }: { chart: Chart }) {
  const [selected, setSelected] = useState(0);
  if (chart.status === 'UNAVAILABLE') return <p className="mt-4">Saved chart · UNAVAILABLE / {chart.reason_code}</p>;
  const choice = choices[selected];
  if (!choice) return null;
  const view = chart.view;
  const lane = view.lanes[choice.profile][choice.path];
  return <section className="mt-5 min-w-0 border-t pt-4" aria-label="Saved decision chart">
    <h3 className="font-semibold">Saved decision context</h3>
    <p className="text-xs">Signal interval · {view.decision.signal_interval_start} – {view.decision.signal_interval_end}</p>
    <details className="mt-2 text-xs text-muted-foreground">
      <summary>Signal field availability</summary>
      <dl>{([['Raw trigger', view.decision.raw_trigger], ['Signal stop', view.decision.signal_stop],
        ['Indicators', view.decision.indicators], ['Exact trace', view.decision.exact_trace]] as const)
        .map(([label, field]) => <div className="flex flex-wrap gap-2" key={label}>
          <dt>{label}</dt><dd>{describe(field)}</dd>
        </div>)}</dl>
    </details>
    <div className="my-3 flex flex-wrap gap-2">
      {choices.map((item, i) => <button key={laneLabel(item)} aria-pressed={i === selected}
        className="rounded border px-3 py-2 text-sm aria-pressed:bg-primary aria-pressed:text-primary-foreground"
        onClick={() => setSelected(i)}>{laneLabel(item)}</button>)}
    </div>
    <CandlePanel key={selected} view={view} lane={lane} />
  </section>;
}
