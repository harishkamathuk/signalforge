import { greater, type ChartView } from './chart-contract';
import type { Catalog } from './connected-contract';

export interface StudyProvenance {
  study_id: Catalog['studies'][0]['study_id'];
  strategy_id: string | null;
  strategy_version: string | null;
}

export const APPROVED_STRATEGY_ID = 'btc_momentum_baseline_v0';
export const APPROVED_STRATEGY_VERSION = '0.1.0-experimental';
export const APPROVED_TIMEFRAME_MINUTES = 5;

const ONE_MINUTE_MS = 60_000;
const FIVE_MINUTES_MS = APPROVED_TIMEFRAME_MINUTES * ONE_MINUTE_MS;

export interface DerivedStrategyCandle {
  interval_start: string;
  interval_end: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: number | null;
  is_signal_candle: boolean;
}

export type StrategyTimeframeUnavailableReason =
  | 'PROVENANCE_UNAVAILABLE'
  | 'STRATEGY_UNSUPPORTED'
  | 'NON_CANONICAL_SIGNAL_INTERVAL'
  | 'INCOMPLETE_SIGNAL_CANDLE'
  | 'UNREPRESENTABLE_VOLUME';

export type StrategyTimeframeResult =
  | {
      status: 'AVAILABLE';
      timeframeMinutes: 5;
      strategyId: typeof APPROVED_STRATEGY_ID;
      strategyVersion: typeof APPROVED_STRATEGY_VERSION;
      candles: DerivedStrategyCandle[];
      signalCandle: DerivedStrategyCandle;
      limitedCoverage: boolean;
      excludedIncompleteMinutes: number;
      excludedPostDecisionMinutes: number;
    }
  | {
      status: 'UNAVAILABLE';
      reasonCode: StrategyTimeframeUnavailableReason;
      reason: string;
    };

function toCanonicalUtcMinute(ms: number): string {
  return new Date(ms).toISOString().replace('.000Z', '+00:00');
}

function maxDecimal(values: ReadonlyArray<string>): string {
  const first = values[0];
  if (first === undefined) throw new Error('EMPTY_DECIMAL_SERIES');
  let best = first;
  for (let i = 1; i < values.length; i++) {
    const candidate = values[i];
    if (candidate !== undefined && greater(candidate, best)) best = candidate;
  }
  return best;
}

function minDecimal(values: ReadonlyArray<string>): string {
  const first = values[0];
  if (first === undefined) throw new Error('EMPTY_DECIMAL_SERIES');
  let best = first;
  for (let i = 1; i < values.length; i++) {
    const candidate = values[i];
    if (candidate !== undefined && greater(best, candidate)) best = candidate;
  }
  return best;
}

/**
 * Derive completed 5-minute strategy-timeframe candles strictly as of the
 * decision boundary (half-open [interval_start, interval_end), open-labelled
 * at interval_start and available at interval_end).
 *
 * Enforces D1 (completed-as-of-decision, limited-coverage disclosure), D2
 * (approved BTC Momentum 5m strategy_id/version only — never inferred from
 * candle density or spacing), and exact BigInt decimal OHLC selection.
 */
export function deriveStrategyCandles(
  study: StudyProvenance | null | undefined,
  view: ChartView,
): StrategyTimeframeResult {
  if (!study || study.strategy_id === null || study.strategy_version === null) {
    return {
      status: 'UNAVAILABLE',
      reasonCode: 'PROVENANCE_UNAVAILABLE',
      reason: 'Strategy identity and version provenance are not established for this study.',
    };
  }
  if (
    study.strategy_id !== APPROVED_STRATEGY_ID ||
    study.strategy_version !== APPROVED_STRATEGY_VERSION
  ) {
    return {
      status: 'UNAVAILABLE',
      reasonCode: 'STRATEGY_UNSUPPORTED',
      reason: 'Strategy timeframe derivation is restricted to btc_momentum_baseline_v0 (0.1.0-experimental).',
    };
  }

  const signalStartMs = Date.parse(view.decision.signal_interval_start);
  const signalEndMs = Date.parse(view.decision.signal_interval_end);
  if (
    !Number.isFinite(signalStartMs) ||
    !Number.isFinite(signalEndMs) ||
    signalEndMs - signalStartMs !== FIVE_MINUTES_MS ||
    signalStartMs % FIVE_MINUTES_MS !== 0 ||
    signalEndMs % FIVE_MINUTES_MS !== 0
  ) {
    return {
      status: 'UNAVAILABLE',
      reasonCode: 'NON_CANONICAL_SIGNAL_INTERVAL',
      reason: 'Decision signal interval does not align to a canonical 5-minute UTC boundary.',
    };
  }

  // Index completed-as-of-decision 1m source bars strictly before signal_interval_end.
  // Post-decision bars (bucket_start >= signal_interval_end) belong exclusively to
  // the 1m execution view and are never presented as available at decision time.
  const preDecisionByStart = new Map<number, ChartView['candles'][number]>();
  let excludedPostDecisionMinutes = 0;
  for (const candle of view.candles) {
    const startMs = Date.parse(candle.bucket_start);
    if (!Number.isFinite(startMs) || startMs % ONE_MINUTE_MS !== 0) continue;
    if (startMs >= signalEndMs) {
      excludedPostDecisionMinutes += 1;
      continue;
    }
    preDecisionByStart.set(startMs, candle);
  }

  // Group pre-decision 1m bars into aligned 5m half-open intervals [t, t + 5m).
  const bucketStarts = new Set<number>();
  for (const startMs of preDecisionByStart.keys()) {
    const aligned = Math.floor(startMs / FIVE_MINUTES_MS) * FIVE_MINUTES_MS;
    if (aligned + FIVE_MINUTES_MS <= signalEndMs) {
      bucketStarts.add(aligned);
    }
  }
  const sortedStarts = [...bucketStarts].toSorted((a, b) => a - b);

  const derived: DerivedStrategyCandle[] = [];
  let usedPreDecisionMinutes = 0;

  for (const bucketStartMs of sortedStarts) {
    const constituents: ChartView['candles'][number][] = [];
    let complete = true;
    for (let m = 0; m < APPROVED_TIMEFRAME_MINUTES; m++) {
      const bar = preDecisionByStart.get(bucketStartMs + m * ONE_MINUTE_MS);
      if (!bar) {
        complete = false;
        break;
      }
      constituents.push(bar);
    }
    if (!complete || constituents.length !== APPROVED_TIMEFRAME_MINUTES) {
      continue;
    }

    usedPreDecisionMinutes += APPROVED_TIMEFRAME_MINUTES;
    const intervalStart = toCanonicalUtcMinute(bucketStartMs);
    const intervalEnd = toCanonicalUtcMinute(bucketStartMs + FIVE_MINUTES_MS);
    const hasVolume =
      view.units.volume_unit !== 'UNAVAILABLE' &&
      constituents.every(c => c.volume !== null);
    let volume: number | null = null;
    if (hasVolume) {
      let total = 0n;
      for (const bar of constituents) {
        const v = bar.volume;
        if (v === null || !Number.isSafeInteger(v) || v < 0) {
          return {
            status: 'UNAVAILABLE',
            reasonCode: 'UNREPRESENTABLE_VOLUME',
            reason: 'Derived 5-minute candle volume is not a non-negative safe integer.',
          };
        }
        total += BigInt(v);
      }
      if (total > BigInt(Number.MAX_SAFE_INTEGER)) {
        return {
          status: 'UNAVAILABLE',
          reasonCode: 'UNREPRESENTABLE_VOLUME',
          reason: 'Derived 5-minute candle volume exceeds safe integer precision.',
        };
      }
      volume = Number(total);
    }

    const firstBar = constituents[0];
    const lastBar = constituents[APPROVED_TIMEFRAME_MINUTES - 1];
    if (!firstBar || !lastBar) continue;

    derived.push({
      interval_start: intervalStart,
      interval_end: intervalEnd,
      open: firstBar.open,
      high: maxDecimal(constituents.map(c => c.high)),
      low: minDecimal(constituents.map(c => c.low)),
      close: lastBar.close,
      volume,
      is_signal_candle:
        bucketStartMs === signalStartMs &&
        bucketStartMs + FIVE_MINUTES_MS === signalEndMs,
    });
  }

  const signalCandle = derived.find(c => c.is_signal_candle) ?? null;
  if (!signalCandle) {
    return {
      status: 'UNAVAILABLE',
      reasonCode: 'INCOMPLETE_SIGNAL_CANDLE',
      reason: 'Admitted 1-minute context does not contain all five source minutes for the signal candle.',
    };
  }

  const excludedIncompleteMinutes = Math.max(0, preDecisionByStart.size - usedPreDecisionMinutes);

  return {
    status: 'AVAILABLE',
    timeframeMinutes: 5,
    strategyId: APPROVED_STRATEGY_ID,
    strategyVersion: APPROVED_STRATEGY_VERSION,
    candles: derived,
    signalCandle,
    limitedCoverage: derived.length === 1,
    excludedIncompleteMinutes,
    excludedPostDecisionMinutes,
  };
}
