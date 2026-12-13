import type { IChartApi, SeriesMarker, Time, UTCTimestamp } from 'lightweight-charts';
import type { FictionalCase, PriceLevel, ScenarioOutcome } from '@/signalforge/types';

type ChartLibrary = typeof import('lightweight-charts');
type Colors = Record<'background' | 'text' | 'grid' | 'border' | 'up' | 'down' | 'signal' | 'trigger' | 'raw' | 'entry' | 'stop' | 'target' | 'volume', string>;
const isUtc = (n: number): n is UTCTimestamp => Number.isFinite(n);

// The real chart and semantic tests use this same rendering boundary.
export function populateChart(chart: IChartApi, lc: ChartLibrary, fcase: FictionalCase, outcome: ScenarioOutcome, colors: Colors) {
  const toTime = (index: number): Time => {
    const candle = fcase.candles[index];
    if (!candle || !isUtc(candle.time)) throw new Error('Invalid fixture candle bucket');
    return candle.time;
  };
  const inSignal = (i: number) => i >= fcase.decision.signalStartIndex && i < fcase.decision.signalStartIndex + 5;
  const candles = chart.addSeries(lc.CandlestickSeries, { upColor: colors.up, downColor: colors.down, borderUpColor: colors.up, borderDownColor: colors.down, wickUpColor: colors.up, wickDownColor: colors.down, priceLineVisible: false, lastValueVisible: false });
  candles.setData(fcase.candles.map((c, i) => ({ time: toTime(i), open: c.open, high: c.high, low: c.low, close: c.close, ...(inSignal(i) ? { color: colors.signal, borderColor: colors.signal, wickColor: colors.signal } : {}) })));
  const levelColor: Record<PriceLevel['kind'], string> = { trigger: colors.trigger, signalStop: colors.raw, entry: colors.entry, stop: colors.stop, target: colors.target, exit: colors.entry };
  const modeledPrices = new Set(outcome.levels.filter((l) => l.basis === 'modeled').map((l) => l.price));
  for (const level of outcome.levels) {
    const hidden = level.basis === 'raw' && modeledPrices.has(level.price);
    const series = chart.addSeries(lc.LineSeries, { color: levelColor[level.kind], lineWidth: level.basis === 'raw' ? 1 : 2, lineStyle: level.basis === 'raw' ? lc.LineStyle.Dashed : lc.LineStyle.Solid, priceLineVisible: false, crosshairMarkerVisible: false, lastValueVisible: !hidden, title: hidden ? '' : level.label });
    const last = Math.min(fcase.candles.length - 1, Math.max(level.toIndex, level.fromIndex + 1));
    series.setData(Array.from({ length: last - level.fromIndex + 1 }, (_, i) => ({ time: toTime(level.fromIndex + i), value: level.price })));
  }
  const markers: SeriesMarker<Time>[] = [];
  for (const event of outcome.events) {
    if (event.bucketIndex === null || !event.marker) continue;
    const time = toTime(event.bucketIndex);
    if (event.marker === 'signal') markers.push({ time, position: 'aboveBar', shape: 'square', color: colors.signal, text: 'Signal', size: 0.6 });
    if (event.marker === 'crossing' && event.markerPrice !== undefined) markers.push({ time, position: 'atPriceMiddle', price: event.markerPrice, shape: 'circle', color: colors.raw, text: 'Base crossing', size: 0.7 });
    if (event.marker === 'entryFill') markers.push(event.markerPrice !== undefined ? { time, position: 'atPriceBottom', price: event.markerPrice, shape: 'arrowUp', color: colors.entry, text: 'Entry' } : { time, position: 'belowBar', shape: 'arrowUp', color: colors.entry, text: 'Entry (price unavailable)' });
    if (event.marker === 'exitFill') markers.push(event.markerPrice !== undefined ? { time, position: 'atPriceTop', price: event.markerPrice, shape: 'arrowDown', color: outcome.tone === 'positive' ? colors.target : colors.stop, text: 'Exit' } : { time, position: 'aboveBar', shape: 'arrowDown', color: outcome.tone === 'positive' ? colors.target : colors.stop, text: 'Exit (price unavailable)' });
    if (event.marker === 'expiry' || event.marker === 'blocked') markers.push({ time, position: 'aboveBar', shape: 'square', color: event.marker === 'expiry' ? colors.trigger : colors.raw, text: event.marker === 'expiry' ? 'Expired · no fill' : 'Blocked · no setup', size: 0.8 });
  }
  lc.createSeriesMarkers(candles, markers.toSorted((a, b) => Number(a.time) - Number(b.time)));
  const volume = chart.addSeries(lc.HistogramSeries, { priceFormat: { type: 'volume' }, priceLineVisible: false, lastValueVisible: false }, 1);
  volume.setData(fcase.candles.map((c, i) => ({ time: toTime(i), value: c.volume, color: inSignal(i) ? colors.signal : colors.volume })));
  return candles;
}
