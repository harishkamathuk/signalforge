import { describe, expect, it, vi } from 'vitest';
import { populateChart } from '@/components/explorer/populateChart';
import { CASES } from '@/signalforge/data';

// Capture the actual series and marker arguments at the chart library boundary.
// Expected values below are literal specifications, not calculated from outcome events.
const harness = vi.hoisted(() => ({ series: [] as Array<{ data: unknown; options: unknown }>, markers: [] as unknown[] }));
vi.mock('lightweight-charts', () => ({
  CandlestickSeries: 'candles', LineSeries: 'line', HistogramSeries: 'volume',
  LineStyle: { Dashed: 2, Solid: 0 },
  createSeriesMarkers: (_series: unknown, markers: unknown[]) => { harness.markers = markers; },
  createChart: () => ({
    addSeries: (_kind: unknown, options: unknown) => {
      const record: { data: unknown; options: unknown } = { data: undefined, options };
      harness.series.push(record);
      return { setData: (data: unknown) => { record.data = data; } };
    },
  }),
}));
import * as lc from 'lightweight-charts';

const colors = { background: 'background', text: 'text', grid: 'grid', border: 'border', up: 'up', down: 'down', signal: 'signal', trigger: 'trigger', raw: 'raw', entry: 'entry', stop: 'stop', target: 'target', volume: 'volume' };
const minute = (n: number) => Date.UTC(2026, 0, 15, 14, n) / 1000;
function capture(id: string, profile: 'REFERENCE' | 'ADVERSE', path: 'OHLC' | 'OLHC') {
  const fixture = CASES.find((c) => c.id === id);
  if (!fixture) throw new Error('Missing fixture');
  harness.series.length = 0;
  harness.markers = [];
  populateChart(lc.createChart(document.createElement('div')), lc, fixture, fixture.outcomes[profile][path], colors);
}
describe('chart library semantic boundary', () => {
  it('S02 reference OHLC: timestamps, completed signal, fills and exact level spans', () => {
    capture('S02', 'REFERENCE', 'OHLC');
    expect(harness.series[0]?.data).toEqual(Array.from({ length: 45 }, (_, i) => expect.objectContaining({ time: minute(i) })));
    const candles = harness.series[0]?.data;
    if (!Array.isArray(candles)) throw new Error('Missing candles');
    expect(candles.filter((c) => c.color === 'signal').map((c) => c.time)).toEqual([0,1,2,3,4].map(minute));
    expect(candles[18]).toMatchObject({ time: minute(18), open: 91310, high: 92060, low: 89440, close: 90890 });
    expect(harness.markers).toEqual([
      expect.objectContaining({ time: minute(5), text: 'Signal', position: 'aboveBar' }),
      expect.objectContaining({ time: minute(9), text: 'Entry', price: 90500, position: 'atPriceBottom' }),
      expect.objectContaining({ time: minute(18), text: 'Exit', price: 92000, position: 'atPriceTop' }),
    ]);
    const expected = [[90500,5,9],[89500,5,9],[90500,9,18],[89500,9,18],[92000,9,18]];
    expect(harness.series).toHaveLength(7);
    expected.forEach(([value, first, last], i) => {
      if (value === undefined || first === undefined || last === undefined) throw new Error('Missing expectation');
      expect(harness.series[i+1]?.data).toEqual(Array.from({ length: last-first+1 }, (_, j) => ({ time: minute(first+j), value })));
    });
  });
  it('S02 reference OLHC places the stop exit; adverse has only priced base crossings', () => {
    capture('S02', 'REFERENCE', 'OLHC');
    expect(harness.markers).toContainEqual(expect.objectContaining({ time: minute(18), text: 'Exit', price: 89500 }));
    const paths: Array<'OHLC' | 'OLHC'> = ['OHLC', 'OLHC'];
    for (const path of paths) {
      capture('S02', 'ADVERSE', path);
      expect(harness.markers).toEqual([
        expect.objectContaining({ time: minute(5), text: 'Signal' }),
        expect.objectContaining({ time: minute(9), text: 'Base crossing', price: 90500 }),
        expect.objectContaining({ time: minute(9), text: 'Entry (price unavailable)', position: 'belowBar' }),
        expect.objectContaining({ time: minute(18), text: 'Base crossing', price: path === 'OHLC' ? 92000 : 89500 }),
        expect.objectContaining({ time: minute(18), text: 'Exit (price unavailable)', position: 'aboveBar' }),
      ]);
      expect(harness.markers[2]).not.toHaveProperty('price');
      expect(harness.markers[4]).not.toHaveProperty('price');
      expect(harness.series).toHaveLength(5);
    }
  });
  it('S01 invalidation has no fill markers, F1 blocked has no levels or fills', () => {
    const profiles: Array<'REFERENCE' | 'ADVERSE'> = ['REFERENCE', 'ADVERSE'];
    for (const profile of profiles) {
      capture('S01', profile, 'OLHC');
      expect(harness.markers).toEqual([
        expect.objectContaining({ time: minute(5), text: 'Signal' }),
        expect.objectContaining({ time: minute(10), text: 'Expired · no fill' }),
      ]);
      expect(harness.series).toHaveLength(4);
      expect(harness.series[1]?.data).toEqual(Array.from({ length: 6 }, (_, i) => ({ time: minute(5+i), value: 90490.4 })));
    }
    capture('F1', 'ADVERSE', 'OHLC');
    expect(harness.series).toHaveLength(2);
    expect(harness.markers).toEqual([
      expect.objectContaining({ time: minute(15), text: 'Signal' }),
      expect.objectContaining({ time: minute(15), text: 'Blocked · no setup' }),
    ]);
    const candles = harness.series[0]?.data;
    if (!Array.isArray(candles)) throw new Error('Missing candles');
    expect(candles.filter((c) => c.color === 'signal').map((c) => c.time)).toEqual([10,11,12,13,14].map(minute));
    capture('F1', 'REFERENCE', 'OLHC');
    expect(harness.series).toHaveLength(2);
    expect(harness.markers).toEqual([
      expect.objectContaining({ time: minute(15), text: 'Signal' }),
      expect.objectContaining({ time: minute(30), text: 'Expired · no fill' }),
    ]);
  });
});
