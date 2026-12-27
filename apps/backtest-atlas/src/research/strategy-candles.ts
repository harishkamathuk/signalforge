import { greater, type ChartView, type Lane } from './chart-contract';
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

export type StrategyCandlePhase = 'PRE_SIGNAL' | 'SIGNAL' | 'POST_DECISION';

export interface DerivedStrategyCandle {
  interval_start: string;
  interval_end: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: number | null;
  is_signal_candle: boolean;
  phase: StrategyCandlePhase;
}

export interface OmittedPartialInterval {
  interval_start: string;
  interval_end: string;
  admitted_minutes: number;
  first_admitted_minute: string;
  last_admitted_minute: string;
}

export type StrategyTimeframeUnavailableReason =
  | 'PROVENANCE_UNAVAILABLE'
  | 'STRATEGY_UNSUPPORTED'
  | 'NON_CANONICAL_SIGNAL_INTERVAL'
  | 'INCOMPLETE_SIGNAL_CANDLE';

export type StrategyTimeframeAvailable = {
  status: 'AVAILABLE';
  timeframeMinutes: 5;
  strategyId: typeof APPROVED_STRATEGY_ID;
  strategyVersion: typeof APPROVED_STRATEGY_VERSION;
  candles: DerivedStrategyCandle[];
  signalCandle: DerivedStrategyCandle;
  preSignalCandleCount: number;
  postDecisionCandleCount: number;
  limitedCoverage: boolean;
  excludedIncompleteMinutes: number;
  omittedLeadingPartial: OmittedPartialInterval | null;
  omittedTrailingPartial: OmittedPartialInterval | null;
};

export type StrategyTimeframeResult =
  | StrategyTimeframeAvailable
  | {
      status: 'UNAVAILABLE';
      reasonCode: StrategyTimeframeUnavailableReason;
      reason: string;
    };

export interface StrategyBarMarker {
  time: number;
  text: string;
  color: string;
  position: 'aboveBar' | 'belowBar';
}

export interface OmittedLifecycleEvent {
  kind: 'ARMED' | 'ENTRY' | 'EXIT' | 'EXPIRED';
  label: string;
  exactTimestamp: string;
  omittedIntervalStart: string;
  omittedIntervalEnd: string;
  admittedMinutes: number;
}

export interface StrategyLifecycleAnnotations {
  markers: StrategyBarMarker[];
  calloutEvents: OmittedLifecycleEvent[];
}

function toCanonicalUtcMinute(ms: number): string {
  return new Date(ms).toISOString().replace('.000Z', '+00:00');
}

function formatUtcHm(iso: string): string {
  const ms = Date.parse(iso);
  if (!Number.isFinite(ms)) return iso;
  const d = new Date(ms);
  const hh = String(d.getUTCHours()).padStart(2, '0');
  const mm = String(d.getUTCMinutes()).padStart(2, '0');
  return `${hh}:${mm} UTC`;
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
 * Derive every complete canonical 5-minute candle wholly contained within the
 * admitted 1-minute chart context (half-open [interval_start, interval_end),
 * open-labelled at interval_start and available at interval_end).
 *
 * Enforces D2 (approved BTC Momentum 5m strategy_id/version only — never
 * inferred from candle density or spacing), exact BigInt decimal OHLC
 * selection, safe BigInt volume aggregation, strict completed-candle purity
 * (incomplete 1–4m leading/trailing fragments omitted and disclosed), and
 * true no-look-ahead invariance (post-T observations never alter [S, T) or
 * any pre-signal candle).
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

  // Index all valid 1m source bars in the admitted context. Each 5m candle is
  // derived exclusively from its own 5 contiguous 1m constituents, so post-T
  // observations can never mutate [S, T) or any pre-signal candle.
  const barsByStart = new Map<number, ChartView['candles'][number]>();
  for (const candle of view.candles) {
    const startMs = Date.parse(candle.bucket_start);
    if (!Number.isFinite(startMs) || startMs % ONE_MINUTE_MS !== 0) continue;
    barsByStart.set(startMs, candle);
  }

  const bucketStarts = new Set<number>();
  for (const startMs of barsByStart.keys()) {
    bucketStarts.add(Math.floor(startMs / FIVE_MINUTES_MS) * FIVE_MINUTES_MS);
  }
  const sortedStarts = [...bucketStarts].toSorted((a, b) => a - b);

  const derived: DerivedStrategyCandle[] = [];
  const incompleteBuckets: Array<{ bucketStartMs: number; partial: OmittedPartialInterval }> = [];
  let usedMinutes = 0;

  for (const bucketStartMs of sortedStarts) {
    const constituents: ChartView['candles'][number][] = [];
    const presentStarts: number[] = [];
    for (let m = 0; m < APPROVED_TIMEFRAME_MINUTES; m++) {
      const minuteMs = bucketStartMs + m * ONE_MINUTE_MS;
      const bar = barsByStart.get(minuteMs);
      if (bar) {
        constituents.push(bar);
        presentStarts.push(minuteMs);
      }
    }
    if (constituents.length !== APPROVED_TIMEFRAME_MINUTES) {
      const firstMs = presentStarts[0];
      const lastMs = presentStarts[presentStarts.length - 1];
      if (firstMs !== undefined && lastMs !== undefined) {
        incompleteBuckets.push({
          bucketStartMs,
          partial: {
            interval_start: toCanonicalUtcMinute(bucketStartMs),
            interval_end: toCanonicalUtcMinute(bucketStartMs + FIVE_MINUTES_MS),
            admitted_minutes: constituents.length,
            first_admitted_minute: toCanonicalUtcMinute(firstMs),
            last_admitted_minute: toCanonicalUtcMinute(lastMs),
          },
        });
      }
      continue;
    }

    usedMinutes += APPROVED_TIMEFRAME_MINUTES;
    const intervalStart = toCanonicalUtcMinute(bucketStartMs);
    const intervalEnd = toCanonicalUtcMinute(bucketStartMs + FIVE_MINUTES_MS);
    const hasVolume =
      view.units.volume_unit !== 'UNAVAILABLE' &&
      constituents.every(c => c.volume !== null);
    let volume: number | null = null;
    if (hasVolume) {
      let total = 0n;
      let valid = true;
      for (const bar of constituents) {
        const v = bar.volume;
        if (v === null || !Number.isSafeInteger(v) || v < 0) {
          valid = false;
          break;
        }
        total += BigInt(v);
      }
      if (valid && total <= BigInt(Number.MAX_SAFE_INTEGER)) {
        volume = Number(total);
      }
    }

    const firstBar = constituents[0];
    const lastBar = constituents[APPROVED_TIMEFRAME_MINUTES - 1];
    if (!firstBar || !lastBar) continue;

    const isSignal =
      bucketStartMs === signalStartMs &&
      bucketStartMs + FIVE_MINUTES_MS === signalEndMs;
    const phase: StrategyCandlePhase = isSignal
      ? 'SIGNAL'
      : bucketStartMs < signalStartMs
        ? 'PRE_SIGNAL'
        : 'POST_DECISION';

    derived.push({
      interval_start: intervalStart,
      interval_end: intervalEnd,
      open: firstBar.open,
      high: maxDecimal(constituents.map(c => c.high)),
      low: minDecimal(constituents.map(c => c.low)),
      close: lastBar.close,
      volume,
      is_signal_candle: isSignal,
      phase,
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

  const firstCompleteMs = Date.parse(derived[0]!.interval_start);
  const lastCompleteMs = Date.parse(derived[derived.length - 1]!.interval_start);
  const omittedLeadingPartial =
    incompleteBuckets.find(b => b.bucketStartMs < firstCompleteMs)?.partial ?? null;
  const omittedTrailingPartial =
    incompleteBuckets.toReversed().find(b => b.bucketStartMs > lastCompleteMs)?.partial ?? null;

  const preSignalCandleCount = derived.filter(c => c.phase === 'PRE_SIGNAL').length;
  const postDecisionCandleCount = derived.filter(c => c.phase === 'POST_DECISION').length;
  const excludedIncompleteMinutes = Math.max(0, barsByStart.size - usedMinutes);

  return {
    status: 'AVAILABLE',
    timeframeMinutes: 5,
    strategyId: APPROVED_STRATEGY_ID,
    strategyVersion: APPROVED_STRATEGY_VERSION,
    candles: derived,
    signalCandle,
    preSignalCandleCount,
    postDecisionCandleCount,
    limitedCoverage: derived.length === 1,
    excludedIncompleteMinutes,
    omittedLeadingPartial,
    omittedTrailingPartial,
  };
}

function findContainingCandle(
  candles: ReadonlyArray<DerivedStrategyCandle>,
  eventMs: number,
): DerivedStrategyCandle | null {
  for (const candle of candles) {
    const startMs = Date.parse(candle.interval_start);
    const endMs = Date.parse(candle.interval_end);
    if (eventMs >= startMs && eventMs < endMs) return candle;
  }
  return null;
}

function omittedIntervalInfo(
  eventMs: number,
  strategy: StrategyTimeframeAvailable,
): { start: string; end: string; admittedMinutes: number } {
  const aligned = Math.floor(eventMs / FIVE_MINUTES_MS) * FIVE_MINUTES_MS;
  const start = toCanonicalUtcMinute(aligned);
  const end = toCanonicalUtcMinute(aligned + FIVE_MINUTES_MS);
  if (strategy.omittedTrailingPartial?.interval_start === start) {
    return { start, end, admittedMinutes: strategy.omittedTrailingPartial.admitted_minutes };
  }
  if (strategy.omittedLeadingPartial?.interval_start === start) {
    return { start, end, admittedMinutes: strategy.omittedLeadingPartial.admitted_minutes };
  }
  return { start, end, admittedMinutes: 0 };
}

/**
 * Build truthful, non-snapping 5m lifecycle annotations.
 *
 * - Events whose containing 5m candle is complete are annotated on that bar
 *   with the exact saved 1m UTC timestamp in the label.
 * - Events falling inside an omitted incomplete trailing 5m interval are NEVER
 *   snapped backward onto an earlier completed 5m candle; they are returned in
 *   `calloutEvents` for prominent chart-panel disclosure alongside 1m Execution.
 */
export function buildStrategyLifecycleAnnotations(
  view: ChartView,
  lane: Lane,
  strategy: StrategyTimeframeAvailable,
): StrategyLifecycleAnnotations {
  const markers: StrategyBarMarker[] = [];
  const calloutEvents: OmittedLifecycleEvent[] = [];

  const signalTime = Date.parse(strategy.signalCandle.interval_start) / 1000;
  markers.push({
    time: signalTime,
    text: lane.membership === 'BLOCKED' ? 'Signal (Blocked)' : 'Signal',
    color: '#cbd5e1',
    position: 'aboveBar',
  });

  if (lane.membership === 'BLOCKED') {
    return { markers, calloutEvents };
  }

  const decisionMs = Date.parse(view.decision.signal_interval_end);
  const armedCandle = findContainingCandle(strategy.candles, decisionMs);

  // Case 1: Validity-window expiry — terminal_event_bucket is the exclusive
  // end boundary (T + 5m) of the completed [T, T + 5m) validity candle.
  if (lane.state === 'EXPIRED' && lane.reason === 'VALIDITY_WINDOW_END') {
    if (armedCandle) {
      markers.push({
        time: Date.parse(armedCandle.interval_start) / 1000,
        text: `ARMED · Expired (${formatUtcHm(lane.terminal_event_bucket)} boundary)`,
        color: '#fbbf24',
        position: 'aboveBar',
      });
    } else {
      const info = omittedIntervalInfo(decisionMs, strategy);
      calloutEvents.push(
        {
          kind: 'ARMED',
          label: 'ARMED validity window',
          exactTimestamp: view.decision.signal_interval_end,
          omittedIntervalStart: info.start,
          omittedIntervalEnd: info.end,
          admittedMinutes: info.admittedMinutes,
        },
        {
          kind: 'EXPIRED',
          label: 'Validity window expired',
          exactTimestamp: lane.terminal_event_bucket,
          omittedIntervalStart: info.start,
          omittedIntervalEnd: info.end,
          admittedMinutes: info.admittedMinutes,
        },
      );
    }
    return { markers, calloutEvents };
  }

  // Case 2: Pre-entry invalidation within [T, T + 5m).
  if (lane.state === 'EXPIRED' && lane.reason === 'PRE_ENTRY_INVALIDATION') {
    const terminalMs = Date.parse(lane.terminal_event_bucket);
    const terminalCandle = findContainingCandle(strategy.candles, terminalMs);
    if (terminalCandle) {
      markers.push({
        time: Date.parse(terminalCandle.interval_start) / 1000,
        text: `ARMED · Invalidated (${formatUtcHm(lane.terminal_event_bucket)})`,
        color: '#fbbf24',
        position: 'aboveBar',
      });
    } else {
      const info = omittedIntervalInfo(terminalMs, strategy);
      calloutEvents.push(
        {
          kind: 'ARMED',
          label: 'ARMED validity window',
          exactTimestamp: view.decision.signal_interval_end,
          omittedIntervalStart: info.start,
          omittedIntervalEnd: info.end,
          admittedMinutes: info.admittedMinutes,
        },
        {
          kind: 'EXPIRED',
          label: 'Pre-entry invalidation',
          exactTimestamp: lane.terminal_event_bucket,
          omittedIntervalStart: info.start,
          omittedIntervalEnd: info.end,
          admittedMinutes: info.admittedMinutes,
        },
      );
    }
    return { markers, calloutEvents };
  }

  // Case 3: Filled trade (CLOSED — STOP or TARGET).
  if (lane.entry_bucket) {
    const entryMs = Date.parse(lane.entry_bucket);
    const entryCandle = findContainingCandle(strategy.candles, entryMs);
    if (entryCandle) {
      markers.push({
        time: Date.parse(entryCandle.interval_start) / 1000,
        text: `ARMED · Entry (${formatUtcHm(lane.entry_bucket)})`,
        color: '#93c5fd',
        position: 'belowBar',
      });
    } else {
      const info = omittedIntervalInfo(entryMs, strategy);
      calloutEvents.push(
        {
          kind: 'ARMED',
          label: 'ARMED validity window',
          exactTimestamp: view.decision.signal_interval_end,
          omittedIntervalStart: info.start,
          omittedIntervalEnd: info.end,
          admittedMinutes: info.admittedMinutes,
        },
        {
          kind: 'ENTRY',
          label: 'Modeled entry',
          exactTimestamp: lane.entry_bucket,
          omittedIntervalStart: info.start,
          omittedIntervalEnd: info.end,
          admittedMinutes: info.admittedMinutes,
        },
      );
    }
  } else if (armedCandle) {
    markers.push({
      time: Date.parse(armedCandle.interval_start) / 1000,
      text: `ARMED (${formatUtcHm(view.decision.signal_interval_end)})`,
      color: '#93c5fd',
      position: 'belowBar',
    });
  }

  const terminalBucket = lane.exit_bucket ?? lane.terminal_event_bucket;
  const terminalMs = Date.parse(terminalBucket);
  const terminalCandle = findContainingCandle(strategy.candles, terminalMs);
  if (terminalCandle) {
    markers.push({
      time: Date.parse(terminalCandle.interval_start) / 1000,
      text: `Exit ${lane.reason} (${formatUtcHm(terminalBucket)})`,
      color: lane.reason === 'TARGET' ? '#34d399' : '#fb7185',
      position: 'aboveBar',
    });
  } else {
    const info = omittedIntervalInfo(terminalMs, strategy);
    calloutEvents.push({
      kind: 'EXIT',
      label: `Modeled exit (${lane.reason})`,
      exactTimestamp: terminalBucket,
      omittedIntervalStart: info.start,
      omittedIntervalEnd: info.end,
      admittedMinutes: info.admittedMinutes,
    });
  }

  return { markers, calloutEvents };
}
