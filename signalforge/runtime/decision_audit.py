"""Explicit projections from strategy decisions to generic audit facts."""

from datetime import timedelta
from decimal import Decimal

from signalforge.domain.decision_facts import DecisionDiagnosticValue, StrategyDecisionFact
from signalforge.domain.identity import canonical_decimal
from signalforge.domain.market import CandleQuality
from signalforge.domain.provenance import StrategyIdentity
from signalforge.domain.strategy import StrategyEvaluation
from signalforge.runtime.btc_momentum_baseline_v0 import BtcMomentumBaselineDecision
from signalforge.runtime.eligibility import MarketDataFeedState
from signalforge.runtime.indicators import IndicatorContinuity
from signalforge.runtime.rsi_mean_reversion_v1 import RsiMeanReversionDecision
from signalforge.runtime.strategy import CompletedCandleStrategyContext
from signalforge.runtime.strategy_evaluator import StrategyEvaluatorResult

V1_DECISION_KIND = "intraday_momentum_v1.evaluation.v1"
RSI_MEAN_REVERSION_DECISION_KIND = "rsi_mean_reversion_v1.evaluation.v1"
BTC_MOMENTUM_BASELINE_DECISION_KIND = "btc_momentum_baseline_v0.evaluation.v1"
_DEFAULT_BTC_STRATEGY = StrategyIdentity("btc_momentum_baseline_v0", "0.1.0-experimental")


def project_v1_decision(
    evaluation: StrategyEvaluation | StrategyEvaluatorResult,
) -> StrategyDecisionFact:
    """Project accepted Strategy V1 diagnostics from domain or shared-runtime form."""

    if isinstance(evaluation, StrategyEvaluatorResult):
        evaluation = evaluation.evaluation
    return StrategyDecisionFact.create(
        instrument_id=evaluation.instrument_id,
        interval=evaluation.interval,
        strategy=StrategyIdentity("intraday_momentum_v1", "1.0.0"),
        decision_kind=V1_DECISION_KIND,
        qualified=evaluation.qualified,
        actionable=evaluation.actionable,
        reasons=tuple(reason.value for reason in evaluation.reasons),
        diagnostics={
            "adx_passed": evaluation.momentum.adx_passed,
            "macd_signal_positive": evaluation.momentum.macd_signal_positive,
            "momentum_passed": evaluation.momentum.passed,
            "rsi_passed": evaluation.momentum.rsi_passed,
            "setup_passed": evaluation.setup.passed,
            "trend_passed": evaluation.trend.passed,
        },
    )


def project_rsi_mean_reversion_decision(
    decision: RsiMeanReversionDecision,
) -> StrategyDecisionFact:
    """Project reference-strategy RSI diagnostics without V1-shaped fields."""

    return StrategyDecisionFact.create(
        instrument_id=decision.instrument_id,
        interval=decision.interval,
        strategy=StrategyIdentity("rsi_mean_reversion_v1", "1.0.0"),
        decision_kind=RSI_MEAN_REVERSION_DECISION_KIND,
        qualified=decision.qualified,
        actionable=decision.actionable,
        reasons=decision.reasons,
        diagnostics={
            "rsi14": None if decision.rsi14 is None else canonical_decimal(decision.rsi14),
            "rsi_ready": decision.rsi14 is not None,
        },
    )


def project_btc_momentum_decision(
    decision: BtcMomentumBaselineDecision,
    *,
    context: CompletedCandleStrategyContext,
    strategy: StrategyIdentity = _DEFAULT_BTC_STRATEGY,
) -> StrategyDecisionFact:
    """Project BTC Momentum baseline evaluation into StrategyDecisionFact (SF-451).

    Binds projected rationale and operands directly to the actual
    CompletedCandleStrategyContext, fails closed on any contradiction between
    context operands and decision outcomes/reasons, distinguishes unspecified
    feed state (None) from observed healthy feed (True), and preserves
    diagnostic-only MACD semantics without altering strategy rules.
    """

    if strategy.strategy_id != _DEFAULT_BTC_STRATEGY.strategy_id:
        raise ValueError(
            f"BTC momentum projection requires strategy_id "
            f"{_DEFAULT_BTC_STRATEGY.strategy_id!r}, got {strategy.strategy_id!r}"
        )
    candle = context.candle
    snapshot = context.indicators
    if (
        candle.instrument_id != decision.instrument_id
        or candle.interval != decision.interval
        or snapshot.instrument_id != decision.instrument_id
        or snapshot.interval != decision.interval
    ):
        raise ValueError("Evaluation context must match decision instrument and interval")

    ema9 = snapshot.ema9
    ema20 = snapshot.ema20
    ema50 = snapshot.ema50
    rsi14 = snapshot.rsi14
    adx14 = snapshot.adx14
    macd = snapshot.macd()

    timeframe_canonical = candle.interval.end - candle.interval.start == timedelta(minutes=5)
    quality_passed = candle.quality is CandleQuality.VALID
    indicators_ready = snapshot.ready
    continuity_healthy = context.continuity is IndicatorContinuity.HEALTHY
    warmup_passed = context.completed_regular_session_candles >= 250
    feed_healthy: bool | None = (
        None
        if context.feed_state is None
        else context.feed_state is MarketDataFeedState.HEALTHY
    )
    trend_passed = ema20 is not None and ema50 is not None and ema20 > ema50
    setup_passed = candle.close is not None and ema9 is not None and candle.close.value > ema9
    rsi_passed = rsi14 is not None and Decimal("58") <= rsi14 <= Decimal("65")
    adx_passed = adx14 is not None and adx14 > Decimal("22")

    reason_set = set(decision.reasons)
    expected_checks: tuple[tuple[str, bool, bool], ...] = (
        (
            "non_canonical_timeframe",
            not timeframe_canonical,
            "non_canonical_timeframe" in reason_set,
        ),
        ("invalid_candle_quality", not quality_passed, "invalid_candle_quality" in reason_set),
        ("indicators_not_ready", not indicators_ready, "indicators_not_ready" in reason_set),
        ("continuity_broken", not continuity_healthy, "continuity_broken" in reason_set),
        ("insufficient_warmup", not warmup_passed, "insufficient_warmup" in reason_set),
        ("feed_not_healthy", feed_healthy is False, "feed_not_healthy" in reason_set),
        ("trend_not_met", not trend_passed, "trend_not_met" in reason_set),
        ("setup_not_met", not setup_passed, "setup_not_met" in reason_set),
        ("rsi_not_met", not rsi_passed, "rsi_not_met" in reason_set),
        ("adx_not_met", not adx_passed, "adx_not_met" in reason_set),
    )
    for reason_name, expected_present, actual_present in expected_checks:
        if expected_present != actual_present:
            raise ValueError(
                f"Decision contradicts evaluation context on gate {reason_name!r}"
            )

    expected_qualified = trend_passed and setup_passed and rsi_passed and adx_passed
    expected_actionable = (
        expected_qualified
        and timeframe_canonical
        and quality_passed
        and indicators_ready
        and continuity_healthy
        and warmup_passed
        and (feed_healthy is not False)
    )
    if decision.qualified != expected_qualified or decision.actionable != expected_actionable:
        raise ValueError("Decision qualified/actionable outcome contradicts evaluation context")

    expected_macd_positive = None if macd.signal is None else macd.signal > 0
    if decision.macd_signal_positive != expected_macd_positive:
        raise ValueError("Decision macd_signal_positive contradicts evaluation context")

    diagnostics: dict[str, DecisionDiagnosticValue] = {
        "adx14": None if adx14 is None else canonical_decimal(adx14),
        "adx_passed": adx_passed,
        "candle_close": None if candle.close is None else canonical_decimal(candle.close.value),
        "completed_candles": context.completed_regular_session_candles,
        "continuity_healthy": continuity_healthy,
        "ema20": None if ema20 is None else canonical_decimal(ema20),
        "ema50": None if ema50 is None else canonical_decimal(ema50),
        "ema9": None if ema9 is None else canonical_decimal(ema9),
        "feed_healthy": feed_healthy,
        "indicators_ready": indicators_ready,
        "macd_diagnostic_only": True,
        "macd_histogram": (
            None if macd.histogram is None else canonical_decimal(macd.histogram)
        ),
        "macd_line": None if macd.line is None else canonical_decimal(macd.line),
        "macd_signal": None if macd.signal is None else canonical_decimal(macd.signal),
        "macd_signal_positive": decision.macd_signal_positive,
        "quality_passed": quality_passed,
        "rsi14": None if rsi14 is None else canonical_decimal(rsi14),
        "rsi_passed": rsi_passed,
        "setup_passed": setup_passed,
        "timeframe_canonical": timeframe_canonical,
        "trend_passed": trend_passed,
        "warmup_passed": warmup_passed,
    }
    return StrategyDecisionFact.create(
        instrument_id=decision.instrument_id,
        interval=decision.interval,
        strategy=strategy,
        decision_kind=BTC_MOMENTUM_BASELINE_DECISION_KIND,
        qualified=decision.qualified,
        actionable=decision.actionable,
        reasons=decision.reasons,
        diagnostics=diagnostics,
    )
