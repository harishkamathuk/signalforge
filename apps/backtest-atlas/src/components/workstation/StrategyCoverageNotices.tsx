import type { ChartView } from '@/research/chart-contract';
import type {
  DerivedStrategyCandle,
  StrategyLifecycleAnnotations,
  StrategyTimeframeResult,
} from '@/research/strategy-candles';

export function StrategyCoverageNotices({
  view,
  strategy,
  isStrategyView,
  annotations,
  strategyCandle,
  candle,
}: {
  view: ChartView;
  strategy: StrategyTimeframeResult;
  isStrategyView: boolean;
  annotations: StrategyLifecycleAnnotations | null;
  strategyCandle: DerivedStrategyCandle | undefined;
  candle: ChartView['candles'][number] | undefined;
}) {
  return (
    <>
      {strategy.status === 'UNAVAILABLE' && (
        <p role="note" className="mx-4 mt-1.5 rounded border bg-secondary/20 px-3 py-1.5 text-[11px] text-muted-foreground">
          Strategy timeframe (5m) unavailable · {strategy.reason} Showing observed 1m execution candles.
        </p>
      )}
      {isStrategyView && strategy.status === 'AVAILABLE' && (
        strategy.limitedCoverage ||
        strategy.preSignalCandleCount === 0 ||
        strategy.omittedLeadingPartial !== null ||
        strategy.omittedTrailingPartial !== null ||
        strategy.excludedIncompleteMinutes > 0
      ) && (
        <p role="note" className="mx-4 mt-1.5 rounded border bg-secondary/20 px-3 py-1.5 text-[11px] text-muted-foreground">
          {strategy.candles.length === 1
            ? 'Limited context: 1 completed 5m signal candle admitted.'
            : `${strategy.candles.length} completed 5m candles admitted (${strategy.preSignalCandleCount > 0 ? `${strategy.preSignalCandleCount} pre-signal, ` : ''}signal${strategy.postDecisionCandleCount > 0 ? `, ${strategy.postDecisionCandleCount} post-decision lifecycle` : ''}).`}
          {strategy.preSignalCandleCount === 0 && (
            <> No pre-signal 5m history in admitted context.</>
          )}
          {strategy.omittedLeadingPartial && (
            <> Omitted incomplete leading interval [{strategy.omittedLeadingPartial.interval_start} – {strategy.omittedLeadingPartial.interval_end}) ({strategy.omittedLeadingPartial.admitted_minutes}/5m admitted) — switch to 1m Execution for exact source bars.</>
          )}
          {strategy.omittedTrailingPartial && (
            <> Omitted incomplete trailing interval [{strategy.omittedTrailingPartial.interval_start} – {strategy.omittedTrailingPartial.interval_end}) ({strategy.omittedTrailingPartial.admitted_minutes}/5m admitted) — switch to 1m Execution for exact terminal bars.</>
          )}
        </p>
      )}
      {isStrategyView && annotations && annotations.calloutEvents.length > 0 && (
        <div
          role="note"
          aria-label="Omitted-interval lifecycle events"
          className="mx-4 mt-1.5 rounded border border-pending/40 bg-pending/5 px-3 py-2 text-[11px] text-foreground"
        >
          <p className="font-medium">Lifecycle events in omitted incomplete 5m interval (not snapped onto earlier candles):</p>
          <ul className="mt-1 space-y-0.5 font-mono text-[10px] text-muted-foreground">
            {annotations.calloutEvents.map(ev => (
              <li key={`${ev.kind}-${ev.exactTimestamp}`}>
                {ev.label}: {ev.exactTimestamp} · omitted [{ev.omittedIntervalStart} – {ev.omittedIntervalEnd}) ({ev.admittedMinutes}/5m admitted) — switch to 1m Execution for exact bar
              </li>
            ))}
          </ul>
        </div>
      )}
      {strategyCandle && (
        <p className="px-4 py-1.5 break-words font-mono text-xs" aria-label="Exact candle">
          5m {strategyCandle.phase === 'SIGNAL' ? 'Signal candle' : strategyCandle.phase === 'PRE_SIGNAL' ? 'Pre-signal' : 'Post-decision'} [{strategyCandle.interval_start} – {strategyCandle.interval_end}) · Available {strategyCandle.interval_end} · O {strategyCandle.open} · H {strategyCandle.high} · L {strategyCandle.low} · C {strategyCandle.close} · Volume {strategyCandle.volume === null ? 'UNAVAILABLE' : strategyCandle.volume + ' ' + view.units.volume_unit}
        </p>
      )}
      {candle && (
        <p className="px-4 py-1.5 break-words font-mono text-xs" aria-label="Exact candle">
          {candle.bucket_start} · O {candle.open} · H {candle.high} · L {candle.low} · C {candle.close} · Volume {candle.volume === null ? 'UNAVAILABLE' : candle.volume + ' ' + view.units.volume_unit}
        </p>
      )}
    </>
  );
}
