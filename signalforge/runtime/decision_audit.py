"""Explicit projections from strategy decisions to generic audit facts."""

from datetime import timedelta
from decimal import Decimal

from signalforge.config.btc_momentum_baseline_v0 import BtcMomentumBaselineV0Config
from signalforge.domain.decision_facts import DecisionDiagnosticValue, StrategyDecisionFact
from signalforge.domain.identity import canonical_decimal
from signalforge.domain.market import CandleQuality
from signalforge.domain.provenance import StrategyIdentity
from signalforge.domain.strategy import StrategyEvaluation
from signalforge.runtime.btc_momentum_baseline_v0 import (
    BtcMomentumBaselineDecision,
    BtcMomentumBaselineV0Strategy,
)
from signalforge.runtime.eligibility import MarketDataFeedState
from signalforge.runtime.indicators import IndicatorContinuity
from signalforge.runtime.rsi_mean_reversion_v1 import RsiMeanReversionDecision
from signalforge.runtime.strategy import CompletedCandleStrategyContext
from signalforge.runtime.strategy_evaluator import StrategyEvaluatorResult

V1_DECISION_KIND = "intraday_momentum_v1.evaluation.v1"
RSI_MEAN_REVERSION_DECISION_KIND = "rsi_mean_reversion_v1.evaluation.v1"
BTC_MOMENTUM_BASELINE_DECISION_KIND = "btc_momentum_baseline_v0.evaluation.v1"
_DEFAULT_BTC_EVALUATOR = BtcMomentumBaselineV0Strategy(BtcMomentumBaselineV0Config())
_DEFAULT_BTC_STRATEGY = _DEFAULT_BTC_EVALUATOR.identity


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

    Re-evaluates ``context`` through the canonical BTC Momentum baseline
    evaluator and fails closed on any discrepancy in strategy identity/version,
    outcomes, gate reasons, or numeric MACD reasons. Distinguishes unspecified
    feed state (``None``) from observed healthy feed (``True``) and preserves
    diagnostic-only MACD semantics without altering strategy rules.

    Note: Matching decision outcomes and reasons proves consistency between
    ``decision`` and ``context``; callers remain responsible for trusted
    capture of the original evaluation context for operands not encoded inside
    ``BtcMomentumBaselineDecision``.
    """

    if strategy != _DEFAULT_BTC_STRATEGY:
        raise ValueError(
            f"BTC momentum projection requires exact strategy identity "
            f"{_DEFAULT_BTC_STRATEGY!r}, got {strategy!r}"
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

    expected_decision = _DEFAULT_BTC_EVALUATOR.evaluate_completed_candle(context)
    if decision != expected_decision:
        raise ValueError(
            "Decision contradicts evaluation context (outcomes, gate reasons, or MACD values)"
        )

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
