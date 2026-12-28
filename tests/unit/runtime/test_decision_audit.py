from datetime import UTC, datetime
from decimal import Decimal

import pytest

from signalforge.config.btc_momentum_baseline_v0 import BtcMomentumBaselineV0Config
from signalforge.config.rsi_mean_reversion_v1 import RsiMeanReversionV1Config
from signalforge.domain.ids import InstrumentId
from signalforge.domain.indicators import (
    AdxRequirement,
    EmaRequirement,
    IndicatorReading,
    IndicatorSnapshot,
    MacdRequirement,
    RsiRequirement,
)
from signalforge.domain.market import CandleQuality, CompletedCandle
from signalforge.domain.money import Price
from signalforge.domain.provenance import StrategyIdentity
from signalforge.domain.strategy import (
    DecisionReason,
    MomentumResult,
    SetupResult,
    StrategyEvaluation,
    TrendResult,
)
from signalforge.domain.time import IST, CandleInterval
from signalforge.runtime.btc_momentum_baseline_v0 import (
    BtcMomentumBaselineDecision,
    BtcMomentumBaselineV0Strategy,
)
from signalforge.runtime.decision_audit import (
    BTC_MOMENTUM_BASELINE_DECISION_KIND,
    RSI_MEAN_REVERSION_DECISION_KIND,
    V1_DECISION_KIND,
    project_btc_momentum_decision,
    project_rsi_mean_reversion_decision,
    project_v1_decision,
)
from signalforge.runtime.eligibility import EvaluationGuardResult, MarketDataFeedState
from signalforge.runtime.indicators import IndicatorContinuity
from signalforge.runtime.rsi_mean_reversion_v1 import RsiMeanReversionDecision
from signalforge.runtime.strategy import CompletedCandleStrategyContext
from signalforge.runtime.strategy_evaluator import StrategyEvaluatorResult

INSTRUMENT = InstrumentId("NSE:DECISION")
INTERVAL = CandleInterval.five_minutes(datetime(2026, 10, 3, 10, 0, tzinfo=IST))


def test_v1_projection_preserves_historical_diagnostics() -> None:
    evaluation = StrategyEvaluation(
        instrument_id=INSTRUMENT,
        interval=INTERVAL,
        trend=TrendResult(True),
        momentum=MomentumResult(True, True, True, None),
        setup=SetupResult(True),
        qualified=True,
        actionable=True,
        reasons=(DecisionReason.QUALIFIED, DecisionReason.ACTIONABLE),
    )

    fact = project_v1_decision(evaluation)

    assert fact.decision_kind == V1_DECISION_KIND
    assert fact.qualified is True
    assert fact.actionable is True
    assert fact.reasons == ("qualified", "actionable")
    assert dict(fact.diagnostics) == {
        "adx_passed": True,
        "macd_signal_positive": None,
        "momentum_passed": True,
        "rsi_passed": True,
        "setup_passed": True,
        "trend_passed": True,
    }


def test_reference_projection_uses_decimal_text_without_v1_shape() -> None:
    decision = RsiMeanReversionDecision(
        instrument_id=INSTRUMENT,
        interval=INTERVAL,
        qualified=True,
        actionable=True,
        reasons=("rsi_below_threshold",),
        rsi14=Decimal("29.5000"),
    )

    fact = project_rsi_mean_reversion_decision(decision)

    assert fact.decision_kind == RSI_MEAN_REVERSION_DECISION_KIND
    assert dict(fact.diagnostics) == {"rsi14": "29.5", "rsi_ready": True}
    assert "trend_passed" not in fact.diagnostic_mapping


def test_reference_governance_status_remains_experimental() -> None:
    assert RsiMeanReversionV1Config().identify().status.value == "experimental"


def test_v1_projection_accepts_shared_runtime_result_without_changing_fact() -> None:
    evaluation = StrategyEvaluation(
        instrument_id=INSTRUMENT,
        interval=INTERVAL,
        trend=TrendResult(True),
        momentum=MomentumResult(True, True, True, None),
        setup=SetupResult(True),
        qualified=True,
        actionable=True,
        reasons=(DecisionReason.QUALIFIED, DecisionReason.ACTIONABLE),
    )
    runtime_result = StrategyEvaluatorResult(
        evaluation=evaluation,
        guard=EvaluationGuardResult(
            eligible=True,
            actionable=True,
            reasons=(),
        ),
    )

    assert project_v1_decision(runtime_result) == project_v1_decision(evaluation)


def _btc_context(
    *,
    close: Decimal = Decimal("101.4500"),
    ema9: Decimal | None = Decimal("100.8000"),
    ema20: Decimal | None = Decimal("99.5000"),
    ema50: Decimal | None = Decimal("98.2000"),
    rsi14: Decimal | None = Decimal("61.2500"),
    adx14: Decimal | None = Decimal("24.8000"),
    macd_line: Decimal | None = Decimal("0.4200"),
    macd_signal: Decimal | None = Decimal("0.3100"),
    macd_histogram: Decimal | None = Decimal("0.1100"),
    completed_candles: int = 250,
    continuity: IndicatorContinuity = IndicatorContinuity.HEALTHY,
    feed_state: MarketDataFeedState | None = MarketDataFeedState.HEALTHY,
    quality: CandleQuality = CandleQuality.VALID,
) -> CompletedCandleStrategyContext:
    btc_instrument = InstrumentId("DELTA:BTCUSD")
    btc_interval = CandleInterval(
        datetime(2026, 1, 1, 8, 55, tzinfo=UTC),
        datetime(2026, 1, 1, 9, 0, tzinfo=UTC),
    )
    candle = CompletedCandle(
        instrument_id=btc_instrument,
        interval=btc_interval,
        open=Price(Decimal("100.0000")),
        high=Price(Decimal("102.0000")),
        low=Price(Decimal("99.5000")),
        close=Price(close),
        volume=100,
        quality=quality,
        source="synthetic-test",
        source_event_count=1,
    )
    snapshot = IndicatorSnapshot(
        instrument_id=btc_instrument,
        interval=btc_interval,
        calculation_version="indicators-v1",
        readings=(
            IndicatorReading(AdxRequirement(14), adx14),
            IndicatorReading(EmaRequirement(20), ema20),
            IndicatorReading(EmaRequirement(50), ema50),
            IndicatorReading(EmaRequirement(9), ema9),
            IndicatorReading(MacdRequirement(12, 26, 9), macd_line, macd_signal, macd_histogram),
            IndicatorReading(RsiRequirement(14), rsi14),
        ),
    )
    return CompletedCandleStrategyContext(
        candle=candle,
        indicators=snapshot,
        continuity=continuity,
        completed_regular_session_candles=completed_candles,
        feed_state=feed_state,
    )


def test_btc_momentum_projection_from_real_evaluator_observed_feed_and_negative_macd() -> None:
    strategy = BtcMomentumBaselineV0Strategy(BtcMomentumBaselineV0Config())

    # 1. Observed healthy feed + positive MACD.
    ctx_healthy = _btc_context(feed_state=MarketDataFeedState.HEALTHY)
    decision_healthy = strategy.evaluate_completed_candle(ctx_healthy)
    fact_healthy = project_btc_momentum_decision(decision_healthy, context=ctx_healthy)

    assert fact_healthy.decision_kind == BTC_MOMENTUM_BASELINE_DECISION_KIND
    assert fact_healthy.qualified is True
    assert fact_healthy.actionable is True
    diag = fact_healthy.diagnostic_mapping
    assert diag["trend_passed"] is True
    assert diag["setup_passed"] is True
    assert diag["rsi_passed"] is True
    assert diag["adx_passed"] is True
    assert diag["warmup_passed"] is True
    assert diag["quality_passed"] is True
    assert diag["continuity_healthy"] is True
    assert diag["timeframe_canonical"] is True
    assert diag["feed_healthy"] is True
    assert diag["macd_diagnostic_only"] is True
    assert diag["macd_signal_positive"] is True
    assert diag["ema9"] == "100.8"
    assert diag["rsi14"] == "61.25"
    assert diag["adx14"] == "24.8"
    assert diag["macd_line"] == "0.42"
    assert diag["candle_close"] == "101.45"
    assert diag["completed_candles"] == 250

    # 2. Missing/unspecified feed (None != healthy proof) + negative MACD (diagnostic-only).
    ctx_no_feed = _btc_context(
        feed_state=None,
        macd_line=Decimal("-0.5000"),
        macd_signal=Decimal("-0.2500"),
        macd_histogram=Decimal("-0.2500"),
    )
    decision_no_feed = strategy.evaluate_completed_candle(ctx_no_feed)
    fact_no_feed = project_btc_momentum_decision(decision_no_feed, context=ctx_no_feed)
    assert fact_no_feed.qualified is True
    assert fact_no_feed.actionable is True
    assert fact_no_feed.diagnostic_mapping["feed_healthy"] is None
    assert fact_no_feed.diagnostic_mapping["macd_diagnostic_only"] is True
    assert fact_no_feed.diagnostic_mapping["macd_signal_positive"] is False
    assert fact_no_feed.diagnostic_mapping["macd_signal"] == "-0.25"


def test_btc_momentum_projection_qualified_nonactionable_and_threshold_boundaries() -> None:
    strategy = BtcMomentumBaselineV0Strategy(BtcMomentumBaselineV0Config())

    # Qualified but non-actionable: exact inclusive RSI boundary (58) + warmup 249 + degraded feed.
    ctx_qna = _btc_context(
        rsi14=Decimal("58"),
        adx14=Decimal("22.0001"),
        completed_candles=249,
        feed_state=MarketDataFeedState.STALE,
    )
    dec_qna = strategy.evaluate_completed_candle(ctx_qna)
    fact_qna = project_btc_momentum_decision(dec_qna, context=ctx_qna)
    assert fact_qna.qualified is True
    assert fact_qna.actionable is False
    assert fact_qna.diagnostic_mapping["rsi_passed"] is True
    assert fact_qna.diagnostic_mapping["adx_passed"] is True
    assert fact_qna.diagnostic_mapping["warmup_passed"] is False
    assert fact_qna.diagnostic_mapping["feed_healthy"] is False

    # Strict threshold boundaries: RSI 65 passes; ADX == 22 fails (strict > 22).
    ctx_boundary_fail = _btc_context(rsi14=Decimal("65"), adx14=Decimal("22"))
    dec_boundary_fail = strategy.evaluate_completed_candle(ctx_boundary_fail)
    fact_boundary_fail = project_btc_momentum_decision(
        dec_boundary_fail, context=ctx_boundary_fail
    )
    assert fact_boundary_fail.qualified is False
    assert fact_boundary_fail.actionable is False
    assert fact_boundary_fail.diagnostic_mapping["rsi_passed"] is True
    assert fact_boundary_fail.diagnostic_mapping["adx_passed"] is False


def test_btc_momentum_projection_rejects_contradictions_and_wrong_identity() -> None:
    strategy = BtcMomentumBaselineV0Strategy(BtcMomentumBaselineV0Config())
    ctx_actionable = _btc_context()
    dec_actionable = strategy.evaluate_completed_candle(ctx_actionable)

    # Contradictory warmup operand (completed_candles=0 paired with actionable decision).
    with pytest.raises(ValueError, match="contradicts evaluation context"):
        project_btc_momentum_decision(dec_actionable, context=_btc_context(completed_candles=0))

    # Contradictory RSI operand (RSI=40 paired with actionable decision).
    with pytest.raises(ValueError, match="contradicts evaluation context"):
        project_btc_momentum_decision(dec_actionable, context=_btc_context(rsi14=Decimal("40")))

    # Contradictory MACD sign.
    with pytest.raises(ValueError, match="contradicts evaluation context"):
        project_btc_momentum_decision(
            dec_actionable,
            context=_btc_context(macd_signal=Decimal("-0.1")),
        )

    # Same-sign substituted numeric MACD value rejected fail-closed (REV04).
    with pytest.raises(ValueError, match="contradicts evaluation context"):
        project_btc_momentum_decision(
            dec_actionable,
            context=_btc_context(macd_signal=Decimal("0.5000")),
        )

    # Wrong strategy_id rejected.
    with pytest.raises(ValueError, match="exact strategy identity"):
        project_btc_momentum_decision(
            dec_actionable,
            context=ctx_actionable,
            strategy=StrategyIdentity("rsi_mean_reversion_v1", "1.0.0"),
        )

    # Wrong BTC strategy_version rejected fail-closed (REV04).
    with pytest.raises(ValueError, match="exact strategy identity"):
        project_btc_momentum_decision(
            dec_actionable,
            context=ctx_actionable,
            strategy=StrategyIdentity("btc_momentum_baseline_v0", "0.2.0"),
        )

    # Mismatched instrument/interval rejected.
    other_decision = BtcMomentumBaselineDecision(
        instrument_id=INSTRUMENT,
        interval=INTERVAL,
        qualified=False,
        actionable=False,
        reasons=("trend_not_met",),
        macd_signal_positive=None,
    )
    with pytest.raises(ValueError, match="must match decision instrument and interval"):
        project_btc_momentum_decision(other_decision, context=ctx_actionable)
