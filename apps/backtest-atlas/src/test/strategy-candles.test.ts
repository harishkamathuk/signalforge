import { describe, expect, it } from 'vitest';
import fixture from '../../../../tests/fixtures/sf367/chart-v1.json';
import { chartPacket, type ChartView } from '@/research/chart-contract';
import { strategyCoordinates } from '@/components/workstation/ConnectedChart';
import {
  APPROVED_STRATEGY_ID,
  APPROVED_STRATEGY_VERSION,
  deriveStrategyCandles,
  type StudyProvenance,
} from '@/research/strategy-candles';

const approvedStudy: StudyProvenance = {
  study_id: 'btc-is-study',
  strategy_id: APPROVED_STRATEGY_ID,
  strategy_version: APPROVED_STRATEGY_VERSION,
};

function makeBar(hhmm: string, o: string, h: string, l: string, c: string) {
  return {
    bucket_start: `2026-01-01T${hhmm}:00+00:00`,
    open: o,
    high: h,
    low: l,
    close: c,
    volume: null,
  };
}

function baseChartView(): ChartView {
  const parsed = chartPacket.parse(structuredClone(fixture));
  if (parsed.chart.status !== 'AVAILABLE') throw new Error('Expected available chart fixture');
  return parsed.chart.view;
}

describe('SF-450 strategy-timeframe 5m candle derivation', () => {
  it('golden vector: collapses 08:55..08:59 into one open-labelled [08:55,09:00) candle and excludes 09:00', () => {
    const view = baseChartView();
    view.decision.signal_interval_start = '2026-01-01T08:55:00+00:00';
    view.decision.signal_interval_end = '2026-01-01T09:00:00+00:00';
    view.units.volume_unit = 'CONTRACT_COUNT';
    view.candles = [
      { bucket_start: '2026-01-01T08:55:00+00:00', open: '100.10', high: '101.20', low: '99.80', close: '100.50', volume: 10 },
      { bucket_start: '2026-01-01T08:56:00+00:00', open: '100.50', high: '102.95', low: '100.10', close: '102.00', volume: 20 },
      { bucket_start: '2026-01-01T08:57:00+00:00', open: '102.00', high: '102.40', low: '98.75', close: '99.90', volume: 15 },
      { bucket_start: '2026-01-01T08:58:00+00:00', open: '99.90', high: '101.00', low: '99.50', close: '100.80', volume: 5 },
      { bucket_start: '2026-01-01T08:59:00+00:00', open: '100.80', high: '101.60', low: '100.20', close: '101.45', volume: 25 },
      // Next interval opening at 09:00 must be excluded from the 5m strategy view.
      { bucket_start: '2026-01-01T09:00:00+00:00', open: '101.45', high: '999.99', low: '1.00', close: '500.00', volume: 999 },
    ];

    const result = deriveStrategyCandles(approvedStudy, view);
    expect(result.status).toBe('AVAILABLE');
    if (result.status !== 'AVAILABLE') return;

    expect(result.timeframeMinutes).toBe(5);
    expect(result.candles).toHaveLength(1);
    expect(result.limitedCoverage).toBe(true);
    expect(result.excludedIncompleteMinutes).toBe(0);
    expect(result.excludedPostDecisionMinutes).toBe(1);

    const bar = result.signalCandle;
    expect(bar.interval_start).toBe('2026-01-01T08:55:00+00:00');
    expect(bar.interval_end).toBe('2026-01-01T09:00:00+00:00');
    expect(bar.open).toBe('100.10');
    expect(bar.high).toBe('102.95');
    expect(bar.low).toBe('98.75');
    expect(bar.close).toBe('101.45');
    expect(bar.volume).toBe(75);
    expect(bar.is_signal_candle).toBe(true);

    // Anchored at interval_start (08:55 UTC), not midpoint (08:57:30) or close (09:00).
    const coords = strategyCoordinates(view, result.candles);
    expect(coords).toHaveLength(1);
    expect(coords[0]?.time).toBe(Date.parse('2026-01-01T08:55:00+00:00') / 1000);
  });

  it('derives multiple complete pre-decision 5m buckets while excluding leading partials and post-decision minutes', () => {
    const view = baseChartView();
    view.decision.signal_interval_start = '2026-01-01T08:55:00+00:00';
    view.decision.signal_interval_end = '2026-01-01T09:00:00+00:00';
    view.units.volume_unit = 'UNAVAILABLE';
    view.candles = [
      // 2 leading partial minutes (08:48, 08:49) -> incomplete 5m bucket, excluded.
      makeBar('08:48', '90', '91', '89', '90'),
      makeBar('08:49', '90', '92', '89', '91'),
      // Complete prior 5m bucket [08:50, 08:55)
      makeBar('08:50', '95', '96', '94', '95.5'),
      makeBar('08:51', '95.5', '97', '95', '96'),
      makeBar('08:52', '96', '98', '95.5', '97'),
      makeBar('08:53', '97', '97.5', '93.5', '94'),
      makeBar('08:54', '94', '96', '94', '95.8'),
      // Complete signal 5m bucket [08:55, 09:00)
      makeBar('08:55', '95.8', '99', '95', '98'),
      makeBar('08:56', '98', '100', '97.5', '99.5'),
      makeBar('08:57', '99.5', '101', '99', '100.5'),
      makeBar('08:58', '100.5', '102', '100', '101'),
      makeBar('08:59', '101', '101.5', '100.2', '101.2'),
      // 3 post-decision minutes -> excluded from 5m strategy view.
      makeBar('09:00', '101.2', '105', '101', '104'),
      makeBar('09:01', '104', '106', '103', '105'),
      makeBar('09:02', '105', '107', '104', '106'),
    ];

    const result = deriveStrategyCandles(approvedStudy, view);
    expect(result.status).toBe('AVAILABLE');
    if (result.status !== 'AVAILABLE') return;

    expect(result.candles).toHaveLength(2);
    expect(result.limitedCoverage).toBe(false);
    expect(result.excludedIncompleteMinutes).toBe(2);
    expect(result.excludedPostDecisionMinutes).toBe(3);
    expect(result.candles[0]).toMatchObject({
      interval_start: '2026-01-01T08:50:00+00:00',
      interval_end: '2026-01-01T08:55:00+00:00',
      open: '95',
      high: '98',
      low: '93.5',
      close: '95.8',
      volume: null,
      is_signal_candle: false,
    });
    expect(result.candles[1]).toMatchObject({
      interval_start: '2026-01-01T08:55:00+00:00',
      interval_end: '2026-01-01T09:00:00+00:00',
      open: '95.8',
      high: '102',
      low: '95',
      close: '101.2',
      volume: null,
      is_signal_candle: true,
    });
  });

  it('uses exact BigInt decimal selection and rejects unrepresentable float collisions in strategyCoordinates', () => {
    const view = baseChartView();
    view.decision.signal_interval_start = '2026-01-01T08:55:00+00:00';
    view.decision.signal_interval_end = '2026-01-01T09:00:00+00:00';
    // Distinct high values that collapse to the same IEEE-754 float (100.00000000000001).
    view.candles = [
      { bucket_start: '2026-01-01T08:55:00+00:00', open: '100.0000000000000001', high: '100.0000000000000002', low: '99.9999999999999999', close: '100.0000000000000001', volume: null },
      { bucket_start: '2026-01-01T08:56:00+00:00', open: '100.0000000000000001', high: '100.0000000000000005', low: '99.9999999999999998', close: '100.0000000000000001', volume: null },
      { bucket_start: '2026-01-01T08:57:00+00:00', open: '100.0000000000000001', high: '100.0000000000000003', low: '99.9999999999999999', close: '100.0000000000000001', volume: null },
      { bucket_start: '2026-01-01T08:58:00+00:00', open: '100.0000000000000001', high: '100.0000000000000004', low: '99.9999999999999999', close: '100.0000000000000001', volume: null },
      { bucket_start: '2026-01-01T08:59:00+00:00', open: '100.0000000000000001', high: '100.0000000000000002', low: '99.9999999999999999', close: '100.0000000000000001', volume: null },
    ];

    const result = deriveStrategyCandles(approvedStudy, view);
    expect(result.status).toBe('AVAILABLE');
    if (result.status !== 'AVAILABLE') return;

    // Exact decimal max/min selected without JS float loss.
    expect(result.signalCandle.high).toBe('100.0000000000000005');
    expect(result.signalCandle.low).toBe('99.9999999999999998');
    // Chart coordinate guard fails closed when distinct exact decimals collide as IEEE-754 numbers.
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
    // Drop one source minute from the signal interval [00:00, 00:05).
    incomplete.candles = incomplete.candles.filter(c => c.bucket_start !== '2026-01-01T00:02:00+00:00');
    expect(deriveStrategyCandles(approvedStudy, incomplete)).toMatchObject({
      status: 'UNAVAILABLE',
      reasonCode: 'INCOMPLETE_SIGNAL_CANDLE',
    });
  });

  it('handles exact zero volume, unavailable volume, and fails closed on safe-integer volume overflow (REV-02)', () => {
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
      // Retain valid exact-decimal OHLC while setting unrepresentable aggregate volume to null (AC3).
      expect(overflowResult.signalCandle.open).toBe('100.0000');
      expect(overflowResult.signalCandle.high).toBe('103.00');
      expect(overflowResult.signalCandle.low).toBe('98.00');
      expect(overflowResult.signalCandle.close).toBe('101.00');
      expect(overflowResult.signalCandle.volume).toBeNull();
    }
  });
});
