"""Explicit projections from strategy decisions to generic audit facts."""

from decimal import Decimal

from signalforge.domain.decision_facts import DecisionDiagnosticValue, StrategyDecisionFact
from signalforge.domain.identity import canonical_decimal
from signalforge.domain.indicators import IndicatorSnapshot
from signalforge.domain.provenance import StrategyIdentity
from signalforge.domain.strategy import StrategyEvaluation
from signalforge.runtime.btc_momentum_baseline_v0 import BtcMomentumBaselineDecision
from signalforge.runtime.rsi_mean_reversion_v1 import RsiMeanReversionDecision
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
    snapshot: IndicatorSnapshot | None = None,
    candle_close: Decimal | None = None,
    completed_candles: int | None = None,
    strategy: StrategyIdentity = _DEFAULT_BTC_STRATEGY,
) -> StrategyDecisionFact:
    """Project BTC Momentum baseline evaluation into StrategyDecisionFact (SF-451).

    Reuses the existing strategy-neutral StrategyDecisionFact audit contract
    without altering BtcMomentumBaselineV0Strategy evaluation rules or outputs.
    MACD diagnostics are explicitly tagged as diagnostic-only.
    """

    reason_set = set(decision.reasons)
    diagnostics: dict[str, DecisionDiagnosticValue] = {
        "adx_passed": "adx_not_met" not in reason_set,
        "continuity_healthy": "continuity_broken" not in reason_set,
        "feed_healthy": "feed_not_healthy" not in reason_set,
        "indicators_ready": "indicators_not_ready" not in reason_set,
        "macd_diagnostic_only": True,
        "macd_signal_positive": decision.macd_signal_positive,
        "quality_passed": "invalid_candle_quality" not in reason_set,
        "rsi_passed": "rsi_not_met" not in reason_set,
        "setup_passed": "setup_not_met" not in reason_set,
        "timeframe_canonical": "non_canonical_timeframe" not in reason_set,
        "trend_passed": "trend_not_met" not in reason_set,
        "warmup_passed": "insufficient_warmup" not in reason_set,
    }
    if candle_close is not None:
        if not isinstance(candle_close, Decimal) or not candle_close.is_finite():
            raise ValueError("candle_close must be a finite Decimal")
        diagnostics["candle_close"] = canonical_decimal(candle_close)
    if completed_candles is not None:
        if type(completed_candles) is not int or completed_candles < 0:
            raise ValueError("completed_candles must be a non-negative integer")
        diagnostics["completed_candles"] = completed_candles
    if snapshot is not None:
        if (
            snapshot.instrument_id != decision.instrument_id
            or snapshot.interval != decision.interval
        ):
            raise ValueError("IndicatorSnapshot must match decision instrument and interval")
        macd = snapshot.macd()
        diagnostics.update(
            {
                "adx14": None if snapshot.adx14 is None else canonical_decimal(snapshot.adx14),
                "ema20": None if snapshot.ema20 is None else canonical_decimal(snapshot.ema20),
                "ema50": None if snapshot.ema50 is None else canonical_decimal(snapshot.ema50),
                "ema9": None if snapshot.ema9 is None else canonical_decimal(snapshot.ema9),
                "macd_histogram": (
                    None if macd.histogram is None else canonical_decimal(macd.histogram)
                ),
                "macd_line": None if macd.line is None else canonical_decimal(macd.line),
                "macd_signal": None if macd.signal is None else canonical_decimal(macd.signal),
                "rsi14": None if snapshot.rsi14 is None else canonical_decimal(snapshot.rsi14),
            }
        )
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
