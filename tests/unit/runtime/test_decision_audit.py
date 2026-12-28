from datetime import UTC, datetime
from decimal import Decimal

import pytest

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
from signalforge.domain.strategy import (
    DecisionReason,
    MomentumResult,
    SetupResult,
    StrategyEvaluation,
    TrendResult,
)
from signalforge.domain.time import IST, CandleInterval
from signalforge.runtime.btc_momentum_baseline_v0 import BtcMomentumBaselineDecision
from signalforge.runtime.decision_audit import (
    BTC_MOMENTUM_BASELINE_DECISION_KIND,
    RSI_MEAN_REVERSION_DECISION_KIND,
    V1_DECISION_KIND,
    project_btc_momentum_decision,
    project_rsi_mean_reversion_decision,
    project_v1_decision,
)
from signalforge.runtime.eligibility import EvaluationGuardResult
from signalforge.runtime.rsi_mean_reversion_v1 import RsiMeanReversionDecision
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


def test_btc_momentum_projection_reuses_strategy_decision_fact_with_operands() -> None:
    btc_instrument = InstrumentId("DELTA:BTCUSD")
    btc_interval = CandleInterval(
        datetime(2026, 1, 1, 8, 55, tzinfo=UTC),
        datetime(2026, 1, 1, 9, 0, tzinfo=UTC),
    )
    decision = BtcMomentumBaselineDecision(
        instrument_id=btc_instrument,
        interval=btc_interval,
        qualified=True,
        actionable=True,
        reasons=(
            "qualified",
            "actionable",
            "macd_line=0.42",
            "macd_signal=0.31",
            "macd_histogram=0.11",
        ),
        macd_signal_positive=True,
    )
    snapshot = IndicatorSnapshot(
        instrument_id=btc_instrument,
        interval=btc_interval,
        calculation_version="indicators-v1",
        readings=(
            IndicatorReading(AdxRequirement(14), Decimal("24.8000")),
            IndicatorReading(EmaRequirement(20), Decimal("99.5000")),
            IndicatorReading(EmaRequirement(50), Decimal("98.2000")),
            IndicatorReading(EmaRequirement(9), Decimal("100.8000")),
            IndicatorReading(
                MacdRequirement(12, 26, 9),
                Decimal("0.4200"),
                Decimal("0.3100"),
                Decimal("0.1100"),
            ),
            IndicatorReading(RsiRequirement(14), Decimal("61.2500")),
        ),
    )

    fact = project_btc_momentum_decision(
        decision,
        snapshot=snapshot,
        candle_close=Decimal("101.4500"),
        completed_candles=250,
    )

    assert fact.decision_kind == BTC_MOMENTUM_BASELINE_DECISION_KIND
    assert fact.qualified is True
    assert fact.actionable is True
    diag = fact.diagnostic_mapping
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


def test_btc_momentum_projection_handles_failing_warmup_and_rejects_mismatched_snapshot() -> None:
    btc_instrument = InstrumentId("DELTA:BTCUSD")
    btc_interval = CandleInterval(
        datetime(2026, 1, 1, 8, 55, tzinfo=UTC),
        datetime(2026, 1, 1, 9, 0, tzinfo=UTC),
    )
    failing = BtcMomentumBaselineDecision(
        instrument_id=btc_instrument,
        interval=btc_interval,
        qualified=False,
        actionable=False,
        reasons=("indicators_not_ready", "insufficient_warmup", "rsi_not_met"),
        macd_signal_positive=None,
    )
    fact = project_btc_momentum_decision(failing)
    assert fact.qualified is False
    assert fact.actionable is False
    assert fact.diagnostic_mapping["indicators_ready"] is False
    assert fact.diagnostic_mapping["warmup_passed"] is False
    assert fact.diagnostic_mapping["rsi_passed"] is False
    assert fact.diagnostic_mapping["macd_diagnostic_only"] is True
    assert fact.diagnostic_mapping["macd_signal_positive"] is None

    other_snapshot = IndicatorSnapshot(
        instrument_id=INSTRUMENT,
        interval=INTERVAL,
        calculation_version="indicators-v1",
        readings=(IndicatorReading(RsiRequirement(14), Decimal("50")),),
    )
    with pytest.raises(ValueError, match="must match decision instrument and interval"):
        project_btc_momentum_decision(failing, snapshot=other_snapshot)
