import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { agrees } from '@/research/chart-contract';
import { decode, parseTarget, decisionSchema } from '@/research/connected-contract';
import { strictJson, readWire } from '@/research/wire';
import { coordinates } from '@/components/workstation/ConnectedChart';

const json = readFileSync('../../tests/fixtures/sf367/chart-v1.json', 'utf8');
const raw = strictJson(json);
const key = '2026-01-01T00:05:00+00:00';
const route = '/v2/studies/example-study/decisions/' + key + '/chart';
function parse(input: unknown) {
  const target = parseTarget(route);
  if (!target) throw new Error('Fixture route rejected');
  return decode(target, input);
}
function packet() {
  const result = parse(raw);
  if (result?.kind !== 'chart' || result.value.chart.status !== 'AVAILABLE') throw new Error('Fixture denied');
  return result.value;
}
function available() {
  const chart = packet().chart;
  if (chart.status !== 'AVAILABLE') throw new Error('Fixture unavailable');
  return chart;
}
const decision = decisionSchema.parse({
  decision_id: key, decision_end_utc: key,
  scenarios: ['TARGET','STOP','EXPIRED','BLOCKED'].map((category, i) => ({
    category, membership: i === 3 ? 'BLOCKED' : 'CREATED',
    path: i % 2 ? 'BTC_OLHC_PATH_V1' : 'BTC_OHLC_PATH_V1',
    profile: i < 2 ? 'REFERENCE_RAW' : 'ADVERSE_RAW',
  })),
});

describe('SF367 closed chart evidence', () => {
  it('round trips the shared fixture without coercing prices, volume or masks', () => {
    expect(packet()).toStrictEqual(raw);
    const chart = available();
    expect(agrees(chart, decision)).toBe(true);
    expect(coordinates(chart.view)).toHaveLength(11);
    expect(chart.view.candles[0]).toMatchObject({ open: '100.0000', volume: null });
    expect(agrees(chart, { ...decision, scenarios: decision.scenarios.toReversed() })).toBe(true);
    expect(agrees(chart, { ...decision, scenarios: decision.scenarios.map(s =>
      s.category === 'TARGET' ? { ...s, category: 'STOP' } : s) })).toBe(false);
  });
  it('separates unsupported from missing and denial', () => {
    const missing = { status: 'UNAVAILABLE', reason_code: 'NOT_PERSISTED' } as const;
    expect(agrees(missing, decision)).toBe(true);
    expect(agrees({ ...missing, reason_code: 'UNSUPPORTED' }, decision)).toBe(false);
    expect(agrees(missing, { ...decision, decision_id: '2026-07-01T00:00:00+00:00' })).toBe(false);
    expect(parse({ ...packet(), chart: { ...missing, view: {} } })).toBeNull();
    expect(parse({ ...packet(), chart: { ...missing, reason_code: 'DENIED' } })).toBeNull();
  });
  it('rejects wrong mode, identity, version and extra keys', () => {
    for (const change of [{ study_id: 'other' }, { data_mode: 'AUTHENTIC' }, { execution_valid: 0 },
      { schema: 'sf-research-api-v1' }, { decision_id: key.replace('05:', '10:') }, { binding: {} }]) {
      expect(parse({ ...packet(), ...change })).toBeNull();
    }
    for (const path of [route + '?', route + '/', route.replaceAll('+', '%2B'), route.replace('05:', '06:')]) {
      expect(parseTarget(path)).toBeNull();
    }
  });
  it('rejects lost lanes, invalid R, invalid lifecycle, grids, units and OHLC', () => {
    const { view } = available();
    const group = view.lanes.REFERENCE_RAW;
    const row = group.BTC_OHLC_PATH_V1;
    // SF-514 (D-ECON-1-R1): valid exact R strings (positive, negative, zero, exponent, long)
    // and truthful non-numeric states are accepted on CLOSED lanes without weakening prices.
    for (const r of [
      { status: 'SAVED', value: '1.50' },
      { status: 'SAVED', value: '-1.00' },
      { status: 'SAVED', value: '0' },
      { status: 'SAVED', value: '-0' },
      { status: 'SAVED', value: '-1E-7' },
      { status: 'SAVED', value: '0.' + '1'.repeat(90) },
      { status: 'WITHHELD', reason_code: 'BOUNDARY_CENSORED' },
      { status: 'UNAVAILABLE', reason_code: 'NOT_RECORDED' },
    ]) {
      const lanes = { ...view.lanes, REFERENCE_RAW: { ...group, BTC_OHLC_PATH_V1: { ...row, r } } };
      expect(parse({ ...packet(), chart: { status: 'AVAILABLE', view: { ...view, lanes } } })).not.toBeNull();
    }
    for (const change of [
      { r: { status: 'SAVED', value: 'NaN' } },
      { r: { status: 'SAVED', value: 1.5 } },
      { r: { status: 'NOT_APPLICABLE', reason_code: 'NO_FILL' } },
      { exit_bucket: null },
      { valid_until_boundary: key }, { entry_bucket: view.decision.signal_interval_start },
      { state: 'EXPIRED' }, { modeled_stop_price: { status: 'SAVED', value: '-1' } },
    ]) {
      const lanes = { ...view.lanes, REFERENCE_RAW: { ...group, BTC_OHLC_PATH_V1: { ...row, ...change } } };
      expect(parse({ ...packet(), chart: { status: 'AVAILABLE', view: { ...view, lanes } } })).toBeNull();
    }
    // EXPIRED lane must reject numeric SAVED R.
    const expiredGroup = view.lanes.ADVERSE_RAW;
    const expiredRow = expiredGroup.BTC_OHLC_PATH_V1;
    const badExpiredLanes = {
      ...view.lanes,
      ADVERSE_RAW: { ...expiredGroup, BTC_OHLC_PATH_V1: { ...expiredRow, r: { status: 'SAVED', value: '1' } } },
    };
    expect(parse({ ...packet(), chart: { status: 'AVAILABLE', view: { ...view, lanes: badExpiredLanes } } })).toBeNull();
    for (const change of [{ lanes: { REFERENCE_RAW: group } }, { candles: view.candles.slice(1) },
      { units: { ...view.units, volume_unit: 'CONTRACT_COUNT' } },
      ...[{ low: '100.00000000000000001' }, { volume: 0 }, { open: '1e2' }, { bucket_start: key }]
        .map(c => ({ candles: [{ ...view.candles[0], ...c }, ...view.candles.slice(1)] }))]) {
      expect(parse({ ...packet(), chart: { status: 'AVAILABLE', view: { ...view, ...change } } })).toBeNull();
    }
  });
  it('keeps exact strings until rendering and refuses collapsed coordinates', () => {
    const { view } = available();
    const candle = view.candles[0];
    if (!candle) throw new Error('Missing candle');
    candle.open = '00100.00';
    expect(coordinates(view)[0]?.open).toBe(100);
    for (const text of ['100.00000000000000001', '1e-400', '1e400']) {
      candle.open = text;
      expect(() => coordinates(view)).toThrow('UNREPRESENTABLE_PRICE');
    }
  });
  it('denies escaped duplicate keys and oversized wire bodies', async () => {
    expect(() => strictJson('{"x":{"a":1,"\\u0061":2}}')).toThrow();
    const headers = { 'Content-Type': 'application/json', 'Cache-Control': 'no-store, private' };
    await expect(readWire(new Response(' '.repeat(262144) + '{}', { headers }))).rejects.toThrow();
  });
});
