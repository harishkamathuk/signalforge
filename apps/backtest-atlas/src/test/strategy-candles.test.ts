import { describe, expect, it } from 'vitest';
import fixture from '../../../../tests/fixtures/sf367/chart-v1.json';
import { chartPacket, type ChartView, type Lane } from '@/research/chart-contract';
import { strategyCoordinates } from '@/components/workstation/ConnectedChart';
import {
  APPROVED_STRATEGY_ID,
  APPROVED_STRATEGY_VERSION,
  buildStrategyLifecycleAnnotations,
  deriveStrategyCandles,
  type StudyProvenance,
} from '@/research/strategy-candles';

const approvedStudy: StudyProvenance = {
  study_id: 'btc-is-study',
  strategy_id: APPROVED_STRATEGY_ID,
  strategy_version: APPROVED_STRATEGY_VERSION,
};

function makeBar(iso: string, o: string, h: string, l: string, c: string, volume: number | null = null) {
  return {
    bucket_start: iso,
    open: o,
    high: h,
    low: l,
    close: c,
    volume,
  };
}

function makeMinuteSeries(startIso: string, count: number, volume: number | null = null) {
  const startMs = Date.parse(startIso);
  const bars: ChartView['candles'] = [];
  for (let i = 0; i < count; i++) {
    const iso = new Date(startMs + i * 60_000).toISOString().replace('.000Z', '+00:00');
    const base = 100 + i;
    bars.push(makeBar(iso, `${base}.00`, `${base + 2}.50`, `${base - 1}.25`, `${base + 1}.00`, volume));
  }
  return bars;
}

function baseChartView(): ChartView {
  const parsed = chartPacket.parse(structuredClone(fixture));
  if (parsed.chart.status !== 'AVAILABLE') throw new Error('Expected available chart fixture');
  return parsed.chart.view;
}

describe('SF-450 / SF-485 strategy-timeframe 5m candle derivation and lifecycle annotations', () => {
  it('golden vector: collapses 08:55..08:59 into [08:55,09:00) and discloses omitted 1m trailing partial 09:00', () => {
    const view = baseChartView();
    view.decision.signal_interval_start = '2026-01-01T08:55:00+00:00';
    view.decision.signal_interval_end = '2026-01-01T09:00:00+00:00';
    view.units.volume_unit = 'CONTRACT_COUNT';
    view.candles = [
      makeBar('2026-01-01T08:55:00+00:00', '100.10', '101.20', '99.80', '100.50', 10),
      makeBar('2026-01-01T08:56:00+00:00', '100.50', '102.95', '100.10', '102.00', 20),
      makeBar('2026-01-01T08:57:00+00:00', '102.00', '102.40', '98.75', '99.90', 15),
      makeBar('2026-01-01T08:58:00+00:00', '99.90', '101.00', '99.50', '100.80', 5),
      makeBar('2026-01-01T08:59:00+00:00', '100.80', '101.60', '100.20', '101.45', 25),
      // Single minute opening at 09:00 -> incomplete trailing [09:00,09:05) partial, never promoted to 5m bar.
      makeBar('2026-01-01T09:00:00+00:00', '101.45', '999.99', '1.00', '500.00', 999),
    ];

    const result = deriveStrategyCandles(approvedStudy, view);
    expect(result.status).toBe('AVAILABLE');
    if (result.status !== 'AVAILABLE') return;

    expect(result.timeframeMinutes).toBe(5);
    expect(result.candles).toHaveLength(1);
    expect(result.preSignalCandleCount).toBe(0);
    expect(result.postDecisionCandleCount).toBe(0);
    expect(result.limitedCoverage).toBe(true);
    expect(result.excludedIncompleteMinutes).toBe(1);
    expect(result.omittedLeadingPartial).toBeNull();
    expect(result.omittedTrailingPartial).toEqual({
      interval_start: '2026-01-01T09:00:00+00:00',
      interval_end: '2026-01-01T09:05:00+00:00',
      admitted_minutes: 1,
      first_admitted_minute: '2026-01-01T09:00:00+00:00',
      last_admitted_minute: '2026-01-01T09:00:00+00:00',
    });

    const bar = result.signalCandle;
    expect(bar.interval_start).toBe('2026-01-01T08:55:00+00:00');
    expect(bar.interval_end).toBe('2026-01-01T09:00:00+00:00');
    expect(bar.open).toBe('100.10');
    expect(bar.high).toBe('102.95');
    expect(bar.low).toBe('98.75');
    expect(bar.close).toBe('101.45');
    expect(bar.volume).toBe(75);
    expect(bar.is_signal_candle).toBe(true);
    expect(bar.phase).toBe('SIGNAL');

    // Anchored at interval_start (08:55 UTC), not midpoint (08:57:30) or close (09:00).
    const coords = strategyCoordinates(view, result.candles);
    expect(coords).toHaveLength(1);
    expect(coords[0]?.time).toBe(Date.parse('2026-01-01T08:55:00+00:00') / 1000);
  });

  it('AC-R1 / AC-R4 extended trade with complete tail: derives signal + 7 post-decision 5m bars with exact-time containing-bar markers', () => {
    const view = baseChartView();
    view.decision.signal_interval_start = '2026-01-01T08:55:00+00:00';
    view.decision.signal_interval_end = '2026-01-01T09:00:00+00:00';
    // 40 minutes: 08:55..09:34 -> 8 complete 5m bars ([08:55,09:00) + 7 post-decision bars).
    view.candles = makeMinuteSeries('2026-01-01T08:55:00+00:00', 40);
    const lane: Lane = {
      membership: 'CREATED',
      state: 'CLOSED',
      reason: 'TARGET',
      entry_bucket: '2026-01-01T09:02:00+00:00',
      exit_bucket: '2026-01-01T09:34:00+00:00',
      terminal_event_bucket: '2026-01-01T09:34:00+00:00',
      valid_until_boundary: '2026-01-01T09:05:00+00:00',
      strategy_cutoff_boundary: null,
      entry_price: { status: 'SAVED', value: '107.00' },
      modeled_stop_price: { status: 'SAVED', value: '99.00' },
      modeled_target_price: { status: 'SAVED', value: '140.00' },
      exit_price: { status: 'SAVED', value: '140.00' },
      r: { status: 'WITHHELD', reason_code: 'NOT_APPROVED' },
    };

    const result = deriveStrategyCandles(approvedStudy, view);
    expect(result.status).toBe('AVAILABLE');
    if (result.status !== 'AVAILABLE') return;

    expect(result.candles).toHaveLength(8);
    expect(result.preSignalCandleCount).toBe(0);
    expect(result.postDecisionCandleCount).toBe(7);
    expect(result.limitedCoverage).toBe(false);
    expect(result.excludedIncompleteMinutes).toBe(0);
    expect(result.omittedTrailingPartial).toBeNull();
    expect(result.candles[0]?.phase).toBe('SIGNAL');
    expect(result.candles[7]?.phase).toBe('POST_DECISION');
    expect(result.candles[7]?.interval_start).toBe('2026-01-01T09:30:00+00:00');
    expect(result.candles[7]?.interval_end).toBe('2026-01-01T09:35:00+00:00');

    const annotations = buildStrategyLifecycleAnnotations(view, lane, result);
    expect(annotations.calloutEvents).toEqual([]);
    expect(annotations.markers).toEqual([
      expect.objectContaining({ time: Date.parse('2026-01-01T08:55:00+00:00') / 1000, text: 'Signal' }),
      expect.objectContaining({ time: Date.parse('2026-01-01T09:00:00+00:00') / 1000, text: 'ARMED · Entry (09:02 UTC)' }),
      expect.objectContaining({ time: Date.parse('2026-01-01T09:30:00+00:00') / 1000, text: 'Exit TARGET (09:34 UTC)' }),
    ]);
  });

  it('AC-R3 / AC-R4 extended trade with incomplete trailing tail: omits partial 3m tail and surfaces exit in callout without backward snapping', () => {
    const view = baseChartView();
    view.decision.signal_interval_start = '2026-01-01T08:55:00+00:00';
    view.decision.signal_interval_end = '2026-01-01T09:00:00+00:00';
    // 43 minutes: 08:55..09:37 -> 8 complete 5m bars + 3m omitted trailing partial [09:35,09:40).
    view.candles = makeMinuteSeries('2026-01-01T08:55:00+00:00', 43);
    const lane: Lane = {
      membership: 'CREATED',
      state: 'CLOSED',
      reason: 'STOP',
      entry_bucket: '2026-01-01T09:02:00+00:00',
      exit_bucket: '2026-01-01T09:37:00+00:00',
      terminal_event_bucket: '2026-01-01T09:37:00+00:00',
      valid_until_boundary: '2026-01-01T09:05:00+00:00',
      strategy_cutoff_boundary: null,
      entry_price: { status: 'SAVED', value: '107.00' },
      modeled_stop_price: { status: 'SAVED', value: '99.00' },
      modeled_target_price: { status: 'SAVED', value: '140.00' },
      exit_price: { status: 'SAVED', value: '99.00' },
      r: { status: 'WITHHELD', reason_code: 'NOT_APPROVED' },
    };

    const result = deriveStrategyCandles(approvedStudy, view);
    expect(result.status).toBe('AVAILABLE');
    if (result.status !== 'AVAILABLE') return;

    expect(result.candles).toHaveLength(8);
    expect(result.excludedIncompleteMinutes).toBe(3);
    expect(result.omittedTrailingPartial).toEqual({
      interval_start: '2026-01-01T09:35:00+00:00',
      interval_end: '2026-01-01T09:40:00+00:00',
      admitted_minutes: 3,
      first_admitted_minute: '2026-01-01T09:35:00+00:00',
      last_admitted_minute: '2026-01-01T09:37:00+00:00',
    });

    const annotations = buildStrategyLifecycleAnnotations(view, lane, result);
    // Signal and Entry on their completed containing bars; NO backward-snapped Exit marker on 09:30!
    expect(annotations.markers).toHaveLength(2);
    expect(annotations.markers.some(m => m.text.includes('Exit'))).toBe(false);
    expect(annotations.calloutEvents).toEqual([
      {
        kind: 'EXIT',
        label: 'Modeled exit (STOP)',
        exactTimestamp: '2026-01-01T09:37:00+00:00',
        omittedIntervalStart: '2026-01-01T09:35:00+00:00',
        omittedIntervalEnd: '2026-01-01T09:40:00+00:00',
        admittedMinutes: 3,
      },
    ]);
  });

  it('AC-R4 quick pre-entry invalidation (<5m): omits incomplete [T,T+5m) and places ARMED + invalidation in callout without snapping onto signal bar', () => {
    const view = baseChartView();
    view.decision.signal_interval_start = '2026-01-01T08:55:00+00:00';
    view.decision.signal_interval_end = '2026-01-01T09:00:00+00:00';
    // 8 minutes: 08:55..09:02 -> 1 complete signal bar + 3m omitted trailing partial [09:00,09:05).
    view.candles = makeMinuteSeries('2026-01-01T08:55:00+00:00', 8);
    const lane: Lane = {
      membership: 'CREATED',
      state: 'EXPIRED',
      reason: 'PRE_ENTRY_INVALIDATION',
      entry_bucket: null,
      exit_bucket: null,
      terminal_event_bucket: '2026-01-01T09:02:00+00:00',
      valid_until_boundary: '2026-01-01T09:05:00+00:00',
      strategy_cutoff_boundary: null,
      entry_price: { status: 'NOT_APPLICABLE', reason_code: 'NO_FILL' },
      modeled_stop_price: { status: 'SAVED', value: '99.00' },
      modeled_target_price: { status: 'NOT_APPLICABLE', reason_code: 'NO_FILL' },
      exit_price: { status: 'NOT_APPLICABLE', reason_code: 'NO_FILL' },
      r: { status: 'WITHHELD', reason_code: 'NOT_APPROVED' },
    };

    const result = deriveStrategyCandles(approvedStudy, view);
    expect(result.status).toBe('AVAILABLE');
    if (result.status !== 'AVAILABLE') return;

    expect(result.candles).toHaveLength(1);
    const annotations = buildStrategyLifecycleAnnotations(view, lane, result);
    expect(annotations.markers).toHaveLength(1);
    expect(annotations.markers[0]?.text).toBe('Signal');
    expect(annotations.calloutEvents).toEqual([
      expect.objectContaining({
        kind: 'ARMED',
        exactTimestamp: '2026-01-01T09:00:00+00:00',
        omittedIntervalStart: '2026-01-01T09:00:00+00:00',
        omittedIntervalEnd: '2026-01-01T09:05:00+00:00',
        admittedMinutes: 3,
      }),
      expect.objectContaining({
        kind: 'EXPIRED',
        label: 'Pre-entry invalidation',
        exactTimestamp: '2026-01-01T09:02:00+00:00',
        admittedMinutes: 3,
      }),
    ]);
  });

  it('AC-R4 VALIDITY_WINDOW_END expired & BLOCKED lifecycles produce truthful non-fabricated annotations', () => {
    const expiredView = baseChartView();
    expiredView.decision.signal_interval_start = '2026-01-01T08:55:00+00:00';
    expiredView.decision.signal_interval_end = '2026-01-01T09:00:00+00:00';
    // 10 minutes: 08:55..09:04 -> 2 complete 5m bars ([08:55,09:00) and [09:00,09:05)).
    expiredView.candles = makeMinuteSeries('2026-01-01T08:55:00+00:00', 10);
    const expiredLane: Lane = {
      membership: 'CREATED',
      state: 'EXPIRED',
      reason: 'VALIDITY_WINDOW_END',
      entry_bucket: null,
      exit_bucket: null,
      terminal_event_bucket: '2026-01-01T09:05:00+00:00',
      valid_until_boundary: '2026-01-01T09:05:00+00:00',
      strategy_cutoff_boundary: null,
      entry_price: { status: 'NOT_APPLICABLE', reason_code: 'NO_FILL' },
      modeled_stop_price: { status: 'SAVED', value: '99.00' },
      modeled_target_price: { status: 'NOT_APPLICABLE', reason_code: 'NO_FILL' },
      exit_price: { status: 'NOT_APPLICABLE', reason_code: 'NO_FILL' },
      r: { status: 'WITHHELD', reason_code: 'NOT_APPROVED' },
    };

    const expiredResult = deriveStrategyCandles(approvedStudy, expiredView);
    expect(expiredResult.status).toBe('AVAILABLE');
    if (expiredResult.status !== 'AVAILABLE') return;
    expect(expiredResult.candles).toHaveLength(2);
    expect(expiredResult.omittedTrailingPartial).toBeNull();
    const expiredAnn = buildStrategyLifecycleAnnotations(expiredView, expiredLane, expiredResult);
    expect(expiredAnn.calloutEvents).toEqual([]);
    expect(expiredAnn.markers).toEqual([
      expect.objectContaining({ time: Date.parse('2026-01-01T08:55:00+00:00') / 1000, text: 'Signal' }),
      expect.objectContaining({ time: Date.parse('2026-01-01T09:00:00+00:00') / 1000, text: 'ARMED · Expired (09:05 UTC boundary)' }),
    ]);

    const blockedView = baseChartView();
    blockedView.decision.signal_interval_start = '2026-01-01T08:55:00+00:00';
    blockedView.decision.signal_interval_end = '2026-01-01T09:00:00+00:00';
    blockedView.candles = makeMinuteSeries('2026-01-01T08:55:00+00:00', 6);
    const blockedLane: Lane = {
      membership: 'BLOCKED',
      state: 'BLOCKED',
      reason: 'ACTIVE_SETUP_BLOCKED',
      blocking_state: 'OPEN',
    };
    const blockedResult = deriveStrategyCandles(approvedStudy, blockedView);
    expect(blockedResult.status).toBe('AVAILABLE');
    if (blockedResult.status !== 'AVAILABLE') return;
    expect(blockedResult.candles).toHaveLength(1);
    const blockedAnn = buildStrategyLifecycleAnnotations(blockedView, blockedLane, blockedResult);
    expect(blockedAnn.calloutEvents).toEqual([]);
    expect(blockedAnn.markers).toEqual([
      expect.objectContaining({ time: Date.parse('2026-01-01T08:55:00+00:00') / 1000, text: 'Signal (Blocked)' }),
    ]);
  });

  it('AC-R2 true no-look-ahead invariance: mutating post-T observations leaves pre-signal and signal 5m candles bit-for-bit identical', () => {
    const viewA = baseChartView();
    viewA.decision.signal_interval_start = '2026-01-01T08:55:00+00:00';
    viewA.decision.signal_interval_end = '2026-01-01T09:00:00+00:00';
    // 2 leading partials (08:48, 08:49) + 1 pre-signal 5m + 1 signal 5m + 1 post-decision 5m + 2 trailing partials.
    viewA.candles = makeMinuteSeries('2026-01-01T08:48:00+00:00', 19);

    const viewB = structuredClone(viewA);
    // Drastically mutate all post-T bars (bucket_start >= 09:00).
    for (const c of viewB.candles) {
      if (Date.parse(c.bucket_start) >= Date.parse('2026-01-01T09:00:00+00:00')) {
        c.open = '5000.00';
        c.high = '9999.99';
        c.low = '1.00';
        c.close = '7777.77';
      }
    }

    const resA = deriveStrategyCandles(approvedStudy, viewA);
    const resB = deriveStrategyCandles(approvedStudy, viewB);
    expect(resA.status).toBe('AVAILABLE');
    expect(resB.status).toBe('AVAILABLE');
    if (resA.status !== 'AVAILABLE' || resB.status !== 'AVAILABLE') return;

    expect(resA.candles).toHaveLength(3);
    expect(resA.preSignalCandleCount).toBe(1);
    expect(resA.postDecisionCandleCount).toBe(1);
    expect(resA.omittedLeadingPartial?.admitted_minutes).toBe(2);
    expect(resA.omittedTrailingPartial?.admitted_minutes).toBe(2);

    // Pre-signal [08:50,08:55) and Signal [08:55,09:00) are bit-for-bit identical.
    expect(resB.candles[0]).toEqual(resA.candles[0]);
    expect(resB.candles[1]).toEqual(resA.candles[1]);
    expect(resB.signalCandle).toEqual(resA.signalCandle);
    // Post-decision [09:00,09:05) reflects the mutated post-T observations.
    expect(resB.candles[2]?.high).toBe('9999.99');
  });

  it('uses exact BigInt decimal selection and rejects unrepresentable float collisions in strategyCoordinates', () => {
    const view = baseChartView();
    view.decision.signal_interval_start = '2026-01-01T08:55:00+00:00';
    view.decision.signal_interval_end = '2026-01-01T09:00:00+00:00';
    view.candles = [
      makeBar('2026-01-01T08:55:00+00:00', '100.0000000000000001', '100.0000000000000002', '99.9999999999999999', '100.0000000000000001'),
      makeBar('2026-01-01T08:56:00+00:00', '100.0000000000000001', '100.0000000000000005', '99.9999999999999998', '100.0000000000000001'),
      makeBar('2026-01-01T08:57:00+00:00', '100.0000000000000001', '100.0000000000000003', '99.9999999999999999', '100.0000000000000001'),
      makeBar('2026-01-01T08:58:00+00:00', '100.0000000000000001', '100.0000000000000004', '99.9999999999999999', '100.0000000000000001'),
      makeBar('2026-01-01T08:59:00+00:00', '100.0000000000000001', '100.0000000000000002', '99.9999999999999999', '100.0000000000000001'),
    ];

    const result = deriveStrategyCandles(approvedStudy, view);
    expect(result.status).toBe('AVAILABLE');
    if (result.status !== 'AVAILABLE') return;

    expect(result.signalCandle.high).toBe('100.0000000000000005');
    expect(result.signalCandle.low).toBe('99.9999999999999998');
    expect(() => strategyCoordinates(view, result.candles)).toThrow('UNREPRESENTABLE_PRICE');
  });

  it('fails closed (UNAVAILABLE) on missing, null, unsupported provenance, non-5m interval, or incomplete signal candle', () => {
    const view = baseChartView();

    expect(deriveStrategyCandles(null, view)).toMatchObject({
      status: 'UNAVAILABLE',
      reasonCode: 'PROVENANCE_UNAVAILABLE',
    });

    const fictionalStudy: StudyProvenance = { ...approvedStudy, strategy_id: null, strategy_version: null };
    expect(deriveStrategyCandles(fictionalStudy, view)).toMatchObject({
      status: 'UNAVAILABLE',
      reasonCode: 'PROVENANCE_UNAVAILABLE',
    });

    const wrongVersion: StudyProvenance = { ...approvedStudy, strategy_version: '0.2.0-other' };
    expect(deriveStrategyCandles(wrongVersion, view)).toMatchObject({
      status: 'UNAVAILABLE',
      reasonCode: 'STRATEGY_UNSUPPORTED',
    });

    const nonCanonical = baseChartView();
    nonCanonical.decision.signal_interval_start = '2026-01-01T00:01:00+00:00';
    nonCanonical.decision.signal_interval_end = '2026-01-01T00:06:00+00:00';
    expect(deriveStrategyCandles(approvedStudy, nonCanonical)).toMatchObject({
      status: 'UNAVAILABLE',
      reasonCode: 'NON_CANONICAL_SIGNAL_INTERVAL',
    });

    const incomplete = baseChartView();
    incomplete.candles = incomplete.candles.filter(c => c.bucket_start !== '2026-01-01T00:02:00+00:00');
    expect(deriveStrategyCandles(approvedStudy, incomplete)).toMatchObject({
      status: 'UNAVAILABLE',
      reasonCode: 'INCOMPLETE_SIGNAL_CANDLE',
    });
  });

  it('handles exact zero volume, unavailable volume, and retains valid OHLC with null volume on safe-integer overflow', () => {
    const zeroView = baseChartView();
    zeroView.units.volume_unit = 'CONTRACT_COUNT';
    zeroView.candles = zeroView.candles.map(c => ({ ...c, volume: 0 }));
    const zeroResult = deriveStrategyCandles(approvedStudy, zeroView);
    expect(zeroResult.status).toBe('AVAILABLE');
    if (zeroResult.status === 'AVAILABLE') {
      expect(zeroResult.signalCandle.volume).toBe(0);
    }

    const unavailableView = baseChartView();
    unavailableView.units.volume_unit = 'UNAVAILABLE';
    unavailableView.candles = unavailableView.candles.map(c => ({ ...c, volume: null }));
    const unavailableResult = deriveStrategyCandles(approvedStudy, unavailableView);
    expect(unavailableResult.status).toBe('AVAILABLE');
    if (unavailableResult.status === 'AVAILABLE') {
      expect(unavailableResult.signalCandle.volume).toBeNull();
    }

    const overflowView = baseChartView();
    overflowView.units.volume_unit = 'CONTRACT_COUNT';
    overflowView.candles = overflowView.candles.map((c, i) => ({
      ...c,
      volume: i < 2 ? Number.MAX_SAFE_INTEGER : 1,
    }));
    const overflowResult = deriveStrategyCandles(approvedStudy, overflowView);
    expect(overflowResult.status).toBe('AVAILABLE');
    if (overflowResult.status === 'AVAILABLE') {
      expect(overflowResult.signalCandle.open).toBe('100.0000');
      expect(overflowResult.signalCandle.high).toBe('103.00');
      expect(overflowResult.signalCandle.low).toBe('98.00');
      expect(overflowResult.signalCandle.close).toBe('101.00');
      expect(overflowResult.signalCandle.volume).toBeNull();
    }
  });
});
