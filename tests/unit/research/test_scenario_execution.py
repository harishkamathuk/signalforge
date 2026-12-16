"""SF-258 synthetic-only scenario engine and strict-lane isolation checks."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from signalforge.config.btc_momentum_baseline_v0 import BtcMomentumBaselineV0Config
from signalforge.config.strategy_registry import (
    StrategyRegistration,
    StrategyRegistry,
    StrategySelection,
)
from signalforge.domain.armed import ExpiryReason
from signalforge.domain.ids import InstrumentId
from signalforge.domain.money import Price
from signalforge.domain.time import CandleInterval
from signalforge.research.btc_raw_diagnostic_input import RawDiagnosticSource
from signalforge.research.historical_bars import (
    HistoricalBarDataset,
    HistoricalPriceBasis,
    load_historical_bar_fixture,
)
from signalforge.research.historical_execution import (
    CONTINUOUS_HISTORICAL_SESSION_POLICY,
    HistoricalBarExecutionRunner,
    HistoricalContinuationPolicy,
    HistoricalExecutionAssumptionProfile,
    HistoricalTerminalState,
)
from signalforge.research.historical_grid import HistoricalBarGrid
from signalforge.research.scenario_execution import (
    ScenarioAssumptionSet,
    ScenarioMethodStatus,
    ScenarioMode,
    ScenarioResearchRequest,
    ScenarioResearchRunner,
    ScenarioResourcePolicy,
    VersionedRule,
    _step,
    _Work,
)
from signalforge.runtime.btc_momentum_baseline_v0 import (
    BtcMomentumBaselineDecision,
    BtcMomentumBaselineV0Strategy,
)
from signalforge.runtime.strategy import (
    ArmedPolicyIntent,
    ArmedSetupView,
    CompletedCandleStrategyContext,
    PositionEconomics,
    PriceBarrierDirection,
    PriceBarrierIntent,
    StrategyEntryFillView,
)

BTC = InstrumentId("DELTA:BTCUSD")
SEL = StrategySelection("btc_momentum_baseline_v0", "0.1.0-experimental", {})
EXAMPLE = Path(__file__).resolve().parents[3] / (
    "examples/research/historical-bars-one-session.json"
)
START = datetime(2026, 11, 1, 2, 55, tzinfo=UTC)
MINUTES = 260 * 5


class _SignalAt(BtcMomentumBaselineV0Strategy):
    """Test-only signal timing; all entry and post-fill policy remains strategy-owned."""

    def __init__(self, counts: tuple[int, ...]) -> None:
        super().__init__(BtcMomentumBaselineV0Config())
        self.counts = counts

    def evaluate_completed_candle(
        self, context: CompletedCandleStrategyContext,
    ) -> BtcMomentumBaselineDecision:
        actionable = context.completed_regular_session_candles in self.counts
        return BtcMomentumBaselineDecision(
            context.candle.instrument_id, context.candle.interval,
            actionable, actionable,
            ("synthetic_signal",) if actionable else ("synthetic_no_signal",),
            None,
        )


def _source(*, overrides: dict[int, tuple[str, str, str, str]] | None = None
            ) -> RawDiagnosticSource:
    legacy = load_historical_bar_fixture(EXAMPLE)
    original = legacy.bars[0]
    prices = overrides or {}
    bars = []
    for offset in range(MINUTES):
        at = START + timedelta(minutes=offset)
        o, h, low, c = prices.get(offset, ("100", "100.05", "99.95", "100"))
        bars.append(replace(
            original, instrument_id=BTC,
            interval=CandleInterval(at, at + timedelta(minutes=1)),
            open=Price(Decimal(o)), high=Price(Decimal(h)),
            low=Price(Decimal(low)), close=Price(Decimal(c)),
            provider_timestamp_raw=at.isoformat(), provider_timestamp_interpreted=at,
        ))
    manifest = replace(
        legacy.manifest, instrument_id=BTC,
        requested_instrument="BTCUSD", resolved_provider_instrument="BTCUSD",
        expected_session_dates=(),
        price_basis=HistoricalPriceBasis.TRADED,
        limitations=("UNQUALIFIED_HISTORICAL_METADATA", "SYNTHETIC_TEST_ONLY"),
        grid=HistoricalBarGrid(
            "scenario-synthetic", "1",
            (CandleInterval(START, START + timedelta(minutes=MINUTES)),),
        ),
        requested_start=START, requested_end=START + timedelta(minutes=MINUTES),
        returned_start=START, returned_end=START + timedelta(minutes=MINUTES),
        raw_row_count=MINUTES, canonical_row_count=MINUTES,
        missing_interval_count=0, duplicate_observation_count=0,
        corrupt_rejected_count=0,
    )
    return RawDiagnosticSource(
        HistoricalBarDataset(manifest, tuple(bars)), "synthetic-sf258",
    )


def _request(source: RawDiagnosticSource, *,
             profile: HistoricalExecutionAssumptionProfile | None = None,
             budgets: ScenarioResourcePolicy | None = None,
             fixture_identity: str = "synthetic-default-shape") -> ScenarioResearchRequest:
    return ScenarioResearchRequest(
        mode=ScenarioMode.SCENARIO_RESEARCH, source=source,
        strategy_selection=SEL, engine_calculation_version="synthetic-engine-v1",
        assumptions=ScenarioAssumptionSet.btc_ohlc_path_v1(),
        profile=profile or HistoricalExecutionAssumptionProfile.reference_raw(),
        resources=budgets or ScenarioResourcePolicy(
            "FINITE_FAIL_CLOSED", "1.0.0", 100, 1000, 1000, 1000, 1,
        ),
        is_start=START + timedelta(minutes=1250),
        oos_start=START + timedelta(minutes=1255),
        measured_end=START + timedelta(minutes=MINUTES),
        repository_revision="synthetic-test-code",
        synthetic_fixture_identity=fixture_identity,
    )


def _runner(*signals: int) -> ScenarioResearchRunner:
    registry = StrategyRegistry((
        StrategyRegistration(SEL.strategy_id, SEL.strategy_version,
                             lambda params: _SignalAt(tuple(signals))),
    ))
    return ScenarioResearchRunner(registry=registry)


def test_assumptions_explicit_versioned_and_unknown_rejected():
    assumptions = ScenarioAssumptionSet.btc_ohlc_path_v1()
    assert len(assumptions.semantic_hash) == 64
    assert len([assumptions.mapping()[k] for k in (
        "price_path_rule", "event_tie_policy", "gap_policy",
        "time_boundary_policy", "fill_application_policy",
    )]) == 5
    with pytest.raises(ValueError, match="Unknown or contradictory"):
        replace(assumptions, event_tie_policy=VersionedRule(
            "REJECT_SAME_LEVEL_TIE_V1", "2.0.0",
        ))
    with pytest.raises(ValueError, match="finite"):
        ScenarioResourcePolicy("FINITE_FAIL_CLOSED", "1.0.0", 0, 100, 100, 100, 1)
    with pytest.raises(ValueError, match="max_states=1"):
        ScenarioResourcePolicy("FINITE_FAIL_CLOSED", "1.0.0", 100, 100, 100, 100, 2)
    with pytest.raises(ValueError, match="SCENARIO_RESEARCH"):
        replace(_request(_source()), mode="RAW_DIAGNOSTIC")


def test_replay_identity_and_budget_sensitive_run_id(tmp_path: Path):
    source = _source()
    req = _request(source)
    first = _runner(251).run(req)
    second = _runner(251).run(req)
    assert first.mapping() == second.mapping()
    assert first.result_id == second.result_id
    assert first.manifest.run_id == second.manifest.run_id
    assert first.execution_valid is False
    assert first.point_metrics_allowed is False
    assert first.method_status is ScenarioMethodStatus.INCONCLUSIVE
    smaller = replace(req, resources=replace(req.resources, max_bars=101))
    assert _runner(251).run(smaller).manifest.run_id != first.manifest.run_id
    out = tmp_path / "scenario.json"
    first.write_new(out)
    original = out.read_bytes()
    with pytest.raises(FileExistsError):
        first.write_new(out)
    assert out.read_bytes() == original
    assert b"SCENARIO_CONDITIONED" in original


@pytest.mark.parametrize("profile", [
    HistoricalExecutionAssumptionProfile.reference_raw(),
    HistoricalExecutionAssumptionProfile.adverse_raw(),
])
def test_entry_target_stop_assumed_order_and_raw_profile(profile):
    # Signal at count=251 (minute 1254). Next minute rising first reaches
    # trigger, then target, then low. Both reachability orders are assumptions.
    prices = {1255: ("100", "105", "98", "100")}
    result = _runner(251).run(_request(_source(overrides=prices), profile=profile))
    closed = [x for x in result.outcomes if x.state == "CLOSED"]
    assert len(closed) == 1
    assert closed[0].reason == "TARGET"
    assert closed[0].holding_span_1m_buckets == 1
    assert closed[0].r is not None and closed[0].r > 0
    assert any(x.action == "ENTRY" and x.assumed for x in result.trace)
    assert any(x.action == "TARGET" and x.assumed for x in result.trace)
    assert result.execution_valid is False


def test_expiry_before_new_signal_and_no_retroactive_bar_reuse():
    # First setup stays unfilled through all five following minutes.
    # Fresh signal at completed 5m boundary arms after old expiry; only
    # minute 1260 (not 1259) can trigger the new setup.
    prices = {i: ("100", "100.05", "100", "100") for i in range(1255, 1260)}
    prices[1260] = ("100.2", "100.4", "100.1", "100.2")
    result = _runner(251, 252).run(_request(_source(overrides=prices)))
    assert any(x.state == "EXPIRED" and x.reason == "VALIDITY_WINDOW_END"
               for x in result.outcomes)
    assert any(x.entry_bucket == START + timedelta(minutes=1260)
               for x in result.outcomes)
    assert all(x.entry_bucket != START + timedelta(minutes=1259)
               for x in result.outcomes)


def test_open_blocks_next_signal_and_persists_at_dataset_end():
    prices = {i: ("100.2", "100.21", "100.1", "100.2")
              for i in range(1255, MINUTES)}
    result = _runner(251, 252).run(_request(_source(overrides=prices)))
    assert len(result.outcomes) == 1
    assert result.outcomes[0].state == "OPEN"
    assert result.outcomes[0].exit_bucket is None


def test_preentry_invalidation_before_entry_on_declared_path():
    # Gap at the observed open invalidates before later hypothetical high.
    prices = {1255: ("98", "101", "97.9", "100")}
    result = _runner(251).run(_request(_source(overrides=prices)))
    assert any(x.state == "EXPIRED" and x.reason == "PRE_ENTRY_INVALIDATION"
               for x in result.outcomes)
    assert all(x.entry_price is None for x in result.outcomes)


def test_budgets_fail_closed_and_cannot_publish_partial_economics():
    prices = {1255: ("100", "105", "98", "100")}
    req = _request(_source(overrides=prices))
    limited = replace(req, resources=replace(req.resources, max_events=1))
    result = _runner(251).run(limited)
    assert result.failure is not None and "BUDGET_EXHAUSTED" in result.failure
    assert result.outcomes == ()
    assert result.trace == ()
    assert result.point_metrics_allowed is False
    assert result.failure_bucket is not None


def test_strict_runner_namespace_and_default_unchanged():
    source = _source()
    req = _request(source)
    scenario = _runner(251).run(req)
    strict = HistoricalBarExecutionRunner().run(
        source.dataset, strategy_selection=SEL,
        engine_calculation_version="synthetic-engine-v1", tick_schedule=None,
        execution_profile=HistoricalExecutionAssumptionProfile.reference_raw(),
        market_session_policy=CONTINUOUS_HISTORICAL_SESSION_POLICY,
        raw_source=source, measurement_start=req.is_start,
    )
    assert strict.execution_valid is False
    assert strict.simulator_calculation_version != (
        scenario.manifest.mapping()["mode_and_schema"]["simulator"]
    )
    assert strict.result_id != scenario.result_id

class _EarlyCutoff(_SignalAt):
    """Test-only strategy shape with a known early entry cutoff."""

    def armed_policy(self, signal, setup: ArmedSetupView) -> ArmedPolicyIntent:
        del signal
        return ArmedPolicyIntent(
            strategy_entry_cutoff_at=setup.armed_at + timedelta(minutes=2),
        )


class _ExtendedTarget(_SignalAt):
    """Test-only alternative post-fill economics, never a BTC production rule."""

    def post_fill_economics(
        self, fill: StrategyEntryFillView, setup: ArmedSetupView
    ) -> PositionEconomics:
        return PositionEconomics(
            stop_price=setup.stop_price,
            raw_target_price=Price(
                fill.fill_price.value
                + Decimal("3") * (fill.fill_price.value - setup.stop_price.value)
            ),
        )


def test_three_distinct_strategy_shapes_reuse_scenario_contract():
    """ADR-008: BTC, cutoff and independent economics share generic state mechanics."""
    source = _source(overrides={1255: ("100", "100.4", "99.9", "100")})
    request = _request(source)
    baseline = _runner(251).run(replace(
        request, synthetic_fixture_identity="synthetic-btc-baseline-251",
    ))
    early = ScenarioResearchRunner(registry=StrategyRegistry((
        StrategyRegistration(
            SEL.strategy_id, SEL.strategy_version,
            lambda params: _EarlyCutoff((251,)),
        ),
    ))).run(replace(
        request, synthetic_fixture_identity="synthetic-early-cutoff-251",
    ))
    extended = ScenarioResearchRunner(registry=StrategyRegistry((
        StrategyRegistration(
            SEL.strategy_id, SEL.strategy_version,
            lambda params: _ExtendedTarget((251,)),
        ),
    ))).run(replace(
        request, synthetic_fixture_identity="synthetic-extended-target-251",
    ))
    assert len({
        baseline.manifest.run_id, early.manifest.run_id, extended.manifest.run_id,
    }) == 3
    assert any(o.reason == "TARGET" for o in baseline.outcomes)
    assert any(o.reason == "TARGET" for o in extended.outcomes) is False
    assert early.execution_valid is False
    assert all(o.mapping()["certainty"] == "SCENARIO_CONDITIONED"
               for o in baseline.outcomes + extended.outcomes)


def test_armed_time_cutoff_at_minute_boundary_is_determinate():
    source = _source(overrides={
        1255: ("100", "100", "100", "100"),
        1256: ("100", "100", "100", "100"),
        1257: ("100", "101", "99.5", "100"),
    })
    registry = StrategyRegistry((
        StrategyRegistration(SEL.strategy_id, SEL.strategy_version,
                             lambda params: _EarlyCutoff((251,))),
    ))
    result = ScenarioResearchRunner(registry=registry).run(_request(source))
    assert any(x.reason == "STRATEGY_CUTOFF" for x in result.outcomes)
    assert all(x.entry_price is None for x in result.outcomes)


def test_terminal_resource_budget_never_exposes_partial_economics():
    # Exactly one completed expiry at dataset end must be counted before publication.
    source = _source()
    request = _request(source, budgets=ScenarioResourcePolicy(
        "FINITE_FAIL_CLOSED", "1.0.0", 100, 1000, 1, 1000, 1,
    ))
    first = _runner(259, 260).run(request)
    assert first.failure is not None and first.failure.startswith("BUDGET_EXHAUSTED")
    assert first.outcomes == ()
    assert first.trace == ()
    assert first.failure_bucket is not None


def test_source_and_mode_negative_gates():
    source = _source()
    request = _request(source)
    with pytest.raises(ValueError, match="frozen BTC baseline"):
        replace(request, strategy_selection=StrategySelection(
            "intraday_momentum_v1", "1.0.0", {},
        ))
    with pytest.raises(ValueError, match="RAW"):
        replace(request, profile=HistoricalExecutionAssumptionProfile.zero())
    with pytest.raises(ValueError, match="Unaudited raw source"):
        replace(source, source_diagnostic_id="unverified")


def test_verified_replay_keeps_synthetic_study_inconclusive():
    result = _runner(251).run_verified(_request(_source()))
    assert result.replay_verified is True
    assert result.method_status is ScenarioMethodStatus.INCONCLUSIVE
    assert result.point_metrics_allowed is False

class _MidMinuteCutoff(_SignalAt):
    """Synthetic policy shape with intentionally unorderable minute cutoff."""

    def armed_policy(self, signal, setup: ArmedSetupView) -> ArmedPolicyIntent:
        del signal
        return ArmedPolicyIntent(
            strategy_entry_cutoff_at=setup.armed_at + timedelta(seconds=90),
        )


def test_post_fill_stop_and_observed_open_gap_stop_use_selected_sell_profile():
    entry_and_stop = _source(overrides={
        1255: ("100", "100.2", "99.9", "100"),
    })
    ordinary = _runner(251).run(_request(entry_and_stop))
    stops = [out for out in ordinary.outcomes if out.reason == "STOP"]
    assert len(stops) == 1
    assert stops[0].holding_span_1m_buckets == 1
    assert stops[0].r is not None and stops[0].r < 0

    entry_then_gap = _source(overrides={
        1255: ("100.2", "100.21", "100.1", "100.2"),
        1256: ("99.8", "100.3", "99.7", "100"),
    })
    adverse = _runner(251).run(_request(
        entry_then_gap, profile=HistoricalExecutionAssumptionProfile.adverse_raw(),
    ))
    gap_stop = [out for out in adverse.outcomes if out.reason == "STOP"]
    assert len(gap_stop) == 1
    assert gap_stop[0].exit_price == Decimal("99.7002")
    assert gap_stop[0].holding_span_1m_buckets == 2
    assert all(out.mapping()["certainty"] == "SCENARIO_CONDITIONED"
               for out in gap_stop)


def test_unorderable_inminute_cutoff_fails_closed_without_point_economics():
    source = _source()
    registry = StrategyRegistry((
        StrategyRegistration(
            SEL.strategy_id, SEL.strategy_version,
            lambda params: _MidMinuteCutoff((251,)),
        ),
    ))
    result = ScenarioResearchRunner(registry=registry).run(_request(source))
    assert result.failure is not None
    assert result.failure.startswith("SCENARIO_UNSUPPORTED")
    assert result.unsupported == 1
    assert result.outcomes == ()
    assert result.trace == ()
    assert result.failure_bucket == START + timedelta(minutes=1256)


def test_missing_source_and_invalid_ohlc_fail_closed():
    source = _source()
    with pytest.raises(ValueError, match="high must be at least"):
        replace(source.dataset.bars[0], high=Price(Decimal("90")))
    bars = source.dataset.bars[:1255] + source.dataset.bars[1256:]
    manifest = replace(
        source.dataset.manifest, raw_row_count=MINUTES - 1,
        canonical_row_count=MINUTES - 1, missing_interval_count=1,
    )
    corrupt = RawDiagnosticSource(
        HistoricalBarDataset(manifest, bars), "synthetic-sf258-missing",
    )
    result = _runner(251).run(_request(corrupt))
    assert result.failure is not None and result.failure.startswith("SOURCE_INVALID")
    assert result.method_status is ScenarioMethodStatus.INVALID
    assert not result.point_metrics_allowed


def test_dataset_end_armed_and_cross_midnight_open_are_conditional():
    source = _source(overrides={
        i: ("100.2", "100.21", "100.1", "100.2")
        for i in range(1255, MINUTES)
    })
    open_result = _runner(251).run(_request(source))
    final_open = [o for o in open_result.outcomes if o.state == "OPEN"]
    assert len(final_open) == 1
    assert final_open[0].entry_bucket is not None
    assert final_open[0].entry_bucket.date() != source.dataset.bars[-1].interval.start.date()
    assert final_open[0].exit_bucket is None

    armed_result = _runner(260).run(_request(_source()))
    assert [o.state for o in armed_result.outcomes] == ["ARMED"]
    assert armed_result.outcomes[0].entry_bucket is None
    assert armed_result.point_metrics_allowed is False


def test_outcome_limit_accepts_exact_capacity_and_rejects_next_outcome():
    """A full capacity is allowed; only an additional outcome exhausts the run."""
    prices = {
        1255: ("100", "105", "98", "100"),
        1260: ("100", "105", "98", "100"),
    }
    source = _source(overrides=prices)
    request = _request(source, budgets=ScenarioResourcePolicy(
        "FINITE_FAIL_CLOSED", "1.0.0", 100, 1000, 1, 1000, 1,
    ))
    at_capacity = _runner(251).run(request)
    assert at_capacity.failure is None
    assert len(at_capacity.outcomes) == 1
    assert at_capacity.outcomes[0].state == "CLOSED"
    assert at_capacity.attempted_outcome_count == 1
    assert at_capacity.point_metrics_allowed is False

    overflow = _runner(251, 252).run(request)
    assert overflow.failure is not None
    assert overflow.failure.startswith("BUDGET_EXHAUSTED")
    assert overflow.outcomes == ()
    assert overflow.trace == ()
    assert overflow.attempted_outcome_count == 2
    assert overflow.failure_bucket == START + timedelta(minutes=1260)


@pytest.mark.parametrize("entered", [False, True])
def test_failure_retains_active_opportunity_and_last_complete_source(entered):
    """No partial economics, but a failed active state remains reproducible."""
    prices = {
        i: (("100.2", "100.21", "100.1", "100.2") if entered
            else ("100", "100.05", "100", "100"))
        for i in range(1255, MINUTES)
    }
    source = _source(overrides=prices)
    request = _request(source, budgets=ScenarioResourcePolicy(
        "FINITE_FAIL_CLOSED", "1.0.0", 8, 1000, 1000, 1000, 1,
    ))
    first = _runner(251).run(request)
    second = _runner(251).run(request)
    assert first.failure is not None and first.failure.startswith("BUDGET_EXHAUSTED")
    assert first.outcomes == ()
    assert first.trace == ()
    assert first.blocked_decisions == ()
    assert first.failure_opportunity_id
    assert first.failure_signal_interval_start == START + timedelta(minutes=1250)
    assert first.last_complete_bucket == START + timedelta(minutes=1257)
    assert first.failure_bucket == START + timedelta(minutes=1258)
    assert first.terminal_active_state == ("OPEN" if entered else "ARMED")
    assert first.mapping() == second.mapping()
    assert first.result_id == second.result_id


def test_blocked_completed_candle_decisions_are_separately_auditable():
    """A blocked signal neither disappears nor arms a competing setup."""
    prices = {
        i: ("100.2", "100.21", "100.1", "100.2")
        for i in range(1255, MINUTES)
    }
    result = _runner(251, 252).run(_request(_source(overrides=prices)))
    assert result.failure is None
    assert len(result.outcomes) == 1
    assert result.outcomes[0].state == "OPEN"
    assert result.blocked_actionable_count == 1
    assert len(result.blocked_decisions) == 1
    blocked = result.blocked_decisions[0]
    assert blocked.interval_start == START + timedelta(minutes=1255)
    assert blocked.interval_end == START + timedelta(minutes=1260)
    assert blocked.blocking_state == "OPEN"
    assert blocked.blocking_opportunity_id == result.outcomes[0].opportunity_id
    assert result.mapping()["blocked_decisions"] == [blocked.mapping()]
    assert result.execution_valid is False
def test_scenario_output_refuses_protected_data_root_and_symlink(tmp_path: Path):
    """Neither direct nor resolved aliases may write into SF-088 evidence trees."""
    result = _runner(251).run(_request(_source()))
    protected = tmp_path / ".signalforge-data" / "evidence"
    protected.mkdir(parents=True)
    with pytest.raises(ValueError, match="protected evidence trees"):
        result.write_new(protected / "scenario.json")
    assert not (protected / "scenario.json").exists()

    alias = tmp_path / "evidence-alias"
    alias.symlink_to(protected, target_is_directory=True)
    with pytest.raises(ValueError, match="protected evidence trees"):
        result.write_new(alias / "scenario.json")
    assert not (protected / "scenario.json").exists()

    ordinary = tmp_path / "permitted-scenario.json"
    result.write_new(ordinary)
    assert ordinary.is_file()


def test_protected_style_bars_cannot_become_synthetic_by_relabeling():
    """Construct a metadata-only Delta analogue; never load protected archives."""
    source = _source()
    protected_manifest = replace(
        source.dataset.manifest,
        provider="delta_exchange_india",
        acquisition_adapter="sf095-protected-first-pass-read-only",
        limitations=("UNQUALIFIED_HISTORICAL_METADATA",),
    )
    provider_bars = tuple(
        replace(bar, source_provider="delta_exchange_india")
        for bar in source.dataset.bars
    )
    disguised = RawDiagnosticSource(
        HistoricalBarDataset(protected_manifest, provider_bars),
        "synthetic-masquerading-as-protected",
    )
    # The raw-source wrapper permits this diagnostic prefix; the scenario
    # request must independently check actual fixture provenance fields.
    with pytest.raises(ValueError, match="test-only fixture source provenance"):
        _request(disguised)

    unmarked = RawDiagnosticSource(
        replace(source.dataset, manifest=replace(
            source.dataset.manifest,
            limitations=("UNQUALIFIED_HISTORICAL_METADATA",),
        )),
        "synthetic-without-test-marker",
    )
    with pytest.raises(ValueError, match="test-only fixture source provenance"):
        _request(unmarked)


def test_strict_expiry_order_discrepancy_isolated_from_scenario_boundary():
    """Strict blocks a fresh 5m decision before expiring the old setup; scenario does not."""
    prices = {i: ("100", "100.05", "100", "100") for i in range(1255, 1260)}
    prices[1260] = ("100.2", "100.4", "100.1", "100.2")
    source = _source(overrides=prices)
    request = _request(source)
    registry = StrategyRegistry((
        StrategyRegistration(
            SEL.strategy_id, SEL.strategy_version,
            lambda params: _SignalAt((251, 252)),
        ),
    ))
    scenario = ScenarioResearchRunner(registry=registry).run(request)
    strict = HistoricalBarExecutionRunner(registry=registry).run(
        source.dataset, strategy_selection=SEL,
        engine_calculation_version=request.engine_calculation_version,
        tick_schedule=None,
        execution_profile=request.profile,
        market_session_policy=CONTINUOUS_HISTORICAL_SESSION_POLICY,
        raw_source=source,
        measurement_start=request.is_start,
        continuation_policy=HistoricalContinuationPolicy.FAIL_CLOSED_V1,
    )
    new_signal_end = START + timedelta(minutes=1260)
    assert scenario.failure is None
    assert any(x.entry_bucket == new_signal_end for x in scenario.outcomes)
    assert any(
        x.terminal_state is HistoricalTerminalState.BLOCKED
        and x.signal_interval.end == new_signal_end
        for x in strict.outcomes
    )
    assert all(
        not (x.entry_fill is not None and x.signal_interval.end == new_signal_end)
        for x in strict.outcomes
    )
    assert strict.execution_valid is False
    assert scenario.execution_valid is False


def test_order_changing_equal_level_tie_fails_closed_defensively():
    """Valid long policies prohibit equal barriers; a malformed private state cannot choose."""
    bar = _source().dataset.bars[1255]
    price = Price(Decimal("100"))
    # This bypasses accepted arming validation solely to pressure-test the
    # hypothetical first-crossing helper's defensive tie branch.
    invalidation = PriceBarrierIntent(
        price, PriceBarrierDirection.AT_OR_BELOW,
        ExpiryReason.SIGNAL_LOW_BREACH,
    )
    active = SimpleNamespace(
        entry_price=None,
        view=SimpleNamespace(tradable_trigger=price),
        policy=SimpleNamespace(pre_entry_invalidation=invalidation),
    )
    work = _Work(active, [], [], [])
    _step(
        work, _SignalAt((251,)),
        HistoricalExecutionAssumptionProfile.reference_raw(),
        bar, price.value, price.value, opening=True,
    )
    assert work.unsupported == 1
    assert work.failure == "SCENARIO_UNSUPPORTED: order-changing same-level tie"
    assert work.failure_bucket == bar.interval.start
    assert work.outcomes == []
    assert work.trace == []


@pytest.mark.parametrize("case", ["open", "closed", "armed", "expired", "rejected"])
@pytest.mark.parametrize("profile", [
    HistoricalExecutionAssumptionProfile.reference_raw(),
    HistoricalExecutionAssumptionProfile.adverse_raw(),
])
def test_released_validator_uses_frozen_runner_lifecycle_semantics(case, profile, monkeypatch):
    """Feed genuine frozen-runner mappings from fabricated source into SF-278.

    Dates overlap the registered split solely to exercise boundary checks. The
    source and strategy remain conspicuously synthetic, with only 1,300 fabricated
    minutes; these tests cannot establish real-artifact compatibility/full coverage.
    """
    from signalforge.research.stage6_validation import SPLIT, validate_result

    monkeypatch.setitem(globals(), "START", datetime(2026, 6, 30, 2, 55, tzinfo=UTC))
    prices = {}
    signals = (260,) if case == "armed" else (251, 252, 253)
    if case in ("open", "closed", "rejected"):
        prices = {i: ("100.2", "100.21", "100.1", "100.2") for i in range(1255, MINUTES)}
    if case == "closed":
        prices[1266] = ("100.2", "105", "100.1", "100.2")
    if case == "expired":
        prices = {i: ("100", "100.05", "100", "100") for i in range(1255, 1260)}
        signals = (251,)
    source = _source(overrides=prices)
    request = replace(_request(source, profile=profile), oos_start=SPLIT)
    runner = _runner(*signals)
    if case == "rejected":
        class RejectSyntheticEntry(_SignalAt):
            def post_fill_economics(self, fill, setup):
                return PositionEconomics(fill.fill_price, None)
        runner = ScenarioResearchRunner(registry=StrategyRegistry((
            StrategyRegistration(SEL.strategy_id, SEL.strategy_version,
                                 lambda params: RejectSyntheticEntry((251,))),
        )))
    result = runner.run_verified(request)
    assert result.failure is None
    states = [outcome.state for outcome in result.outcomes]
    assert {"open": "OPEN", "closed": "CLOSED", "armed": "ARMED",
            "expired": "EXPIRED", "rejected": "REJECTED"}[case] in states
    if case in ("open", "closed"):
        first = result.outcomes[0]
        assert first.entry_bucket < SPLIT
        assert first.exit_bucket is None or first.exit_bucket >= SPLIT
        assert result.blocked_actionable_count > 0
    report = validate_result(result.mapping())
    assert report["checks"]["SAVED_LIFECYCLE_CONSISTENCY"] == "PASS"
    assert report["status"] == "INCONCLUSIVE"
    assert report["point_metrics_allowed"] is False


# SF-283: prospective v2 saved-byte reconstruction; v1 semantics remain frozen.
from signalforge.config.identity import config_hash  # noqa: E402
from signalforge.research.scenario_report_evidence import (  # noqa: E402
    write_source_quality_evidence,
    write_strict_reference_evidence,
)
from signalforge.research.scenario_reportability import (  # noqa: E402
    ReportabilityError,
    report_from_saved_bytes,
)


def _sf283_roundtrip(
    tmp_path: Path, *, signals: tuple[int, ...] = (251,),
    prices: dict[int, tuple[str, str, str, str]] | None = None,
    split_minute: int = 1260,
    profile: HistoricalExecutionAssumptionProfile | None = None,
    runner: ScenarioResearchRunner | None = None,
    ambiguous_minutes: tuple[int, ...] = (),
):
    """Actual synthetic runner -> canonical bytes -> detached saved-only report."""
    source = _source(overrides=prices)
    request = replace(
        _request(source, profile=profile),
        oos_start=START + timedelta(minutes=split_minute),
    )
    result = (runner or _runner(*signals)).run_verified(request)
    src = tmp_path / "source-quality.json"
    strict = tmp_path / "strict-reference.json"
    target = tmp_path / "result-v2.json"
    write_source_quality_evidence(request, result, src)
    assessed = tuple(
        request.is_start + timedelta(minutes=n)
        for n in range(int((request.measured_end - request.is_start) / timedelta(minutes=1)))
    )
    ambiguous = tuple(START + timedelta(minutes=n) for n in ambiguous_minutes)
    write_strict_reference_evidence(
        result, request, strict,
        assessed_intervals=assessed, ambiguous_intervals=ambiguous,
        producer_id="synthetic-independent-strict-diagnostic-v1",
    )
    result.write_reportable_new(target, source_companion=src, strict_companion=strict)
    # Reporting has no access to source, request or runner objects.
    report = report_from_saved_bytes(target.read_bytes(), src.read_bytes(), strict.read_bytes())
    return result, report, target, src, strict


def test_sf283_s01_full_grid_and_s15_saved_byte_report(tmp_path):
    result, report, target, src, strict = _sf283_roundtrip(tmp_path, signals=())
    assert report["status"] == "COMPLETE_PERSISTED_REPORTABILITY"
    assert report["execution_valid"] is False
    assert report["certainty"] == "SCENARIO_CONDITIONED"
    assert report["windows"]["IS"]["economics"]["expected_completed_5m_decisions"] == 2
    assert report["windows"]["OOS"]["economics"]["expected_completed_5m_decisions"] == 8
    assert report["closed_cohort_reconciliation"]["total_closed"] == 0
    assert result.result_id == config_hash({
        "domain": "scenario-result-v1", "result": result.mapping(),
    })
    assert report_from_saved_bytes(
        target.read_bytes(), src.read_bytes(), strict.read_bytes(),
    ) == report
    with pytest.raises(FileExistsError):
        result.write_reportable_new(target, source_companion=src, strict_companion=strict)


def test_sf283_s02_is_contained(tmp_path):
    prices = {1255: ("100", "105", "98", "100")}
    _, report, *_ = _sf283_roundtrip(tmp_path, prices=prices)
    assert report["closed_cohort_reconciliation"]["IS_CONTAINED"] == 1
    assert report["closed_cohort_reconciliation"]["OOS_CONTAINED"] == 0
    is_window = report["windows"]["IS"]
    economics = is_window["economics"]
    assert economics["closed_contained"] == 1
    # Independently derived oracle from synthetic strategy: trigger=100.1,
    # stop=99.95, target=100.325, so modeled gross R=1.5.
    assert economics["wins"] == 1
    assert economics["win_rate"]["value"] == "1"
    assert Decimal(economics["average_r_expectancy"]["value"]) == Decimal("1.5")
    assert Decimal(economics["sum_gross_r"]) == Decimal("1.5")
    assert economics["frequency_per_1000_expected_5m_decisions"]["value"] == "500"
    assert economics["holding_span_1m_buckets_sorted"] == [1]
    assert economics["exit_reason_counts"] == {"TARGET": 1}
    assert economics["maximum_cumulative_r_drawdown"]["value"] == "0"
    assert is_window["source_quality"]["expected_intervals"] == 10
    assert is_window["source_quality"]["primary_disposition_counts"]["VALID"] == 10
    assert is_window["strict_reference"]["eligible_intervals"] == 10


def test_sf283_s03_oos_contained(tmp_path):
    prices = {1265: ("100", "105", "98", "100")}
    _, report, *_ = _sf283_roundtrip(tmp_path, prices=prices, signals=(253,))
    assert report["closed_cohort_reconciliation"]["OOS_CONTAINED"] == 1


def test_sf283_s04_split_signal_and_cross_window(tmp_path):
    prices = {1255: ("100", "105", "98", "100")}
    _, report, *_ = _sf283_roundtrip(tmp_path, prices=prices, split_minute=1255)
    counts = report["closed_cohort_reconciliation"]
    assert counts["CROSS_WINDOW"] == 1
    assert counts["IS_CONTAINED"] == 0 and counts["OOS_CONTAINED"] == 0
    assert report["windows"]["IS"]["actionable_accepted_signals"] == 1
    assert report["windows"]["OOS"]["accepted_entry_events"] == 1


def test_sf283_s05_rejected_and_attempt_boundary(tmp_path):
    class RejectSyntheticEntry(_SignalAt):
        def post_fill_economics(self, fill, setup):
            return PositionEconomics(fill.fill_price, None)

    registry = StrategyRegistry((
        StrategyRegistration(SEL.strategy_id, SEL.strategy_version,
                             lambda params: RejectSyntheticEntry((251,))),
    ))
    runner = ScenarioResearchRunner(registry=registry)
    result, report, *_ = _sf283_roundtrip(
        tmp_path, runner=runner, prices={1255: ("100", "105", "98", "100")},
    )
    assert result.outcomes[0].state == "REJECTED"
    assert result.outcomes[0].attempted_entry_bucket is not None
    assert report["windows"]["IS"]["lifecycle_by_signal_window"]["REJECTED"] == 1
    assert report["closed_cohort_reconciliation"]["total_closed"] == 0


@pytest.mark.parametrize("prices,expected", [
    ({1255: ("98", "101", "97.9", "100")}, "PRE_ENTRY_INVALIDATION"),
    ({i: ("100", "100.05", "100", "100") for i in range(1255, 1260)},
     "VALIDITY_WINDOW_END"),
])
def test_sf283_s06_expiry_provenance(tmp_path, prices, expected):
    result, report, *_ = _sf283_roundtrip(tmp_path, prices=prices)
    assert result.outcomes[0].reason == expected
    assert result.outcomes[0].terminal_event_bucket is not None
    assert report["windows"]["IS"]["lifecycle_by_signal_window"]["EXPIRED"] == 1


def test_sf283_s07_terminal_open(tmp_path):
    prices = {i: ("100.2", "100.21", "100.1", "100.2")
              for i in range(1255, MINUTES)}
    result, report, *_ = _sf283_roundtrip(tmp_path, prices=prices)
    assert result.outcomes[-1].state == "OPEN"
    assert report["windows"]["IS"]["lifecycle_by_signal_window"]["OPEN"] == 1
    assert report["closed_cohort_reconciliation"]["total_closed"] == 0


def test_sf283_s08_terminal_armed(tmp_path):
    result, report, *_ = _sf283_roundtrip(tmp_path, signals=(260,))
    assert result.outcomes[-1].state == "ARMED"
    assert report["windows"]["OOS"]["lifecycle_by_signal_window"]["ARMED"] == 1


def test_sf283_s09_invalid_source_withholds(tmp_path):
    source = _source()
    bars = source.dataset.bars[:1255] + source.dataset.bars[1256:]
    manifest = replace(
        source.dataset.manifest, raw_row_count=MINUTES - 1,
        canonical_row_count=MINUTES - 1, missing_interval_count=1,
    )
    missing = RawDiagnosticSource(
        HistoricalBarDataset(manifest, bars), "synthetic-sf283-source-missing",
    )
    request = replace(_request(missing), oos_start=START + timedelta(minutes=1260))
    result = _runner(251).run_verified(request)
    assert result.failure is not None
    src = tmp_path / "source.json"
    strict = tmp_path / "strict.json"
    output = tmp_path / "result.json"
    write_source_quality_evidence(request, result, src)
    assessed = tuple(
        request.is_start + timedelta(minutes=i)
        for i in range(int((request.measured_end - request.is_start) /
                           timedelta(minutes=1)))
    )
    write_strict_reference_evidence(
        result, request, strict, assessed_intervals=assessed,
        ambiguous_intervals=(), producer_id="synthetic-strict-fixture-v1",
    )
    result.write_reportable_new(output, source_companion=src, strict_companion=strict)
    with pytest.raises(ReportabilityError):
        report_from_saved_bytes(output.read_bytes(), src.read_bytes(), strict.read_bytes())


def test_sf283_s10_independent_strict_ambiguity(tmp_path):
    _, report, *_ = _sf283_roundtrip(tmp_path, signals=(), ambiguous_minutes=(1252,))
    assert report["windows"]["IS"]["strict_reference"]["ambiguous_count"] == 1
    assert report["windows"]["OOS"]["strict_reference"]["ambiguous_count"] == 0


def test_sf283_s11_no_closes_undefined_ratios_and_zero_frequency(tmp_path):
    _, report, *_ = _sf283_roundtrip(tmp_path, signals=())
    economics = report["windows"]["IS"]["economics"]
    assert economics["win_rate"]["reason"] == "NO_CLOSED_TRADES"
    assert economics["average_r_expectancy"]["reason"] == "NO_CLOSED_TRADES"
    assert economics["profit_factor_r"]["reason"] == "NO_CLOSED_TRADES"
    assert economics["maximum_cumulative_r_drawdown"]["reason"] == "EMPTY_COHORT"
    assert economics["frequency_per_1000_expected_5m_decisions"]["value"] == "0"


def test_sf283_s12_winner_without_losses_undefined_profit_factor(tmp_path):
    _, report, *_ = _sf283_roundtrip(
        tmp_path, prices={1255: ("100", "105", "98", "100")},
    )
    assert report["windows"]["IS"]["economics"]["profit_factor_r"]["reason"] == "NO_LOSING_R"


def test_sf283_s13_unique_real_runner_exit_buckets(tmp_path):
    prices = {1255: ("100", "105", "98", "100"),
              1265: ("100", "105", "98", "100")}
    result, report, *_ = _sf283_roundtrip(
        tmp_path, signals=(251, 253), prices=prices,
    )
    exited = [o.exit_bucket for o in result.outcomes if o.state == "CLOSED"]
    assert len(exited) == 2 and len(set(exited)) == 2
    assert report["closed_cohort_reconciliation"]["total_closed"] == 2


def test_sf283_s14_profile_isolation_repeatability(tmp_path):
    prices = {1255: ("100", "105", "98", "100")}
    source = _source(overrides=prices)
    base = replace(_request(source), oos_start=START + timedelta(minutes=1260))
    a = _runner(251).run_verified(base)
    again = _runner(251).run_verified(base)
    b = _runner(251).run_verified(replace(
        base, profile=HistoricalExecutionAssumptionProfile.adverse_raw(),
    ))
    assert a.mapping() == again.mapping()
    assert a.reportable_mapping() == again.reportable_mapping()
    assert a.manifest.run_id != b.manifest.run_id


@pytest.mark.parametrize("mutation", ["invalid-result-hash", "absent-companion",
                                     "corrupt-source", "unknown-contract"])
def test_sf283_s16_missing_or_contradictory_saved_evidence(tmp_path, mutation):
    from signalforge.config.identity import canonical_config_json
    from signalforge.research.scenario_reportability import _decode_canonical

    result, report, output, src, strict = _sf283_roundtrip(tmp_path, signals=())
    document = _decode_canonical(output.read_bytes())
    source = src.read_bytes()
    strict_bytes = strict.read_bytes()
    if mutation == "invalid-result-hash":
        document["scenario_result_id"] = "invalid"
    elif mutation == "absent-companion":
        strict_bytes = b"{}"
    elif mutation == "corrupt-source":
        source = b"{}"
    else:
        document["result"]["report_contract"] = "unknown"
    with pytest.raises(ReportabilityError):
        report_from_saved_bytes(
            (canonical_config_json(document) + "\n").encode(), source, strict_bytes,
        )


def test_sf283_s06_strategy_cutoff_from_real_synthetic_runner(tmp_path):
    registry = StrategyRegistry((
        StrategyRegistration(
            SEL.strategy_id, SEL.strategy_version,
            lambda params: _EarlyCutoff((251,)),
        ),
    ))
    no_fill = {
        i: ("100", "100.05", "100", "100") for i in range(1255, 1260)
    }
    result, report, *_ = _sf283_roundtrip(
        tmp_path, runner=ScenarioResearchRunner(registry=registry),
        prices=no_fill,
    )
    assert result.outcomes[0].state == "EXPIRED"
    assert result.outcomes[0].reason == "STRATEGY_CUTOFF"
    assert report["windows"]["IS"]["lifecycle_by_signal_window"]["EXPIRED"] == 1


def test_sf283_s13_duplicate_close_bucket_fails_closed_math():
    from signalforge.research.scenario_reportability import _economics

    same_exit = (START + timedelta(minutes=1255)).isoformat()
    closed = [
        {"exit_bucket": same_exit, "r": "1", "reason": "TARGET",
         "holding_span_1m_buckets": 1},
        {"exit_bucket": same_exit, "r": "-1", "reason": "STOP",
         "holding_span_1m_buckets": 1},
    ]
    with pytest.raises(ReportabilityError, match="DUPLICATE_MODELED_CLOSE_BUCKET"):
        _economics(closed, 2, 2)


def test_sf283_s14_two_hash_bound_profiles_do_not_pool(tmp_path):
    from signalforge.research.scenario_reportability import compare_profile_reports

    reference_dir = tmp_path / "reference"
    adverse_dir = tmp_path / "adverse"
    reference_dir.mkdir()
    adverse_dir.mkdir()
    price = {1255: ("100", "105", "98", "100")}
    _, ref, *_ = _sf283_roundtrip(
        reference_dir, prices=price,
        profile=HistoricalExecutionAssumptionProfile.reference_raw(),
    )
    _, adv, *_ = _sf283_roundtrip(
        adverse_dir, prices=price,
        profile=HistoricalExecutionAssumptionProfile.adverse_raw(),
    )
    combined = compare_profile_reports(ref, adv)
    assert combined["status"] == "SCENARIO_CONDITIONED_PROFILE_COMPARISON"
    assert combined["basis"] == "REFERENCE_RAW_MINUS_ADVERSE_RAW"
    assert ref["scenario_run_id"] != adv["scenario_run_id"]
    assert combined["windows"]["IS"]["closed_contained_difference"] == 0
    with pytest.raises(ReportabilityError, match="PROFILE_ISOLATION_REQUIRED"):
        compare_profile_reports(ref, ref)


def test_sf283_saved_byte_cli_synthetic_only(tmp_path):
    import json
    import subprocess
    import sys

    _, report, result, source, strict = _sf283_roundtrip(tmp_path, signals=())
    script = Path(__file__).resolve().parents[3] / "scripts/scenario_report_saved.py"
    command = [
        sys.executable, str(script),
        "--result", str(result),
        "--source-companion", str(source),
        "--strict-companion", str(strict),
    ]
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    assert completed.returncode == 0
    assert json.loads(completed.stdout) == report
    blocked = subprocess.run(
        [*command[:-1], str(tmp_path / "missing.json")],
        capture_output=True, text=True, check=False,
    )
    assert blocked.returncode == 2
    assert json.loads(blocked.stdout)["status"] == "WITHHELD"


def test_sf283_companion_producers_reject_wrong_source_or_profile(tmp_path):
    source = _source()
    req = replace(_request(source), oos_start=START + timedelta(minutes=1260))
    result = _runner(251).run_verified(req)
    mismatched_source = replace(
        req, source=_source(overrides={1255: ("100", "105", "98", "100")}),
    )
    with pytest.raises(ValueError, match="does not match result manifest"):
        write_source_quality_evidence(
            mismatched_source, result, tmp_path / "wrong-source.json",
        )
    mismatched_profile = replace(
        req, profile=HistoricalExecutionAssumptionProfile.adverse_raw(),
    )
    with pytest.raises(ValueError, match="does not match result manifest"):
        write_strict_reference_evidence(
            result, mismatched_profile, tmp_path / "wrong-strict.json",
            assessed_intervals=(), ambiguous_intervals=(),
            producer_id="synthetic-independent-strict-diagnostic-v1",
        )
    assert not (tmp_path / "wrong-source.json").exists()
    assert not (tmp_path / "wrong-strict.json").exists()


@pytest.mark.parametrize("mutation,reason", [
    ("wrong-r", "CONTRADICTORY_MODELED_R"),
    ("wrong-holding-span", "CONTRADICTORY_HOLDING_SPAN"),
    ("entry-before-signal", "ENTRY_BEFORE_COMPLETED_SIGNAL"),
    ("terminal-outside", "INVALID_TERMINAL_BOUNDARY"),
    ("source-count", "SOURCE_COUNT_MISMATCH"),
    ("strict-mask", "STRICT_DENOMINATOR_MISMATCH"),
])
def test_sf283_s16_semantic_conflict_with_consistent_canonical_hashes(
    tmp_path, mutation, reason,
):
    """Even rehashed, mutually bound contradictory saved bytes must fail."""
    from hashlib import sha256

    from signalforge.config.identity import canonical_config_json
    from signalforge.research.scenario_reportability import _decode_canonical

    _, _, output, source, strict = _sf283_roundtrip(
        tmp_path, prices={1255: ("100", "105", "98", "100")},
    )
    doc = _decode_canonical(output.read_bytes())
    result = doc["result"]
    evidence = _decode_canonical(source.read_bytes())
    strict_evidence = _decode_canonical(strict.read_bytes())
    row = result["outcomes"][0]
    if mutation == "wrong-r":
        row["r"] = Decimal("-1")
    elif mutation == "wrong-holding-span":
        row["holding_span_1m_buckets"] = 5
    elif mutation == "entry-before-signal":
        row["entry_bucket"] = row["signal_interval_start"]
    elif mutation == "terminal-outside":
        row["terminal_event_bucket"] = (
            START + timedelta(minutes=MINUTES + 1)
        ).isoformat()
    elif mutation == "source-count":
        evidence["windows"]["IS"]["primary_disposition_counts"]["VALID"] -= 1
    else:
        strict_evidence["windows"]["IS"]["eligible_intervals"] -= 1

    legacy = dict(result)
    legacy["schema_version"] = "scenario-result-v1"
    legacy.pop("report_contract")
    legacy.pop("companion_sha256")
    future = (
        "signal_interval_start", "signal_interval_end", "valid_until_boundary",
        "strategy_cutoff_boundary", "terminal_event_bucket",
        "attempted_entry_bucket", "modeled_stop_price", "modeled_target_price",
    )
    legacy["outcomes"] = [
        {key: value for key, value in outcome.items() if key not in future}
        for outcome in result["outcomes"]
    ]
    legacy_id = config_hash({"domain": "scenario-result-v1", "result": legacy})
    for companion in (evidence, strict_evidence):
        companion["scenario_result_v1_id"] = legacy_id
    source_bytes = (canonical_config_json(evidence) + "\n").encode()
    strict_bytes = (canonical_config_json(strict_evidence) + "\n").encode()
    result["companion_sha256"] = {
        "source_quality": sha256(source_bytes).hexdigest(),
        "strict_reference": sha256(strict_bytes).hexdigest(),
    }
    doc["scenario_result_id"] = config_hash({
        "domain": "scenario-result-v2", "result": result,
    })
    document = (canonical_config_json(doc) + "\n").encode()
    with pytest.raises(ReportabilityError, match=reason):
        report_from_saved_bytes(document, source_bytes, strict_bytes)


def test_sf283_zero_length_oos_grid_has_typed_undefined_frequency(tmp_path):
    _, report, *_ = _sf283_roundtrip(
        tmp_path, signals=(251,), split_minute=MINUTES,
        prices={1255: ("100", "105", "98", "100")},
    )
    assert report["status"] == "COMPLETE_PERSISTED_REPORTABILITY"
    assert report["windows"]["OOS"]["source_quality"]["expected_intervals"] == 0
    economics = report["windows"]["OOS"]["economics"]
    assert economics["expected_completed_5m_decisions"] == 0
    assert economics["frequency_per_1000_expected_5m_decisions"]["reason"] == (
        "NO_MEASURED_DECISIONS"
    )


def _sf283_mutated_saved_bytes(
    result_document: dict, source_document: dict, strict_document: dict,
) -> tuple[bytes, bytes, bytes]:
    """Rebind every prospective hash to test *semantic* contradictory evidence."""
    from hashlib import sha256

    from signalforge.config.identity import canonical_config_json
    from signalforge.research.scenario_reportability import FUTURE_FIELDS

    current = result_document["result"]
    legacy = dict(current)
    legacy["schema_version"] = "scenario-result-v1"
    del legacy["report_contract"]
    del legacy["companion_sha256"]
    legacy["outcomes"] = [
        {k: v for k, v in row.items() if k not in FUTURE_FIELDS}
        for row in current["outcomes"]
    ]
    legacy_id = config_hash({"domain": "scenario-result-v1", "result": legacy})
    for companion in (source_document, strict_document):
        companion["scenario_result_v1_id"] = legacy_id
    source_bytes = (canonical_config_json(source_document) + "\n").encode()
    strict_bytes = (canonical_config_json(strict_document) + "\n").encode()
    current["companion_sha256"] = {
        "source_quality": sha256(source_bytes).hexdigest(),
        "strict_reference": sha256(strict_bytes).hexdigest(),
    }
    result_document["scenario_result_id"] = config_hash({
        "domain": "scenario-result-v2", "result": current,
    })
    saved_bytes = (canonical_config_json(result_document) + "\n").encode()
    return saved_bytes, source_bytes, strict_bytes


@pytest.mark.parametrize("mutation,expected", [
    ("entry-after-validity", "ENTRY_AFTER_SETUP_EXPIRY"),
    ("entry-after-cutoff", "ENTRY_AFTER_SETUP_EXPIRY"),
    ("invalid-pre-entry-expiry", "EXPIRY_REASON_BOUNDARY_MISMATCH"),
    ("invalid-cutoff-expiry", "EXPIRY_REASON_BOUNDARY_MISMATCH"),
    ("overlapping-closed", "CONTRADICTORY_ACTIVE_OVERLAP"),
    ("duplicate-block", "INVALID_BLOCKED_DECISION"),
    ("wrong-blocking-state", "INVALID_BLOCKER_LIFECYCLE"),
    ("stale-blocker", "INVALID_BLOCKER_LIFECYCLE"),
])
def test_sf283_review_semantic_rebindings_fail_closed(tmp_path, mutation, expected):
    """Even correctly rehashed saved outcomes cannot invent runner-impossible trades."""
    from signalforge.research.scenario_reportability import _decode_canonical

    prices = {1255: ("100", "105", "98", "100")}
    signals = (251,)
    if mutation.startswith("invalid-"):
        prices = {i: ("100", "100.05", "100", "100")
                  for i in range(1255, 1260)}
    elif mutation == "overlapping-closed":
        prices[1265] = ("100", "105", "98", "100")
        signals = (251, 253)
    elif mutation in ("duplicate-block", "wrong-blocking-state"):
        prices = {i: ("100.2", "100.21", "100.1", "100.2")
                  for i in range(1255, MINUTES)}
        signals = (251, 252)
    elif mutation == "stale-blocker":
        # Genuine block at t=1260, then modeled close in bucket starting 1260.
        # Mutate the block to t=1265, *after* the terminal modeled close.
        prices = {i: ("100.2", "100.21", "100.1", "100.2")
                  for i in range(1255, MINUTES)}
        prices[1260] = ("100.2", "105", "100.1", "100.2")
        signals = (251, 252)
    _, _, output, source, strict = _sf283_roundtrip(
        tmp_path, signals=signals, prices=prices,
    )
    document = _decode_canonical(output.read_bytes())
    source_doc = _decode_canonical(source.read_bytes())
    strict_doc = _decode_canonical(strict.read_bytes())
    saved = document["result"]
    first = saved["outcomes"][0]
    if mutation == "entry-after-validity":
        first["valid_until_boundary"] = first["entry_bucket"]
    elif mutation == "entry-after-cutoff":
        first["strategy_cutoff_boundary"] = first["entry_bucket"]
    elif mutation == "invalid-pre-entry-expiry":
        assert first["state"] == "EXPIRED"
        first["reason"] = "PRE_ENTRY_INVALIDATION"
    elif mutation == "invalid-cutoff-expiry":
        assert first["state"] == "EXPIRED"
        first["reason"] = "STRATEGY_CUTOFF"
        first["strategy_cutoff_boundary"] = None
    elif mutation == "overlapping-closed":
        second = saved["outcomes"][1]
        assert first["state"] == second["state"] == "CLOSED"
        delayed_exit = (
            datetime.fromisoformat(second["entry_bucket"]) + timedelta(minutes=1)
        )
        first["exit_bucket"] = delayed_exit.isoformat()
        first["terminal_event_bucket"] = delayed_exit.isoformat()
        first["holding_span_1m_buckets"] = 1 + int(
            (delayed_exit - datetime.fromisoformat(first["entry_bucket"]))
            / timedelta(minutes=1)
        )
    elif mutation == "duplicate-block":
        row = saved["blocked_decisions"][0]
        saved["blocked_decisions"].append(dict(row))
        saved["blocked_actionable_count"] += 1
    elif mutation == "wrong-blocking-state":
        assert saved["blocked_decisions"][0]["blocking_state"] == "OPEN"
        saved["blocked_decisions"][0]["blocking_state"] = "ARMED"
    else:
        assert first["state"] == "CLOSED"
        row = saved["blocked_decisions"][0]
        row["interval_start"] = (
            START + timedelta(minutes=1260)
        ).isoformat()
        row["interval_end"] = (
            START + timedelta(minutes=1265)
        ).isoformat()
    saved_bytes, source_bytes, strict_bytes = _sf283_mutated_saved_bytes(
        document, source_doc, strict_doc,
    )
    with pytest.raises(ReportabilityError, match=expected):
        report_from_saved_bytes(saved_bytes, source_bytes, strict_bytes)


def test_sf283_review_decimal_sign_changes_ignore_ambient_precision():
    """Exact sign changes must precede high-precision subtraction and PF."""
    from decimal import localcontext

    from signalforge.research.scenario_reportability import _difference, _economics

    large = "12345678901234567890123456789.123456789"
    smaller = "12345678901234567890123456788.123456788"
    keys = ("win_rate", "average_r_expectancy", "profit_factor_r",
            "frequency_per_1000_expected_5m_decisions")
    left = {k: {"status": "DEFINED", "value": large} for k in keys}
    right = {k: {"status": "DEFINED", "value": smaller} for k in keys}
    left["sum_gross_r"] = large
    right["sum_gross_r"] = smaller
    left["maximum_cumulative_r_drawdown"] = {"value": large}
    right["maximum_cumulative_r_drawdown"] = {"value": smaller}
    left["closed_contained"] = 1
    right["closed_contained"] = 1
    with localcontext() as ctx:
        ctx.prec = 6
        comparison = _difference(left, right)
        economics = _economics([
            {"exit_bucket": (START + timedelta(minutes=1260)).isoformat(),
             "r": "-" + large, "reason": "STOP",
             "holding_span_1m_buckets": 1}
        ], expected=2, observed=2)
    assert comparison["average_r_expectancy"]["value"] == "1.000000001"
    assert comparison["sum_gross_r_difference"] == "1.000000001"
    assert comparison["maximum_cumulative_r_drawdown"]["value"] == "1.000000001"
    assert economics["sum_gross_r"] == "-" + large
    assert economics["maximum_cumulative_r_drawdown"]["value"] == large


@pytest.mark.parametrize("seconds,microseconds", [(1, 0), (0, 1)])
def test_sf283_strict_producer_rejects_unaligned_timestamp(
    tmp_path, seconds, microseconds,
):
    """An off-bucket strict assessment cannot be saved then fail its own reader."""
    source = _source()
    request = _request(source)
    result = _runner().run_verified(request)
    instant = request.is_start + timedelta(seconds=seconds, microseconds=microseconds)
    destination = tmp_path / "misaligned-strict.json"
    with pytest.raises(ValueError, match="UTC aligned measured 1m"):
        write_strict_reference_evidence(
            result, request, destination,
            assessed_intervals=(instant,),
            ambiguous_intervals=(instant,),
            producer_id="independent-synthetic-strict-test",
        )
    assert not destination.exists()


def test_sf283_cli_deep_json_returns_sanitized_withheld(tmp_path):
    """Malformed nested saved JSON must not leak a traceback or partial metrics."""
    import json
    import subprocess
    import sys

    _, _, target, source, strict = _sf283_roundtrip(tmp_path, signals=())
    target.write_bytes(b"[" * 2000 + b"0" + b"]" * 2000)
    script = Path(__file__).resolve().parents[3] / "scripts/scenario_report_saved.py"
    run = subprocess.run(
        [sys.executable, str(script),
         "--result", str(target),
         "--source-companion", str(source),
         "--strict-companion", str(strict)],
        capture_output=True, text=True, check=False,
    )
    assert run.returncode == 2
    assert run.stderr == ""
    assert json.loads(run.stdout) == {
        "status": "WITHHELD", "reason": "SAVED_EVIDENCE_INVALID_OR_UNAVAILABLE",
    }


def test_sf283_runner_block_and_close_at_same_completed_boundary(tmp_path):
    """A block at decision-end t precedes a close in the next bucket starting t."""
    prices = {i: ("100.2", "100.21", "100.1", "100.2")
              for i in range(1255, MINUTES)}
    prices[1260] = ("100.2", "105", "100.1", "100.2")
    result, report, *_ = _sf283_roundtrip(
        tmp_path, signals=(251, 252), prices=prices,
    )
    assert result.outcomes[0].state == "CLOSED"
    assert result.outcomes[0].exit_bucket == START + timedelta(minutes=1260)
    assert result.blocked_decisions[0].interval_end == result.outcomes[0].exit_bucket
    assert result.blocked_decisions[0].blocking_state == "OPEN"
    assert report["windows"]["IS"]["actionable_blocked_signals"] == 1
    assert report["closed_cohort_reconciliation"]["total_closed"] == 1


@pytest.mark.parametrize("mutation,reason", [
    ("remove-crossing-with-rebalanced-counters", "TRACE_OUTCOME_ACTION_MISMATCH"),
    ("change-target-to-stop", "TRACE_OUTCOME_ACTION_MISMATCH"),
    ("wrong-event-counter", "EVENT_COUNT_MISMATCH"),
    ("wrong-trace-counter", "TRACE_COUNT_MISMATCH"),
    ("rehashed-exit-price-and-r", "TRACE_EXIT_PRICE_MISMATCH"),
    ("rehashed-entry-price-and-r", "TRACE_ENTRY_PRICE_MISMATCH"),
])
def test_sf283_s16_saved_trace_contradicts_closed_economics(
    tmp_path, mutation, reason,
):
    """Rehashed v2 outcomes must still agree with *saved* crossing events."""
    from signalforge.research.scenario_reportability import _decode_canonical

    _, _, target, source, strict = _sf283_roundtrip(
        tmp_path, prices={1255: ("100", "105", "98", "100")},
    )
    doc = _decode_canonical(target.read_bytes())
    source_doc = _decode_canonical(source.read_bytes())
    strict_doc = _decode_canonical(strict.read_bytes())
    result = doc["result"]
    assert result["outcomes"][0]["state"] == "CLOSED"
    crossings = [row for row in result["trace"]
                 if row["action"] in ("ENTRY", "STOP", "TARGET", "INVALIDATION")]
    assert [row["action"] for row in crossings] == ["ENTRY", "TARGET"]
    if mutation == "remove-crossing-with-rebalanced-counters":
        result["trace"] = [row for row in result["trace"]
                           if row["action"] != "TARGET"]
        result["attempted_trace_count"] -= 1
        result["event_count"] -= 1
    elif mutation == "change-target-to-stop":
        next(row for row in result["trace"]
             if row["action"] == "TARGET")["action"] = "STOP"
    elif mutation == "wrong-event-counter":
        result["event_count"] += 1
    elif mutation == "wrong-trace-counter":
        result["attempted_trace_count"] += 1
    elif mutation == "rehashed-exit-price-and-r":
        # Preserve the saved gross-R equation, contradict only the crossing
        # price and modeled result after canonical identity rebinding.
        result["outcomes"][0]["exit_price"] = Decimal("100.4")
        result["outcomes"][0]["r"] = Decimal("2")
    else:
        result["outcomes"][0]["entry_price"] = Decimal("100.15")
        result["outcomes"][0]["r"] = Decimal("0.875")
    saved, source_bytes, strict_bytes = _sf283_mutated_saved_bytes(
        doc, source_doc, strict_doc,
    )
    with pytest.raises(ReportabilityError, match=reason):
        report_from_saved_bytes(saved, source_bytes, strict_bytes)


def test_sf283_s15_real_runner_saved_bytes_independent_trade_rich_oracle(tmp_path):
    """Four actual runner closes; full-window economic oracle is handwritten.

    Complete 5m signals end 1255, 1265, 1275, 1285. The next 1m buckets
    offer modeled entry at 100.1 with stop 99.95; high 105 yields +1.5R,
    while high 100.2 then low 98 yields -1R under the real O-H-L-C policy.
    IS: [+1.5, -1] => +0.25R expectancy, PF 1.5, max DD 1R.
    OOS: [-1, -1] => -1R expectancy, PF 0, max DD 2R.
    The oracle is intentionally not derived from the reporting implementation.
    """
    prices = {
        1255: ("100", "105", "98", "100"),
        1265: ("100", "100.2", "98", "100"),
        1275: ("100", "100.2", "98", "100"),
        1285: ("100", "100.2", "98", "100"),
    }
    result, report, target, source, strict = _sf283_roundtrip(
        tmp_path, signals=(251, 253, 255, 257),
        prices=prices, split_minute=1270,
    )
    assert len(result.outcomes) == 4
    assert [o.state for o in result.outcomes] == ["CLOSED"] * 4
    assert [str(o.r) for o in result.outcomes] == ["1.5", "-1", "-1", "-1"]
    assert result.event_count == 8
    # Discard result and previous report before full saved-byte reconstruction.
    del result, report
    rebuilt = report_from_saved_bytes(
        target.read_bytes(), source.read_bytes(), strict.read_bytes(),
    )
    assert rebuilt["status"] == "COMPLETE_PERSISTED_REPORTABILITY"
    assert rebuilt["closed_cohort_reconciliation"] == {
        "total_closed": 4, "IS_CONTAINED": 2,
        "OOS_CONTAINED": 2, "CROSS_WINDOW": 0,
    }
    is_window = rebuilt["windows"]["IS"]
    oos_window = rebuilt["windows"]["OOS"]
    is_economics = is_window["economics"]
    oos_economics = oos_window["economics"]
    assert is_economics["closed_contained"] == 2
    assert is_economics["wins"] == 1
    assert is_economics["win_rate"]["value"] == "0.5"
    assert is_economics["average_r_expectancy"]["value"] == "0.25"
    assert is_economics["profit_factor_r"]["value"] == "1.5"
    assert Decimal(is_economics["maximum_cumulative_r_drawdown"]["value"]) == Decimal(1)
    assert is_economics["sum_gross_r"] == "0.5"
    assert is_economics["realised_r_sorted"] == ["-1", "1.5"]
    assert is_economics["exit_reason_counts"] == {"STOP": 1, "TARGET": 1}
    assert is_economics["holding_span_1m_buckets_sorted"] == [1, 1]
    assert is_economics["expected_completed_5m_decisions"] == 4
    assert is_economics["frequency_per_1000_expected_5m_decisions"]["value"] == "500"
    assert oos_economics["closed_contained"] == 2
    assert oos_economics["wins"] == 0
    assert oos_economics["win_rate"]["value"] == "0"
    assert oos_economics["average_r_expectancy"]["value"] == "-1"
    assert oos_economics["profit_factor_r"]["value"] == "0"
    assert Decimal(oos_economics["maximum_cumulative_r_drawdown"]["value"]) == Decimal(2)
    assert oos_economics["sum_gross_r"] == "-2"
    assert oos_economics["realised_r_sorted"] == ["-1", "-1"]
    assert oos_economics["exit_reason_counts"] == {"STOP": 2}
    assert oos_economics["expected_completed_5m_decisions"] == 6
    assert oos_economics["frequency_per_1000_expected_5m_decisions"]["value"] == (
        "333.3333333333333333333333333"
    )
    assert is_window["actionable_accepted_signals"] == 2
    assert oos_window["actionable_accepted_signals"] == 2
    assert is_window["accepted_entry_events"] == 2
    assert oos_window["accepted_entry_events"] == 2
    assert is_window["modeled_exit_events"] == 2
    assert oos_window["modeled_exit_events"] == 2
    assert is_window["source_quality"]["expected_intervals"] == 20
    assert oos_window["source_quality"]["expected_intervals"] == 30
    assert is_window["strict_reference"]["eligible_intervals"] == 20
    assert oos_window["strict_reference"]["eligible_intervals"] == 30
    compared = rebuilt["comparisons"]["OOS_MINUS_IS"]
    assert compared["average_r_expectancy"]["value"] == "-1.25"
    assert compared["profit_factor_r"]["value"] == "-1.5"
    assert compared["win_rate"]["value"] == "-0.5"
    assert Decimal(compared["maximum_cumulative_r_drawdown"]["value"]) == Decimal(1)
    assert compared["sum_gross_r_difference"] == "-2.5"


def test_sf283_s06_all_expiry_reasons_are_reported_by_signal_and_terminal(tmp_path):
    """Independent event-time and signal cohort expiry tables reconcile S06."""
    cases = [
        ("PRE_ENTRY_INVALIDATION",
         {1255: ("98", "101", "97.9", "100")}, None, "IS"),
        ("VALIDITY_WINDOW_END",
         {i: ("100", "100.05", "100", "100") for i in range(1255, 1260)},
         None, "OOS"),
        ("STRATEGY_CUTOFF",
         {i: ("100", "100.05", "100", "100") for i in range(1255, 1260)},
         ScenarioResearchRunner(registry=StrategyRegistry((
             StrategyRegistration(
                 SEL.strategy_id, SEL.strategy_version,
                 lambda params: _EarlyCutoff((251,)),
             ),
         ))), "IS"),
    ]
    for index, (reason, prices, runner, event_window) in enumerate(cases):
        folder = tmp_path / str(index)
        folder.mkdir()
        actual, report, *_ = _sf283_roundtrip(
            folder, prices=prices, runner=runner,
        )
        assert actual.outcomes[0].reason == reason
        assert report["windows"]["IS"]["lifecycle_by_signal_window"] == {
            "EXPIRED": 1,
        }
        assert report["windows"]["IS"]["expiry_reasons_by_signal_window"] == {
            k: int(k == reason)
            for k in ("VALIDITY_WINDOW_END", "STRATEGY_CUTOFF",
                      "PRE_ENTRY_INVALIDATION")
        }
        for window, totals in report["expiry_reasons_by_terminal_event_window"].items():
            for key, value in totals.items():
                assert value == int(window == event_window and key == reason)
        assert report["expiry_time_basis"] == (
            "SAVED_TERMINAL_UTC_BOUNDARY_HALF_OPEN_WINDOWS"
        )


def test_sf283_s13_duplicate_close_bucket_in_rehashed_saved_result_is_rejected(
    tmp_path,
):
    """Real runner produces distinct buckets; invented tie is invalid saved data."""
    from signalforge.research.scenario_reportability import _decode_canonical

    prices = {
        1255: ("100", "105", "98", "100"),
        1265: ("100", "105", "98", "100"),
    }
    _, _, target, source, strict = _sf283_roundtrip(
        tmp_path, signals=(251, 253), prices=prices,
    )
    doc = _decode_canonical(target.read_bytes())
    source_doc = _decode_canonical(source.read_bytes())
    strict_doc = _decode_canonical(strict.read_bytes())
    first, second = doc["result"]["outcomes"]
    assert first["exit_bucket"] != second["exit_bucket"]
    second["exit_bucket"] = first["exit_bucket"]
    second["terminal_event_bucket"] = first["terminal_event_bucket"]
    saved, source_bytes, strict_bytes = _sf283_mutated_saved_bytes(
        doc, source_doc, strict_doc,
    )
    with pytest.raises(ReportabilityError):
        report_from_saved_bytes(saved, source_bytes, strict_bytes)


# SF-260 B3: fully independent ADR-011 strict-coverage provenance.
def _sf260_strict_roundtrip(
    tmp_path: Path, *, signals: tuple[int, ...] = (),
    prices: dict[int, tuple[str, str, str, str]] | None = None,
    split_minute: int = 1260,
    profile: HistoricalExecutionAssumptionProfile | None = None,
):
    """Run synthetic scenario and separate strict engines with the same strategy."""
    from signalforge.research.strict_reference_producer import (
        produce_strict_reference_evidence,
    )

    source = _source(overrides=prices)
    request = replace(
        _request(source, profile=profile),
        oos_start=START + timedelta(minutes=split_minute),
    )
    scenario = _runner(*signals).run_verified(request)
    strict_registry = StrategyRegistry((
        StrategyRegistration(
            SEL.strategy_id, SEL.strategy_version,
            lambda params: _SignalAt(signals),
        ),
    ))
    source_path = tmp_path / "source-quality.json"
    strict_path = tmp_path / "strict-reference.json"
    output = tmp_path / "scenario-result.json"
    write_source_quality_evidence(request, scenario, source_path)
    produce_strict_reference_evidence(
        request, scenario, strict_path,
        runner=HistoricalBarExecutionRunner(registry=strict_registry),
    )
    scenario.write_reportable_new(
        output, source_companion=source_path, strict_companion=strict_path,
    )
    return output, source_path, strict_path


def test_sf260_b3_zero_eligible_is_verified_not_missing(tmp_path):
    from signalforge.research.scenario_reportability import _decode_canonical

    result, source, strict = _sf260_strict_roundtrip(tmp_path, signals=())
    strict_doc = _decode_canonical(strict.read_bytes())
    proof = strict_doc["strict_coverage_proof"]
    assert strict_doc["assessment"] == "NOT_ASSESSED"
    for window, expected in (("IS", 10), ("OOS", 40)):
        row = proof["windows"][window]
        assert row["status"] == "ASSESSED_ZERO_ELIGIBLE"
        assert row["expected_eligible"] == 0
        assert row["known_ineligible"] == expected
        assert row["eligibility_indeterminate"] == 0
        assert row["eligibility_1m_mask"] == "I" * expected
        assert row["assessed_1m_mask"] == "0" * expected
    report = report_from_saved_bytes(
        result.read_bytes(), source.read_bytes(), strict.read_bytes(),
    )
    assert report["status"] == "COMPLETE_PERSISTED_REPORTABILITY"
    assert report["windows"]["IS"]["strict_reference"]["assessment"] == (
        "ASSESSED_ZERO_ELIGIBLE"
    )


def test_sf260_b3_terminal_minute_is_eligible_and_next_is_ineligible(tmp_path):
    from signalforge.research.scenario_reportability import _decode_canonical

    # Strict ARMED at 1255 sees triggering and invalidation reach.
    # Synthetic observed-open invalidation resolves before any entry here.
    result, source, strict = _sf260_strict_roundtrip(
        tmp_path, signals=(251,),
        prices={1255: ("98", "100", "97", "98")},
    )
    proof = _decode_canonical(strict.read_bytes())["strict_coverage_proof"]
    row = proof["windows"]["IS"]
    assert row["eligibility_1m_mask"][5] == "E"
    assert row["eligibility_1m_mask"][6] == "I"
    assert row["assessed_1m_mask"][5] == "1"
    assert row["expected_eligible"] == row["assessed"]
    assert row["eligibility_indeterminate"] == 0
    report_from_saved_bytes(
        result.read_bytes(), source.read_bytes(), strict.read_bytes(),
    )


def test_sf260_b3_split_signal_enters_eligibility_only_in_oos(tmp_path):
    from signalforge.research.scenario_reportability import _decode_canonical

    _, _, strict = _sf260_strict_roundtrip(
        tmp_path, signals=(252,), split_minute=1260,
        prices={1260: ("98", "100", "97", "98")},
    )
    proof = _decode_canonical(strict.read_bytes())["strict_coverage_proof"]
    assert proof["windows"]["IS"]["eligibility_1m_mask"] == "I" * 10
    assert proof["windows"]["OOS"]["eligibility_1m_mask"][0] == "E"


def test_sf260_b3_early_open_possible_stops_and_withholds(tmp_path):
    from signalforge.research.scenario_reportability import _decode_canonical

    result, source, strict = _sf260_strict_roundtrip(
        tmp_path, signals=(251,),
        prices={1255: ("100", "105", "98", "100")},
    )
    doc = _decode_canonical(strict.read_bytes())
    proof = doc["strict_coverage_proof"]
    assert proof["strict_terminated_early"] is True
    assert proof["stop"]["certainty"] == "bounded_ambiguous"
    assert proof["windows"]["IS"]["eligibility_1m_mask"][5] == "E"
    assert proof["windows"]["IS"]["assessed_1m_mask"][5] == "1"
    assert proof["windows"]["IS"]["ambiguous"] == 1
    assert proof["windows"]["IS"]["eligibility_1m_mask"][6:] == "?" * 4
    assert proof["windows"]["IS"]["expected_eligible"] is None
    assert proof["windows"]["OOS"]["eligibility_indeterminate"] == 40
    assert proof["windows"]["OOS"]["known_eligible"] == 0
    with pytest.raises(ReportabilityError, match="STRICT_COVERAGE_INCOMPLETE_WITHHOLD"):
        report_from_saved_bytes(
            result.read_bytes(), source.read_bytes(), strict.read_bytes(),
        )


@pytest.mark.parametrize("mutation,reason", [
    ("no-proof", "STRICT_COVERAGE_PROOF_REQUIRED"),
    ("wrong-binding", "STRICT_PROVENANCE_MISMATCH"),
    ("wrong-eligible-count", "STRICT_ELIGIBILITY_COUNT_MISMATCH"),
    ("phantom-eligible", "INVALID_STRICT_ELIGIBILITY_MASK"),
    ("wrong-expected", "STRICT_EXPECTED_ELIGIBILITY_UNPROVEN"),
    ("wrong-status", "INVALID_STRICT_SCOPE_STATUS"),
    ("fabricated-incomplete", "INVALID_STRICT_INCOMPLETE_REASON"),
])
def test_sf260_b3_rehashed_contradictions_withhold(
    tmp_path, mutation, reason,
):
    from signalforge.research.scenario_reportability import _decode_canonical

    result, source, strict = _sf260_strict_roundtrip(tmp_path, signals=())
    doc = _decode_canonical(result.read_bytes())
    src = _decode_canonical(source.read_bytes())
    strict_doc = _decode_canonical(strict.read_bytes())
    proof = strict_doc["strict_coverage_proof"]
    is_row = proof["windows"]["IS"]
    if mutation == "no-proof":
        del strict_doc["strict_coverage_proof"]
    elif mutation == "wrong-binding":
        proof["binding"]["strategy"]["version"] = "forged"
    elif mutation == "wrong-eligible-count":
        is_row["known_eligible"] = 1
    elif mutation == "phantom-eligible":
        is_row["assessed_1m_mask"] = "1" + is_row["assessed_1m_mask"][1:]
    elif mutation == "wrong-expected":
        is_row["expected_eligible"] = 1
    elif mutation == "wrong-status":
        is_row["status"] = "COMPLETE"
    else:
        is_row["incomplete_reasons"] = ["fake"]
    saved, source_bytes, strict_bytes = _sf283_mutated_saved_bytes(
        doc, src, strict_doc,
    )
    with pytest.raises(ReportabilityError, match=reason):
        report_from_saved_bytes(saved, source_bytes, strict_bytes)


def test_sf260_b3_repeatable_bytes_and_legacy_identity_unchanged(tmp_path):
    from signalforge.research.scenario_reportability import _decode_canonical

    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    a = _sf260_strict_roundtrip(first, signals=())
    b = _sf260_strict_roundtrip(second, signals=())
    assert [x.read_bytes() for x in a] == [x.read_bytes() for x in b]
    saved = _decode_canonical(a[0].read_bytes())
    assert saved["result"]["schema_version"] == "scenario-result-v2"
    assert saved["result"]["scenario_run_id"] == config_hash({
        "domain": "scenario-run-v1", "inputs": saved["manifest"],
    })
    assert saved["result"]["execution_valid"] is False


def test_sf260_b3_rehashed_early_stop_suffix_cannot_become_known_ineligible(tmp_path):
    """An internally rebalanced but fabricated post-stop E/I suffix must withhold."""
    from signalforge.research.scenario_reportability import _decode_canonical

    result, source, strict = _sf260_strict_roundtrip(
        tmp_path, signals=(251,),
        prices={1255: ("100", "105", "98", "100")},
    )
    result_doc = _decode_canonical(result.read_bytes())
    source_doc = _decode_canonical(source.read_bytes())
    strict_doc = _decode_canonical(strict.read_bytes())
    proof = strict_doc["strict_coverage_proof"]
    assert proof["strict_terminated_early"]
    for window in ("IS", "OOS"):
        row = proof["windows"][window]
        unknown = row["eligibility_indeterminate"]
        assert unknown > 0
        row["eligibility_1m_mask"] = row["eligibility_1m_mask"].replace("?", "I")
        row["known_ineligible"] += unknown
        row["eligibility_indeterminate"] = 0
        row["expected_eligible"] = row["known_eligible"]
        row["incomplete_reasons"] = []
        row["status"] = (
            "COMPLETE" if row["known_eligible"] else "ASSESSED_ZERO_ELIGIBLE"
        )
    saved, source_bytes, strict_bytes = _sf283_mutated_saved_bytes(
        result_doc, source_doc, strict_doc,
    )
    with pytest.raises(ReportabilityError, match="STRICT_STOP_MASK_CONTRADICTION"):
        report_from_saved_bytes(saved, source_bytes, strict_bytes)


def test_sf260_b3_dataset_end_armed_uncertainty_is_not_1m_ambiguity(tmp_path):
    """A final completed-candle arm is an outcome, never a fabricated 1m reach."""
    from signalforge.research.scenario_reportability import _decode_canonical

    result, source, strict = _sf260_strict_roundtrip(
        tmp_path, signals=(260,),
    )
    proof = _decode_canonical(strict.read_bytes())["strict_coverage_proof"]
    assert proof["strict_terminated_early"] is False
    assert proof["end_terminal_uncertainty"] == {
        "terminal_state": "unresolved",
        "reasons": ["dataset_end_armed"],
    }
    assert proof["windows"]["OOS"]["ambiguous"] == 0
    assert proof["windows"]["OOS"]["expected_eligible"] == 0
    assert report_from_saved_bytes(
        result.read_bytes(), source.read_bytes(), strict.read_bytes(),
    )["status"] == "COMPLETE_PERSISTED_REPORTABILITY"


def test_sf260_b3_rehashed_known_eligible_unassessed_withholds(tmp_path):
    """Full source traversal alone cannot qualify an unevaluated eligible minute."""
    from signalforge.research.scenario_reportability import _decode_canonical

    result, source, strict = _sf260_strict_roundtrip(tmp_path, signals=())
    result_doc = _decode_canonical(result.read_bytes())
    source_doc = _decode_canonical(source.read_bytes())
    strict_doc = _decode_canonical(strict.read_bytes())
    row = strict_doc["strict_coverage_proof"]["windows"]["IS"]
    row["eligibility_1m_mask"] = "E" + row["eligibility_1m_mask"][1:]
    row["known_eligible"] = 1
    row["known_ineligible"] -= 1
    row["expected_eligible"] = 1
    row["unassessed"] = 1
    row["status"] = "ELIGIBLE_UNASSESSED"
    row["incomplete_reasons"] = ["UNRESOLVED_STRICT_EVALUATION"]
    saved, source_bytes, strict_bytes = _sf283_mutated_saved_bytes(
        result_doc, source_doc, strict_doc,
    )
    with pytest.raises(ReportabilityError, match="STRICT_COVERAGE_INCOMPLETE_WITHHOLD"):
        report_from_saved_bytes(saved, source_bytes, strict_bytes)


def test_sf260_b3_observer_cannot_change_strict_result_identity():
    """The optional audit channel must not change any historical result semantics."""
    source = _source()
    request = _request(source)
    registry = StrategyRegistry((
        StrategyRegistration(
            SEL.strategy_id, SEL.strategy_version,
            lambda params: _SignalAt((251,)),
        ),
    ))
    runner = HistoricalBarExecutionRunner(registry=registry)
    opts = {
        "strategy_selection": request.strategy_selection,
        "engine_calculation_version": request.engine_calculation_version,
        "tick_schedule": None,
        "execution_profile": request.profile,
        "market_session_policy": CONTINUOUS_HISTORICAL_SESSION_POLICY,
        "raw_source": source,
        "measurement_start": request.is_start,
        "continuation_policy": HistoricalContinuationPolicy.FAIL_CLOSED_V1,
    }
    prior = runner.run(source.dataset, **opts)
    seen = []
    audited = runner.run(
        source.dataset, **opts, strict_minute_observer=seen.append,
    )
    assert seen
    assert prior.result_id == audited.result_id
    assert prior.semantic_mapping() == audited.semantic_mapping()


@pytest.mark.parametrize("minutes_past_end", [0, 2])
def test_sf260_b3_r01_rehashed_stop_after_source_end_withholds(
    tmp_path, minutes_past_end,
):
    """A rehashed future stop cannot authenticate a complete strict prefix."""
    from signalforge.research.scenario_reportability import _decode_canonical

    result, source, strict = _sf260_strict_roundtrip(tmp_path, signals=())
    document = _decode_canonical(result.read_bytes())
    source_doc = _decode_canonical(source.read_bytes())
    strict_doc = _decode_canonical(strict.read_bytes())
    source_end = datetime.fromisoformat(
        document["manifest"]["source"]["manifest"]["grid"]["coverage"][0]["end"]
    )
    proof = strict_doc["strict_coverage_proof"]
    proof["strict_terminated_early"] = True
    proof["stop"] = {
        "after_bucket": (
            source_end + timedelta(minutes=minutes_past_end)
        ).isoformat(),
        "certainty": "unresolved",
        "reasons": ["unsupported_strategy_policy"],
    }
    # Fully rehash the forged companion and enclosing result. The attack is
    # semantic, not a broken SHA or malformed canonical document.
    saved, source_bytes, strict_bytes = _sf283_mutated_saved_bytes(
        document, source_doc, strict_doc,
    )
    with pytest.raises(ReportabilityError, match="INVALID_STRICT_STOP"):
        report_from_saved_bytes(saved, source_bytes, strict_bytes)


def test_sf260_b3_r01_final_source_minute_stop_is_not_out_of_range(tmp_path):
    """The final source minute is within the accepted strict stop boundary."""
    from signalforge.research.scenario_reportability import _decode_canonical

    # A 5m signal arms at minute 1295. Keep 1295-1298 above invalidation
    # and below the trigger, so only the final source minute is ambiguous.
    prices = {
        minute: ("100", "100.05", "100", "100")
        for minute in range(1295, 1299)
    }
    prices[1299] = ("100", "105", "98", "100")
    result, source, strict = _sf260_strict_roundtrip(
        tmp_path, signals=(259,), prices=prices,
    )
    document = _decode_canonical(strict.read_bytes())
    source_end = START + timedelta(minutes=MINUTES)
    proof = document["strict_coverage_proof"]
    assert proof["strict_terminated_early"] is True
    assert datetime.fromisoformat(proof["stop"]["after_bucket"]) == (
        source_end - timedelta(minutes=1)
    )
    assert proof["windows"]["OOS"]["eligibility_indeterminate"] == 0
    # A terminal bounded strict ambiguity is a valid observed boundary, not
    # grounds for inventing a post-stop minute or changing strict semantics.
    assert report_from_saved_bytes(
        result.read_bytes(), source.read_bytes(), strict.read_bytes(),
    )["windows"]["OOS"]["strict_reference"]["ambiguous_count"] == 1


# SF-296: independent non-economic saved-byte verification using actual strict engine.
def test_sf296_structural_zero_eligible_complete_without_economics(tmp_path):
    from signalforge.research.prospective_saved_verifier import verify_v2_structure

    result, source, strict = _sf260_strict_roundtrip(tmp_path, signals=())
    assert verify_v2_structure(
        result.read_bytes(), source.read_bytes(), strict.read_bytes(),
    ) == "COMPLETE"


def test_sf296_structural_independent_eligible_complete(tmp_path):
    from signalforge.research.prospective_saved_verifier import verify_v2_structure

    result, source, strict = _sf260_strict_roundtrip(
        tmp_path, signals=(251,),
        prices={1255: ("98", "100", "97", "98")},
    )
    assert verify_v2_structure(
        result.read_bytes(), source.read_bytes(), strict.read_bytes(),
    ) == "COMPLETE"


def test_sf296_structural_genuine_strict_early_stop_withheld(tmp_path):
    from signalforge.research.prospective_saved_verifier import verify_v2_structure

    result, source, strict = _sf260_strict_roundtrip(
        tmp_path, signals=(251,),
        prices={1255: ("100", "105", "98", "100")},
    )
    assert verify_v2_structure(
        result.read_bytes(), source.read_bytes(), strict.read_bytes(),
    ) == "WITHHELD"

def test_sf296_rehashed_invalid_armed_signal_boundary_is_blocked(tmp_path):
    """A valid full hash chain never excuses missing saved lifecycle boundaries."""
    from signalforge.research.prospective_saved_verifier import (
        EvidenceBlocked,
        verify_v2_structure,
    )
    from signalforge.research.scenario_reportability import _decode_canonical

    result, source, strict = _sf260_strict_roundtrip(
        tmp_path, signals=(260,),
    )
    result_doc = _decode_canonical(result.read_bytes())
    source_doc = _decode_canonical(source.read_bytes())
    strict_doc = _decode_canonical(strict.read_bytes())
    assert result_doc["result"]["outcomes"][0]["state"] == "ARMED"
    result_doc["result"]["outcomes"][0]["signal_interval_end"] = None
    saved, src, st = _sf283_mutated_saved_bytes(
        result_doc, source_doc, strict_doc,
    )
    with pytest.raises(EvidenceBlocked):
        verify_v2_structure(saved, src, st)


@pytest.mark.parametrize("mutation", [
    "expired-unknown-reason",
    "expired-validity-boundary",
    "rejected-reason",
    "rejected-attempted-entry",
    "blocked-unknown-opportunity",
    "blocked-duplicate-interval",
    "blocked-incorrect-state",
    "duplicate-closed-exit-bucket",
])
def test_sf296_f1_rehashed_non_economic_lifecycle_parity(
    tmp_path, monkeypatch, capsys, mutation,
):
    """04 F1: genuine producer bytes, independently rebound canonical identities.

    All contradictions are rehashed so failure cannot be attributed to an
    invalid SHA or malformed canonical envelope. The operator-visible public
    status is separately asserted without exposing economic/OOS fields.
    """
    from scripts import sf296_guarded_v2 as op
    from signalforge.research.prospective_saved_verifier import (
        EvidenceBlocked,
        verify_v2_structure,
    )
    from signalforge.research.scenario_reportability import _decode_canonical

    prices = {1255: ("98", "100", "97", "98")}
    signals = (251,)
    if mutation.startswith("expired-"):
        # Real runner produces an expiry from an unfilled armed signal.
        prices = {
            i: ("100", "100.05", "100", "100")
            for i in range(1255, 1260)
        }
    if mutation == "duplicate-closed-exit-bucket":
        # Established SF-283 two-close fixture; both exits are genuine runner
        # outcomes, though their same-bar stop/target paths are strict-ambiguous.
        signals = (251, 253)
        prices = {
            1255: ("100", "105", "98", "100"),
            1265: ("100", "105", "98", "100"),
        }

    result_path, source_path, strict_path = _sf260_strict_roundtrip(
        tmp_path, signals=signals, prices=prices,
    )
    original = (
        result_path.read_bytes(), source_path.read_bytes(),
        strict_path.read_bytes(),
    )
    if mutation == "duplicate-closed-exit-bucket":
        # Isolate the lifecycle/exit-bucket rule from strict source ambiguity
        # only in this test. All three canonical documents still come from
        # genuine independent producers and are fully rebound below.
        monkeypatch.setattr(
            "signalforge.research.prospective_saved_verifier._strict_reference",
            lambda *_: None,
        )
    if mutation in (
        "rejected-reason", "rejected-attempted-entry",
        "blocked-unknown-opportunity", "blocked-duplicate-interval",
        "blocked-incorrect-state",
    ):
        assert verify_v2_structure(*original) == "COMPLETE"

    result_doc = _decode_canonical(original[0])
    source_doc = _decode_canonical(original[1])
    strict_doc = _decode_canonical(original[2])
    result = result_doc["result"]
    first = result["outcomes"][0]

    if mutation.startswith("expired-"):
        assert first["state"] == "EXPIRED"
        if mutation == "expired-unknown-reason":
            first["reason"] = "UNSUPPORTED_EXPIRY"
        else:
            first["reason"] = "VALIDITY_WINDOW_END"
            first["valid_until_boundary"] = (
                START + timedelta(minutes=MINUTES + 5)
            ).isoformat()
    elif mutation.startswith("rejected-"):
        # An otherwise canonical record is reclassified to expose the
        # rejection-specific boundary/reason validation, not its hashes.
        first["state"] = "REJECTED"
        first["entry_bucket"] = None
        first["exit_bucket"] = None
        first["r"] = None
        first["attempted_entry_bucket"] = None
        first["reason"] = (
            "INVALID_RISK_REASON" if mutation == "rejected-reason"
            else "NON_POSITIVE_OR_UNSUPPORTED_RISK"
        )
    elif mutation.startswith("blocked-"):
        row = {
            "interval_start": (START + timedelta(minutes=1260)).isoformat(),
            "interval_end": (START + timedelta(minutes=1265)).isoformat(),
            "blocking_opportunity_id": (
                "no-such-opportunity" if mutation == "blocked-unknown-opportunity"
                else first["opportunity_id"]
            ),
            "blocking_state": (
                "INVALID_STATE" if mutation == "blocked-incorrect-state"
                else "ARMED"
            ),
        }
        result["blocked_decisions"].append(row)
        if mutation == "blocked-duplicate-interval":
            result["blocked_decisions"].append(dict(row))
        result["blocked_actionable_count"] = len(result["blocked_decisions"])
    else:
        assert len(result["outcomes"]) == 2
        second = result["outcomes"][1]
        assert first["state"] == second["state"] == "CLOSED"
        second["exit_bucket"] = first["exit_bucket"]
        second["terminal_event_bucket"] = first["terminal_event_bucket"]

    rehashed = _sf283_mutated_saved_bytes(
        result_doc, source_doc, strict_doc,
    )
    assert rehashed[0] != original[0]
    with pytest.raises(EvidenceBlocked, match="INVALID_EVIDENCE"):
        verify_v2_structure(*rehashed)

    # Supplemental public-path check: replace only the private custody read
    # with this independently rehashed payload, not the structural verifier.
    monkeypatch.setattr(
        op, "_verify_set", lambda *_: verify_v2_structure(*rehashed),
    )
    assert op.main([
        "--verify", "--root", str(tmp_path),
        "--profile", "REFERENCE_RAW", "--attempt", "1",
    ]) == 1
    public = capsys.readouterr()
    assert public.err == ""
    assert public.out.count("\n") == 1
    assert json.loads(public.out) == op._status("VALIDATION_BLOCKED")
    assert "gross" not in public.out.lower()
    assert "OOS" not in public.out


def _sf293_independent_roundtrip(
    tmp_path: Path, *, signals: tuple[int, ...] = (251,),
    prices: dict[int, tuple[str, str, str, str]] | None = None,
    split_minute: int = 1260,
    profile: HistoricalExecutionAssumptionProfile | None = None,
):
    """Real synthetic runner plus independent ADR-011 strict/source producers.

    The default CLOSED trace is determined by an observed-open entry with
    no competing barrier and a later observed-open target exit.
    """
    if prices is None:
        prices = {
            1255: ("100.2", "100.21", "100.1", "100.2"),
            1256: ("101", "101", "100.9", "101"),
        }
    result, source, strict = _sf260_strict_roundtrip(
        tmp_path, signals=signals, prices=prices, split_minute=split_minute,
        profile=profile,
    )
    baseline = report_from_saved_bytes(
        result.read_bytes(), source.read_bytes(), strict.read_bytes(),
    )
    return baseline, result, source, strict


def _sf293_test_cost_assumptions(document: bytes, *, rate: str = "0.001",
                                funding: str = "0.05") -> dict[str, object]:
    """Synthetic-only explicit cost evidence for SF-293 Slice 2 regression."""
    from signalforge.research.scenario_reportability import _decode_canonical

    decoded = _decode_canonical(document)
    window = decoded["manifest"]["session_and_window"]
    begin, end = window["is_start"], window["measured_end"]
    components = [
        {
            "id": f"test-{kind.lower()}", "kind": kind,
            "side": "ENTRY" if kind == "ENTRY_FEE" else "EXIT",
            "basis": "MODELED_FILL_NOTIONAL", "rate": rate,
            "unit": "DECIMAL_RATE_OF_NOTIONAL",
            "source_id": "TEST_ONLY:independent-synthetic-fee-oracle",
            "source_revision": "1",
            "overlap_policy": "INCREMENTAL_NOT_IN_RAW_FILL",
            "effective_start": begin, "effective_end": end,
        }
        for kind in ("ENTRY_FEE", "EXIT_FEE")
    ]
    funding_events = [
        {
            "id": f"test-funding-{i}",
            "opportunity_id": item["opportunity_id"],
            "bucket": item["exit_bucket"],
            "signed_debit_quote": funding,
            "source_id": "TEST_ONLY:funding-at-modelled-close",
            "source_revision": "1",
            "unit": "TEST_QUOTE",
            "side": "LONG",
            "basis": "MODELED_HOLDING_BUCKET_TEST_CHARGE",
            "overlap_policy": "INCREMENTAL_NOT_IN_RAW_FILL",
        }
        for i, item in enumerate(decoded["result"]["outcomes"])
        if item["state"] == "CLOSED"
    ]
    return {
        "contract": "sf293-slice2-test-cost-assumptions-v1",
        "source_kind": "SYNTHETIC_TEST_ONLY",
        "model_id": "independent-synthetic-unit-oracle",
        "model_version": "1",
        "currency": "TEST_QUOTE",
        "payoff": "LINEAR_ONE_UNIT_LONG_TEST_ONLY",
        "quantity": "1",
        "effective_start": begin, "effective_end": end,
        "components": components,
        "funding_events": funding_events,
    }


def test_sf293_slice2_independent_a_b_and_three_close_drawdown_oracles():
    """Hand-calculated oracle: chronological three-close DD, not two-close."""
    from signalforge.research._synthetic_cost_r import _aggregate, _trade_math

    fee = Decimal("0.001")
    funding = Decimal("0.05")
    a = _trade_math(entry=Decimal(100), stop=Decimal(99), exit=Decimal(102),
                    entry_rate=fee, exit_rate=fee, funding_debit=funding)
    b = _trade_math(entry=Decimal(100), stop=Decimal(99), exit=Decimal("99.5"),
                    entry_rate=fee, exit_rate=fee, funding_debit=funding)
    assert a["gross_r"] == Decimal("2")
    assert a["entry_fee_quote"] == Decimal("0.100")
    assert a["exit_fee_quote"] == Decimal("0.102")
    assert a["incremental_cost_quote"] == Decimal("0.252")
    assert a["adjusted_r"] == Decimal("1.748")
    assert b["gross_r"] == Decimal("-0.5")
    assert b["incremental_cost_quote"] == Decimal("0.2495")
    assert b["adjusted_r"] == Decimal("-0.7495")
    edge = _trade_math(
        entry=Decimal(100), stop=Decimal(99), exit=Decimal("100.1"),
        entry_rate=fee, exit_rate=fee, funding_debit=funding,
    )
    assert edge["gross_r"] == Decimal("0.1")
    assert edge["incremental_cost_quote"] == Decimal("0.2501")
    assert edge["adjusted_r"] == Decimal("-0.1501")

    def record(r: dict[str, Decimal], minute: int) -> dict[str, str]:
        return {
            "exit_bucket": (START + timedelta(minutes=minute)).isoformat(),
            "gross_r": str(r["gross_r"]),
            "adjusted_r": str(r["adjusted_r"]),
            "cost_r": str(r["cost_r"]),
            "entry_fee_quote": str(r["entry_fee_quote"]),
            "exit_fee_quote": str(r["exit_fee_quote"]),
            "funding_debit_quote": str(r["funding_debit_quote"]),
        }

    two_ab = _aggregate([record(a, 1255), record(b, 1265)], 2)
    two_ba = _aggregate([record(b, 1255), record(a, 1265)], 2)
    for pair in (two_ab, two_ba):
        assert Decimal(pair["sum_gross_r"]) == Decimal("1.500")
        assert Decimal(pair["sum_adjusted_r"]) == Decimal("0.9985")
        assert Decimal(pair["mean_gross_r"]["value"]) == Decimal("0.750")
        assert Decimal(pair["mean_adjusted_r"]["value"]) == Decimal("0.49925")
        assert Decimal(pair["adjusted_profit_factor_r"]["value"]) == (
            Decimal("1.748") / Decimal("0.7495")
        )
        assert Decimal(pair["max_cumulative_adjusted_r_drawdown"]["value"]) == Decimal(
            "0.7495"
        )

    # Unsorted input intentionally proves the saved modeled close bucket
    # controls chronology, not the list's presentation order.
    abc = _aggregate([record(b, 1275), record(a, 1255), record(b, 1265)], 3)
    bac = _aggregate([record(b, 1255), record(b, 1275), record(a, 1265)], 3)
    for triple in (abc, bac):
        assert triple["count"] == 3
        assert Decimal(triple["sum_adjusted_r"]) == Decimal("0.2490")
        assert Decimal(triple["mean_adjusted_r"]["value"]) == Decimal("0.0830")
        assert Decimal(triple["adjusted_profit_factor_r"]["value"]) == (
            Decimal("1.748") / Decimal("1.499")
        )
        assert triple["wins"] == 1 and triple["losses"] == 2
    assert Decimal(abc["max_cumulative_adjusted_r_drawdown"]["value"]) == Decimal(
        "1.4990"
    )
    assert Decimal(bac["max_cumulative_adjusted_r_drawdown"]["value"]) == Decimal(
        "0.7495"
    )
    assert [row["adjusted_r"] for row in abc["trades"]] == [
        "1.748", "-0.7495", "-0.7495",
    ]
    assert [row["adjusted_r"] for row in bac["trades"]] == [
        "-0.7495", "1.748", "-0.7495",
    ]
    with pytest.raises(ValueError, match="INVALID"):
        _aggregate([record(a, 1255), record(b, 1255)], 2)


def test_sf293_slice2_saved_bytes_matched_cohort_provenance_no_mutation(tmp_path):
    from signalforge.research._synthetic_cost_r import _calculate_synthetic_cost_r

    original, result, source, strict = _sf293_independent_roundtrip(tmp_path)
    raw = (result.read_bytes(), source.read_bytes(), strict.read_bytes())
    assumptions = _sf293_test_cost_assumptions(raw[0])
    calculated = _calculate_synthetic_cost_r(*raw, assumptions)
    assert calculated["status"] == "SYNTHETIC_TEST_ONLY_CALCULATED"
    assert calculated["source_kind"] == "SYNTHETIC_TEST_ONLY"
    assert calculated["execution_valid"] is False
    assert calculated["study_outcome"] == "NOT_PREREGISTERED"
    assert calculated["scenario_result_id"] == original["scenario_result_id"]
    assert calculated["closed_cohort_reconciliation"] == original[
        "closed_cohort_reconciliation"
    ]
    closed = calculated["windows"]["IS"]["economics"]
    assert calculated["windows"]["IS"]["gross_economics"] == (
        original["windows"]["IS"]["economics"]
    )
    assert calculated["windows"]["OOS"]["gross_economics"] == (
        original["windows"]["OOS"]["economics"]
    )
    assert closed["count"] == 1
    assert Decimal(closed["component_totals_quote"]["entry_fee_quote"]) > 0
    assert Decimal(closed["component_totals_quote"]["exit_fee_quote"]) > 0
    assert Decimal(closed["component_totals_quote"]["funding_debit_quote"]) == (
        Decimal("0.05")
    )
    assert Decimal(closed["sum_gross_r"]) == Decimal(
        original["windows"]["IS"]["economics"]["sum_gross_r"]
    )
    assert Decimal(closed["sum_adjusted_r"]) < Decimal(closed["sum_gross_r"])
    assert closed["trades"][0]["opportunity_id"]
    assert calculated["windows"]["IS"]["population"]["source_quality"] == (
        original["windows"]["IS"]["source_quality"]
    )
    assert calculated["windows"]["IS"]["population"]["strict_reference"] == (
        original["windows"]["IS"]["strict_reference"]
    )
    assert (result.read_bytes(), source.read_bytes(), strict.read_bytes()) == raw
    assert _calculate_synthetic_cost_r(*raw, assumptions) == calculated


def test_sf293_slice2_zero_cohort_and_known_zero_strict_are_not_missing(tmp_path):
    from signalforge.research._synthetic_cost_r import _calculate_synthetic_cost_r

    result, source, strict = _sf260_strict_roundtrip(tmp_path, signals=())
    raw = (result.read_bytes(), source.read_bytes(), strict.read_bytes())
    calculated = _calculate_synthetic_cost_r(
        *raw, _sf293_test_cost_assumptions(raw[0]),
    )
    for name in ("IS", "OOS"):
        economics = calculated["windows"][name]["economics"]
        assert economics["count"] == 0
        assert economics["mean_adjusted_r"]["reason"] == "NO_CLOSED_TRADES"
        assert economics["adjusted_profit_factor_r"]["reason"] == "NO_CLOSED_TRADES"
        assert economics["max_cumulative_adjusted_r_drawdown"]["value"] == "0"
        assert calculated["windows"][name]["population"]["strict_reference"][
            "assessment"
        ] == "ASSESSED_ZERO_ELIGIBLE"


@pytest.mark.parametrize("mutation,expected", [
    ("missing-funding", "WITHHELD"),
    ("duplicate-funding", "INVALID"),
    ("funding-basis", "INVALID"),
    ("duplicate-fee-identity", "INVALID"),
    ("fee-overlap", "INVALID"),
    ("fee-source-real", "INVALID"),
    ("wrong-currency", "INVALID"),
    ("missing-fee", "WITHHELD"),
    ("outside-funding", "INVALID"),
    ("float-rate", "INVALID"),
    ("unsupported-payoff", "INVALID"),
    ("nonsynthetic", "INVALID"),
    ("swapped-companion", "INVALID"),
])
def test_sf293_slice2_bad_costs_or_rehashed_saved_evidence_block(
    tmp_path, mutation, expected,
):
    from signalforge.config.identity import canonical_config_json
    from signalforge.research._synthetic_cost_r import (
        _calculate_synthetic_cost_r,
        _SyntheticCostBlocked,
    )
    from signalforge.research.scenario_reportability import _decode_canonical

    _, result, source, strict = _sf293_independent_roundtrip(tmp_path)
    raw = (result.read_bytes(), source.read_bytes(), strict.read_bytes())
    assumptions = _sf293_test_cost_assumptions(raw[0])
    if mutation == "missing-funding":
        assumptions["funding_events"] = []
    elif mutation == "duplicate-funding":
        assumptions["funding_events"].append(dict(assumptions["funding_events"][0]))
    elif mutation == "funding-basis":
        assumptions["funding_events"][0]["basis"] = "UNKNOWN_NOTIONAL"
    elif mutation == "duplicate-fee-identity":
        assumptions["components"][1]["id"] = assumptions["components"][0]["id"]
    elif mutation == "fee-overlap":
        assumptions["components"][0]["overlap_policy"] = "RAW_SLIPPAGE_AGAIN"
    elif mutation == "fee-source-real":
        assumptions["components"][0]["source_id"] = "real-exchange"
    elif mutation == "wrong-currency":
        assumptions["currency"] = "USD"
    elif mutation == "missing-fee":
        assumptions["components"] = assumptions["components"][:1]
    elif mutation == "outside-funding":
        assumptions["funding_events"][0]["bucket"] = START.isoformat()
    elif mutation == "float-rate":
        assumptions["components"][0]["rate"] = 0.001
    elif mutation == "unsupported-payoff":
        assumptions["payoff"] = "INVERSE_BTC"
    elif mutation == "nonsynthetic":
        document = _decode_canonical(raw[0])
        document["manifest"]["strategy"]["synthetic_fixture_identity"] = None
        raw = ((canonical_config_json(document) + "\n").encode(),
               raw[1], raw[2])
    elif mutation == "swapped-companion":
        raw = (raw[0], raw[2], raw[1])
    with pytest.raises(_SyntheticCostBlocked) as blocked:
        _calculate_synthetic_cost_r(*raw, assumptions)
    assert blocked.value.disposition == expected


def test_sf293_slice2_adverse_raw_profile_not_charged_twice(tmp_path):
    from signalforge.research._synthetic_cost_r import _calculate_synthetic_cost_r

    _, result, source, strict = _sf293_independent_roundtrip(
        tmp_path, profile=HistoricalExecutionAssumptionProfile.adverse_raw(),
    )
    raw = (result.read_bytes(), source.read_bytes(), strict.read_bytes())
    assumption = _sf293_test_cost_assumptions(raw[0], rate="0")
    calculated = _calculate_synthetic_cost_r(*raw, assumption)
    assert calculated["profile_id"] == "ADVERSE_RAW"
    for name in ("IS", "OOS"):
        for item in calculated["windows"][name]["economics"]["trades"]:
            assert Decimal(item["entry_fee_quote"]) == 0
            assert Decimal(item["exit_fee_quote"]) == 0
            assert Decimal(item["cost_r"]) == (
                Decimal(item["funding_debit_quote"]) /
                Decimal(item["risk_quote"])
            )


@pytest.mark.parametrize("case", [
    "cross-window", "open-censored", "expired", "armed-censored",
])
def test_sf293_slice2_preserves_entire_cohort_and_censor_population(
    tmp_path, case,
):
    from signalforge.research._synthetic_cost_r import _calculate_synthetic_cost_r

    prices = {}
    signals = (251,)
    split = 1260
    if case == "cross-window":
        # Use the independently strict-determinate open-entry / next-minute
        # open-exit fixture; same-bar STOP/TARGET would legitimately WITHHOLD.
        prices = {
            1255: ("100.2", "100.21", "100.1", "100.2"),
            1256: ("101", "101", "100.9", "101"),
        }
        split = 1255
    elif case == "open-censored":
        prices = {
            i: ("100.2", "100.21", "100.1", "100.2")
            for i in range(1255, MINUTES)
        }
    elif case == "expired":
        prices = {
            i: ("100", "100.05", "100", "100")
            for i in range(1255, 1260)
        }
    else:
        signals = (260,)
    baseline, result, source, strict = _sf293_independent_roundtrip(
        tmp_path, prices=prices if prices else None,
        signals=signals, split_minute=split,
    )
    raw = (result.read_bytes(), source.read_bytes(), strict.read_bytes())
    adjusted = _calculate_synthetic_cost_r(
        *raw, _sf293_test_cost_assumptions(raw[0]),
    )
    assert adjusted["closed_cohort_reconciliation"] == baseline[
        "closed_cohort_reconciliation"
    ]
    assert adjusted["windows"]["IS"]["economics"]["count"] == 0
    assert adjusted["windows"]["OOS"]["economics"]["count"] == 0
    for window in ("IS", "OOS"):
        original = baseline["windows"][window]
        current = adjusted["windows"][window]["population"]
        assert current["actionable_accepted_signals"] == original[
            "actionable_accepted_signals"
        ]
        assert current["source_quality"] == original["source_quality"]
        assert current["strict_reference"] == original["strict_reference"]
        assert current["lifecycle_by_signal_window"] == original[
            "lifecycle_by_signal_window"
        ]
    if case == "cross-window":
        assert adjusted["closed_cohort_reconciliation"]["CROSS_WINDOW"] == 1
    else:
        state = {
            "open-censored": "OPEN", "expired": "EXPIRED",
            "armed-censored": "ARMED",
        }[case]
        assert sum(
            adjusted["windows"][window]["population"][
                "lifecycle_by_signal_window"
            ].get(state, 0)
            for window in ("IS", "OOS")
        ) == 1


def test_sf293_slice2_rehashed_contradictory_saved_r_blocks_without_metrics(tmp_path):
    from signalforge.research._synthetic_cost_r import (
        _calculate_synthetic_cost_r,
        _SyntheticCostBlocked,
    )
    from signalforge.research.scenario_reportability import _decode_canonical

    _, result, source, strict = _sf293_independent_roundtrip(tmp_path)
    original = (result.read_bytes(), source.read_bytes(), strict.read_bytes())
    document = _decode_canonical(original[0])
    source_doc = _decode_canonical(original[1])
    strict_doc = _decode_canonical(original[2])
    document["result"]["outcomes"][0]["r"] = Decimal("888")
    rebound = _sf283_mutated_saved_bytes(document, source_doc, strict_doc)
    assert rebound[0] != original[0]
    with pytest.raises(_SyntheticCostBlocked) as blocked:
        _calculate_synthetic_cost_r(
            *rebound, _sf293_test_cost_assumptions(original[0]),
        )
    assert blocked.value.disposition == "INVALID"


def test_sf293_slice2_saved_byte_replay_independent_of_decimal_context(tmp_path):
    """The ambient caller's Decimal precision cannot alter a replay."""
    from decimal import localcontext

    from signalforge.research._synthetic_cost_r import _calculate_synthetic_cost_r

    _, result, source, strict = _sf293_independent_roundtrip(tmp_path)
    raw = (result.read_bytes(), source.read_bytes(), strict.read_bytes())
    assumptions = _sf293_test_cost_assumptions(raw[0])
    with localcontext() as ctx:
        ctx.prec = 6
        low = _calculate_synthetic_cost_r(*raw, assumptions)
    with localcontext() as ctx:
        ctx.prec = 48
        high = _calculate_synthetic_cost_r(*raw, assumptions)
    assert low == high
    assert low["windows"]["IS"]["economics"]["count"] == 1


def test_sf293_f1_legacy_caller_authored_strict_rejected_even_when_rehashed(tmp_path):
    """SF-283 legacy compatibility stays intact; SF-293 never promotes it."""
    from signalforge.research._synthetic_cost_r import (
        _calculate_synthetic_cost_r,
        _SyntheticCostBlocked,
    )
    from signalforge.research.prospective_saved_verifier import (
        EvidenceBlocked,
        verify_v2_structure,
    )
    from signalforge.research.scenario_reportability import _decode_canonical

    _, _, result, source, strict = _sf283_roundtrip(tmp_path, signals=())
    doc = _decode_canonical(result.read_bytes())
    src = _decode_canonical(source.read_bytes())
    st = _decode_canonical(strict.read_bytes())
    assert st["producer_id"] == "synthetic-independent-strict-diagnostic-v1"
    assert "strict_coverage_proof" not in st
    # A newly canonical, correctly rebound legacy evidence set cannot bypass
    # independent producer qualification even though SF-283 accepts it.
    st["sf293_test_only_legacy_note"] = "properly-rehashed-compatibility-only"
    rebound = _sf283_mutated_saved_bytes(doc, src, st)
    assert report_from_saved_bytes(*rebound)["status"] == (
        "COMPLETE_PERSISTED_REPORTABILITY"
    )
    with pytest.raises(EvidenceBlocked, match="INVALID_EVIDENCE"):
        verify_v2_structure(*rebound)
    with pytest.raises(_SyntheticCostBlocked) as blocked:
        _calculate_synthetic_cost_r(
            *rebound, _sf293_test_cost_assumptions(rebound[0]),
        )
    assert blocked.value.disposition == "INVALID"


def test_sf293_f1_independent_strict_early_stop_withheld_not_invalid(tmp_path):
    """Genuine ADR-011 ambiguity retains unknown suffix, no cost metrics."""
    from signalforge.research._synthetic_cost_r import (
        _calculate_synthetic_cost_r,
        _SyntheticCostBlocked,
    )
    from signalforge.research.prospective_saved_verifier import verify_v2_structure
    from signalforge.research.scenario_reportability import _decode_canonical

    result, source, strict = _sf260_strict_roundtrip(
        tmp_path, signals=(251,),
        prices={1255: ("100", "105", "98", "100")},
    )
    raw = (result.read_bytes(), source.read_bytes(), strict.read_bytes())
    strict_doc = _decode_canonical(raw[2])
    assert strict_doc["producer_id"] == "adr011-fail-closed-independent-strict-v1"
    assert strict_doc["strict_coverage_proof"]["strict_terminated_early"] is True
    assert verify_v2_structure(*raw) == "WITHHELD"
    with pytest.raises(_SyntheticCostBlocked) as blocked:
        _calculate_synthetic_cost_r(
            *raw, _sf293_test_cost_assumptions(raw[0]),
        )
    assert blocked.value.disposition == "WITHHELD"


def test_sf293_f1_genuine_independent_closed_producer_lineage(tmp_path):
    """Accepted CLOSED economics start from independently produced strict proof."""
    from signalforge.research._synthetic_cost_r import _calculate_synthetic_cost_r
    from signalforge.research.prospective_saved_verifier import verify_v2_structure
    from signalforge.research.scenario_reportability import _decode_canonical

    baseline, result, source, strict = _sf293_independent_roundtrip(tmp_path)
    raw = (result.read_bytes(), source.read_bytes(), strict.read_bytes())
    assert verify_v2_structure(*raw) == "COMPLETE"
    assert _decode_canonical(raw[1])["producer_id"] == (
        "canonical-source-grid-classifier-v1"
    )
    proof = _decode_canonical(raw[2])["strict_coverage_proof"]
    assert proof["producer_id"] == "adr011-fail-closed-independent-strict-v1"
    assert proof["strict_terminated_early"] is False
    assert baseline["closed_cohort_reconciliation"]["IS_CONTAINED"] == 1
    calculated = _calculate_synthetic_cost_r(
        *raw, _sf293_test_cost_assumptions(raw[0]),
    )
    assert calculated["windows"]["IS"]["economics"]["count"] == 1
    assert calculated["windows"]["IS"]["economics"]["trades"][0][
        "incremental_cost_quote"
    ] != "0"


# SF-293 Slice 3: genuine synthetic producer + exact local-grant IS release.
def _sf293_slice3_fixture(
    root: Path, name: str, *,
    signals: tuple[int, ...] = (251,),
    prices: dict[int, tuple[str, str, str, str]] | None = None,
    split_minute: int = 1260,
    include_oos_funding: bool = True,
) -> tuple[Path, dict[str, object]]:
    from hashlib import sha256

    from signalforge.research.scenario_reportability import _decode_canonical

    root.mkdir(mode=0o700, exist_ok=True)
    root.chmod(0o700)
    folder = root / name
    folder.mkdir(mode=0o700)
    if prices is None:
        prices = {
            1255: ("100.2", "100.21", "100.1", "100.2"),
            1256: ("101", "101", "100.9", "101"),
        }
    result, source, strict = _sf260_strict_roundtrip(
        folder, signals=signals, prices=prices, split_minute=split_minute,
    )
    # Production-like synthetic private admission: independent producers
    # write standard 0644 fixtures; the trusted local custodian stages 0600
    # immutable inputs before the release facade may read them.
    for artifact in (result, source, strict):
        artifact.chmod(0o600)
    raw = (result.read_bytes(), source.read_bytes(), strict.read_bytes())
    env = _decode_canonical(raw[0])
    costs = _sf293_test_cost_assumptions(raw[0])
    if not include_oos_funding:
        costs["funding_events"] = [
            event for event in costs["funding_events"]
            if datetime.fromisoformat(event["bucket"]) <
               datetime.fromisoformat(
                   env["manifest"]["session_and_window"]["oos_start"]
               )
        ]
    cost_bytes = json.dumps(costs, sort_keys=True, separators=(",", ":")).encode()
    cost_path = folder / "test-cost-assumptions.json"
    cost_path.write_bytes(cost_bytes)
    cost_path.chmod(0o600)
    win = env["manifest"]["session_and_window"]
    grant: dict[str, object] = {
        "contract": "sf293-slice3-test-only-local-grant-v1",
        "grant_kind": "SYNTHETIC_TEST_ONLY_LOCAL_FIXTURE",
        "grant_id": name,
        "study_id": "synthetic-is-study",
        "matrix_revision": "matrix-one",
        "approved": True,
        "revoked": False,
        "recipient": "test-owner",
        "scope": "IS_ONLY",
        "not_before": "2020-01-01T00:00:00+00:00",
        "expires": "2099-01-01T00:00:00+00:00",
        "repository_revision": env["manifest"]["implementation"]["revision"],
        "profile_id": env["manifest"]["fills"]["profile_id"],
        "scenario_result_id": env["scenario_result_id"],
        "is_start": win["is_start"],
        "oos_start": win["oos_start"],
        "cost_model_id": costs["model_id"],
        "cost_model_version": costs["model_version"],
        "result_sha256": sha256(raw[0]).hexdigest(),
        "source_sha256": sha256(raw[1]).hexdigest(),
        "strict_sha256": sha256(raw[2]).hexdigest(),
        "cost_sha256": sha256(cost_bytes).hexdigest(),
    }
    grant_path = folder / "test-only-grant.json"
    grant_path.write_text(json.dumps(grant, sort_keys=True))
    grant_path.chmod(0o600)
    return folder, grant


def test_sf293_slice3_cli_is_only_independent_positive_and_no_oos(tmp_path, capsys):
    from scripts.sf293_is_only_report import main

    root = tmp_path / "synthetic-custody"
    _sf293_slice3_fixture(root, "valid-positive")
    exit_code = main([
        "--root", str(root), "--set", "valid-positive",
        "--recipient", "test-owner",
    ])
    output = capsys.readouterr()
    assert exit_code == 0 and output.err == ""
    data = json.loads(output.out)
    assert data["status"] == "IS_ONLY_QUALIFIED"
    assert data["oos"] == "SEALED"
    assert data["custody_tier"] == "LOCAL_SYNTHETIC_T1_NOT_T2"
    assert data["closed_is_contained"] == 1
    assert Decimal(data["gross_r"]["sum_gross_r"]) == Decimal("3.2")
    # Independent hand-calculated oracle: E=100.2, S=99.95, X=101,
    # risk=.25; fee entry=.1002, exit=.101, funding=.05; adjusted=2.1952R.
    assert Decimal(data["adjusted_r"]["sum_adjusted_r"]) == Decimal("2.1952")
    assert Decimal(data["adjusted_r"]["component_totals_quote"][
        "entry_fee_quote"
    ]) == Decimal("0.1002")
    assert Decimal(data["adjusted_r"]["component_totals_quote"][
        "exit_fee_quote"
    ]) == Decimal("0.101")
    assert data["adjusted_r"]["component_totals_quote"]["funding_debit_quote"] == (
        "0.05"
    )
    assert data["gross_r"]["profit_factor_r"]["reason"] == "NO_LOSING_R"
    forbidden = (
        "OOS_CONTAINED", "CROSS_WINDOW", "OOS_MINUS_IS",
        "scenario_result_id", "result_sha256", "strict_sha256",
        "grant_id", "exit_bucket", "trades", "realised_r_sorted",
        "windows", "source-quality.json",
    )
    assert not any(token in output.out for token in forbidden)
    assert not list(root.rglob("*report*"))


def test_sf293_slice3_cli_known_zero_and_undefined(tmp_path, capsys):
    from scripts.sf293_is_only_report import main

    root = tmp_path / "synthetic-custody"
    _sf293_slice3_fixture(root, "no-trades", signals=(), prices={})
    code = main(["--root", str(root), "--set", "no-trades",
                 "--recipient", "test-owner"])
    data = json.loads(capsys.readouterr().out)
    assert code == 0
    assert data["closed_is_contained"] == 0
    assert data["is_strict_reference"]["assessment"] == "ASSESSED_ZERO_ELIGIBLE"
    assert data["gross_r"]["profit_factor_r"]["reason"] == "NO_CLOSED_TRADES"
    assert data["adjusted_r"]["mean_adjusted_r"]["reason"] == "NO_CLOSED_TRADES"


@pytest.mark.parametrize("case", [
    "wrong-recipient", "revoked", "stale-grant", "wrong-scope",
    "expired", "unsupported-option",
])
def test_sf293_slice3_cli_default_denial_no_leak(tmp_path, capsys, case):
    from scripts.sf293_is_only_report import main

    root = tmp_path / "synthetic-custody"
    folder, grant = _sf293_slice3_fixture(root, "denial")
    options = ["--root", str(root), "--set", "denial",
               "--recipient", "test-owner"]
    if case == "wrong-recipient":
        options[-1] = "stranger"
    elif case == "revoked":
        grant["revoked"] = True
    elif case == "wrong-scope":
        grant["scope"] = "IS_AND_OOS"
    elif case == "expired":
        grant["expires"] = "2021-01-01T00:00:00+00:00"
    elif case == "stale-grant":
        grant["result_sha256"] = "0" * 64
    elif case == "unsupported-option":
        options += ["--show-oos"]
    (folder / "test-only-grant.json").write_text(json.dumps(grant, sort_keys=True))
    code = main(options)
    stream = capsys.readouterr()
    assert code == 1 and stream.err == ""
    assert json.loads(stream.out) == {
        "contract": "sf293-slice3-synthetic-is-only-v1",
        "status": "RELEASE_BLOCKED", "oos": "SEALED",
    }


def test_sf293_slice3_is_equal_for_separately_granted_oos_variants(tmp_path, capsys):
    from scripts.sf293_is_only_report import main

    root = tmp_path / "synthetic-custody"
    # Signal ending at split IS, entry bucket at split OOS. Different future
    # OOS modeled closes cannot alter IS right-censored ARMED population.
    a = {1255: ("100.2", "100.21", "100.1", "100.2"),
         1256: ("101", "101", "100.9", "101")}
    b = {
        i: ("100", "100.05", "100", "100")
        for i in range(1255, 1260)
    }
    first, _ = _sf293_slice3_fixture(
        root, "oos-one", prices=a, split_minute=1255,
    )
    second, _ = _sf293_slice3_fixture(
        root, "oos-two", prices=b, split_minute=1255,
    )
    from signalforge.research.scenario_reportability import _decode_canonical
    final_a = _decode_canonical(
        (first / "scenario-result.json").read_bytes()
    )["result"]["outcomes"][0]["state"]
    final_b = _decode_canonical(
        (second / "scenario-result.json").read_bytes()
    )["result"]["outcomes"][0]["state"]
    assert final_a == "CLOSED" and final_b == "EXPIRED"
    outputs = []
    for name in ("oos-one", "oos-two"):
        code = main(["--root", str(root), "--set", name,
                     "--recipient", "test-owner"])
        streams = capsys.readouterr()
        assert code == 0 and streams.err == ""
        outputs.append(streams.out)
    assert outputs[0] == outputs[1]
    result = json.loads(outputs[0])
    assert result["closed_is_contained"] == 0
    assert result["cutoff_lifecycle"]["right_censored_armed"] == 1


def test_sf293_slice3_is_oos_funding_omission_no_release_change(tmp_path, capsys):
    from scripts.sf293_is_only_report import main

    root = tmp_path / "synthetic-custody"
    prices = {
        1255: ("100.2", "100.21", "100.1", "100.2"),
        1256: ("101", "101", "100.9", "101"),
        1260: ("100.2", "100.21", "100.1", "100.2"),
        1261: ("101", "101", "100.9", "101"),
    }
    _sf293_slice3_fixture(root, "full-oos", prices=prices,
                          signals=(251, 252), split_minute=1260)
    _sf293_slice3_fixture(root, "missing-oos", prices=prices,
                          signals=(251, 252), split_minute=1260,
                          include_oos_funding=False)
    outputs = []
    for name in ("full-oos", "missing-oos"):
        code = main(["--root", str(root), "--set", name,
                     "--recipient", "test-owner"])
        streams = capsys.readouterr()
        assert code == 0 and streams.err == ""
        outputs.append(streams.out)
    assert outputs[0] == outputs[1]
    assert json.loads(outputs[0])["closed_is_contained"] == 1


def test_sf293_slice3_full_verifier_is_scoped_while_default_unchanged(tmp_path):
    from signalforge.research.prospective_saved_verifier import (
        verify_v2_structure,
    )

    result, source, strict = _sf260_strict_roundtrip(
        tmp_path, signals=(251,),
        prices={1255: ("100", "105", "98", "100")},
    )
    raw = (result.read_bytes(), source.read_bytes(), strict.read_bytes())
    assert verify_v2_structure(*raw) == "WITHHELD"
    assert verify_v2_structure(*raw, science_scope="IS") == "WITHHELD"


def test_sf293_slice3_cli_valid_negative_after_synthetic_cost(tmp_path, capsys):
    """A genuine loss after invented costs must not be withheld."""
    from hashlib import sha256

    from scripts.sf293_is_only_report import main

    root = tmp_path / "synthetic-custody"
    folder, grant = _sf293_slice3_fixture(root, "negative-cost")
    costs_path = folder / "test-cost-assumptions.json"
    costs = json.loads(costs_path.read_text())
    for fee in costs["components"]:
        fee["rate"] = "0.1"  # artificial stress test: 10% modeled notional
    revised = json.dumps(costs, sort_keys=True, separators=(",", ":")).encode()
    costs_path.write_bytes(revised)
    grant["cost_sha256"] = sha256(revised).hexdigest()
    (folder / "test-only-grant.json").write_text(json.dumps(grant, sort_keys=True))
    code = main(["--root", str(root), "--set", "negative-cost",
                 "--recipient", "test-owner"])
    stream = capsys.readouterr()
    assert code == 0 and stream.err == ""
    payload = json.loads(stream.out)
    assert payload["status"] == "IS_ONLY_QUALIFIED"
    assert Decimal(payload["gross_r"]["sum_gross_r"]) > 0
    assert Decimal(payload["adjusted_r"]["sum_adjusted_r"]) < 0
    assert payload["adjusted_r"]["losses"] == 1


def test_sf293_slice3_cli_genuine_is_strict_early_stop_withheld(tmp_path, capsys):
    from scripts.sf293_is_only_report import main

    root = tmp_path / "synthetic-custody"
    _sf293_slice3_fixture(
        root, "strict-is-stop", signals=(251,),
        prices={1255: ("100", "105", "98", "100")},
    )
    code = main(["--root", str(root), "--set", "strict-is-stop",
                 "--recipient", "test-owner"])
    stream = capsys.readouterr()
    assert code == 2 and stream.err == ""
    assert json.loads(stream.out) == {
        "contract": "sf293-slice3-synthetic-is-only-v1",
        "status": "WITHHELD", "oos": "SEALED",
    }


def test_sf293_slice3_oos_only_independent_strict_stop_noninterference(
    tmp_path, capsys,
):
    """T09b: valid same-IS pairs with OOS early stop have identical public view."""
    from scripts.sf293_is_only_report import main
    from signalforge.research.prospective_saved_verifier import (
        verify_v2_structure,
    )

    root = tmp_path / "synthetic-custody"
    prefix = {
        1255: ("100.2", "100.21", "100.1", "100.2"),
        1256: ("101", "101", "100.9", "101"),
    }
    normal = dict(prefix)
    normal.update({
        1265: ("100.2", "100.21", "100.1", "100.2"),
        1266: ("101", "101", "100.9", "101"),
    })
    stopped = dict(prefix)
    stopped[1265] = ("100", "105", "98", "100")
    a, _ = _sf293_slice3_fixture(
        root, "oos-strict-full", signals=(251, 253), prices=normal,
    )
    b, _ = _sf293_slice3_fixture(
        root, "oos-strict-stop", signals=(251, 253), prices=stopped,
    )
    raw = tuple((b / x).read_bytes() for x in (
        "scenario-result.json", "source-quality.json", "strict-reference.json",
    ))
    assert verify_v2_structure(*raw) == "WITHHELD"
    assert verify_v2_structure(*raw, science_scope="IS") == "COMPLETE"
    results = []
    for name in ("oos-strict-full", "oos-strict-stop"):
        code = main(["--root", str(root), "--set", name,
                     "--recipient", "test-owner"])
        stream = capsys.readouterr()
        assert code == 0 and stream.err == ""
        results.append(stream.out)
    assert results[0] == results[1]
    assert a.exists()


def test_sf293_slice3_rehashed_corrupted_oos_denied_with_rebound_grant(
    tmp_path, capsys,
):
    """T09c: even a newly rebound grant cannot authorise contradictory OOS proof."""
    from hashlib import sha256

    from scripts.sf293_is_only_report import main
    from signalforge.research.scenario_reportability import _decode_canonical

    root = tmp_path / "synthetic-custody"
    folder, grant = _sf293_slice3_fixture(root, "oos-corrupt")
    names = ("scenario-result.json", "source-quality.json",
             "strict-reference.json")
    raw = [(folder / name).read_bytes() for name in names]
    documents = [_decode_canonical(blob) for blob in raw]
    proof = documents[2]["strict_coverage_proof"]["windows"]["OOS"]
    proof["known_eligible"] += 1  # inconsistent with original OOS E/I/? mask
    rewritten = _sf283_mutated_saved_bytes(*documents)
    for name, value in zip(names, rewritten, strict=True):
        (folder / name).write_bytes(value)
    grant["scenario_result_id"] = _decode_canonical(rewritten[0])[
        "scenario_result_id"
    ]
    for field, blob in zip((
        "result_sha256", "source_sha256", "strict_sha256",
    ), rewritten, strict=True):
        grant[field] = sha256(blob).hexdigest()
    (folder / "test-only-grant.json").write_text(json.dumps(grant, sort_keys=True))
    code = main(["--root", str(root), "--set", "oos-corrupt",
                 "--recipient", "test-owner"])
    stream = capsys.readouterr()
    assert code == 1 and stream.err == ""
    assert json.loads(stream.out) == {
        "contract": "sf293-slice3-synthetic-is-only-v1",
        "status": "RELEASE_BLOCKED", "oos": "SEALED",
    }


def test_sf293_slice3_local_privacy_rejects_symlink_and_bad_modes(
    tmp_path, capsys,
):
    from scripts.sf293_is_only_report import main

    root = tmp_path / "synthetic-custody"
    folder, _ = _sf293_slice3_fixture(root, "private-fixture")
    result = folder / "scenario-result.json"
    original = result.read_bytes()
    result.unlink()
    result.symlink_to(folder / "strict-reference.json")
    options = ["--root", str(root), "--set", "private-fixture",
               "--recipient", "test-owner"]
    assert main(options) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "RELEASE_BLOCKED"
    result.unlink()
    result.write_bytes(original)
    result.chmod(0o644)
    assert main(options) == 1
    stream = capsys.readouterr()
    assert stream.err == ""
    assert json.loads(stream.out)["status"] == "RELEASE_BLOCKED"


@pytest.mark.parametrize("case,expected,code", [
    ("missing-is-funding", "WITHHELD", 2),
    ("double-raw-slippage", "RELEASE_BLOCKED", 1),
    ("wrong-test-currency", "RELEASE_BLOCKED", 1),
])
def test_sf293_slice3_authentic_missing_vs_invalid_cost_evidence(
    tmp_path, capsys, case, expected, code,
):
    from hashlib import sha256

    from scripts.sf293_is_only_report import main

    root = tmp_path / "synthetic-custody"
    folder, grant = _sf293_slice3_fixture(root, "cost-validation")
    path = folder / "test-cost-assumptions.json"
    data = json.loads(path.read_text())
    if case == "missing-is-funding":
        data["funding_events"] = []
    elif case == "double-raw-slippage":
        data["components"][0]["overlap_policy"] = "CHARGE_RAW_AGAIN"
    else:
        data["currency"] = "USD"
    raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    path.write_bytes(raw)
    grant["cost_sha256"] = sha256(raw).hexdigest()
    (folder / "test-only-grant.json").write_text(json.dumps(grant, sort_keys=True))
    result = main(["--root", str(root), "--set", "cost-validation",
                   "--recipient", "test-owner"])
    streams = capsys.readouterr()
    assert result == code and streams.err == ""
    assert json.loads(streams.out) == {
        "contract": "sf293-slice3-synthetic-is-only-v1",
        "status": expected,
        "oos": "SEALED",
    }


def test_sf293_slice3_report_deterministic_no_mutating_any_fixture(tmp_path, capsys):
    from scripts.sf293_is_only_report import main

    root = tmp_path / "synthetic-custody"
    folder, _ = _sf293_slice3_fixture(root, "replay")
    before = {
        item.name: item.read_bytes() for item in folder.iterdir()
    }
    outputs = []
    for _ in range(2):
        code = main(["--root", str(root), "--set", "replay",
                     "--recipient", "test-owner"])
        stream = capsys.readouterr()
        assert code == 0 and stream.err == ""
        outputs.append(stream.out)
    assert outputs[0] == outputs[1]
    assert {item.name: item.read_bytes() for item in folder.iterdir()} == before


def test_sf293_slice3_actual_subprocess_cli_has_no_partial_error_surfaces(tmp_path):
    """T11: real process stdout/stderr/exit, no extra receipts or artifacts."""
    import subprocess
    import sys

    script = Path(__file__).resolve().parents[3] / (
        "scripts/sf293_is_only_report.py"
    )
    root = tmp_path / "synthetic-custody"
    folder, _ = _sf293_slice3_fixture(root, "subprocess")
    initial = {item.name: item.read_bytes() for item in folder.iterdir()}
    args = [
        sys.executable, str(script), "--root", str(root),
        "--set", "subprocess", "--recipient", "test-owner",
    ]
    accepted = subprocess.run(args, capture_output=True, text=True, timeout=30)
    assert accepted.returncode == 0 and accepted.stderr == ""
    success = json.loads(accepted.stdout)
    assert success["status"] == "IS_ONLY_QUALIFIED"
    assert success["oos"] == "SEALED"
    assert "windows" not in accepted.stdout
    denied = subprocess.run(
        args + ["--show-oos"], capture_output=True, text=True, timeout=30,
    )
    assert denied.returncode == 1 and denied.stderr == ""
    assert json.loads(denied.stdout) == {
        "contract": "sf293-slice3-synthetic-is-only-v1",
        "status": "RELEASE_BLOCKED", "oos": "SEALED",
    }
    assert {item.name: item.read_bytes() for item in folder.iterdir()} == initial


# SF-298 T1 v0.2.2: independently fixed before implementation outcomes.
def _t1_fixture(case: str) -> RawDiagnosticSource:
    """Typed 5m strategy signal close=90400, low=89500, trigger=90490.4."""
    prices = {
        1250: ("90400", "90410", "89500", "90400"),
        **{
            i: ("90400", "90410", "90400", "90400")
            for i in range(1251, 1255)
        },
    }
    if case == "S01":
        prices[1255] = ("90000", "91000", "89000", "90200")
    elif case == "S02":
        # Establish OPEN with observed gap entry at 90500 and no exit.
        prices[1255] = ("90500", "90510", "90495", "90500")
        prices[1256] = ("90000", "92500", "89000", "90500")
    else:
        raise ValueError("unknown T1 fixture")
    return _source(overrides=prices)


def _t1_pair(case: str, *, profile=None):
    from signalforge.research.t1_synthetic_comparison import compare_synthetic_paths

    source = _t1_fixture(case)
    req = _request(
        source, profile=profile,
        fixture_identity="synthetic-t1-v0.2.2-" + case.lower(),
    )
    runner = _runner(251)
    ohlc = runner.run_verified(req)
    olhc = runner.run_verified(replace(
        req, assumptions=ScenarioAssumptionSet.btc_olhc_path_v1(),
    ))
    return ohlc, olhc, compare_synthetic_paths(ohlc, olhc)


def test_t1_s01_approved_exact_trigger_entry_then_stop_vs_preentry_invalidation():
    # S01 — original owner v0.2.2 arithmetic, not a fabricated _Active.
    source = _t1_fixture("S01")
    req = _request(source)
    ohlc, olhc, comparison = _t1_pair("S01")
    assert req.profile.profile_id == "REFERENCE_RAW"
    assert [outcome.state for outcome in ohlc.outcomes] == ["CLOSED"]
    assert ohlc.outcomes[0].reason == "STOP"
    assert ohlc.outcomes[0].entry_price == Decimal("90490.4")
    assert ohlc.outcomes[0].exit_price == Decimal("89500")
    assert ohlc.outcomes[0].r == Decimal("-1")
    assert olhc.outcomes[0].state == "EXPIRED"
    assert olhc.outcomes[0].reason == "PRE_ENTRY_INVALIDATION"
    assert olhc.outcomes[0].entry_price is None
    assert olhc.outcomes[0].r is None
    assert comparison["status"] == "SYNTHETIC_DIAGNOSTIC_COMPLETE"
    assert comparison["execution_valid"] is False
    assert "gross_r" not in str(comparison).lower()
    assert ohlc.manifest.mapping()["mode_and_schema"]["simulator"] == (
        "btc-ohlc-path-scenario-v1"
    )
    assert olhc.manifest.mapping()["mode_and_schema"]["simulator"] == (
        "btc-olhc-path-scenario-v1"
    )


def test_t1_s02_prior_open_target_first_vs_stop_first():
    # S02 — real preceding strategy-typed arming and 90500 gap-entry.
    ohlc, olhc, comparison = _t1_pair("S02")
    assert ohlc.outcomes[0].entry_bucket == START + timedelta(minutes=1255)
    assert olhc.outcomes[0].entry_bucket == START + timedelta(minutes=1255)
    for outcome in (ohlc.outcomes[0], olhc.outcomes[0]):
        assert outcome.entry_price == Decimal("90500")
    assert ohlc.outcomes[0].reason == "TARGET"
    assert ohlc.outcomes[0].exit_price == Decimal("92000")
    assert ohlc.outcomes[0].r == Decimal("1.5")
    assert olhc.outcomes[0].reason == "STOP"
    assert olhc.outcomes[0].exit_price == Decimal("89500")
    assert olhc.outcomes[0].r == Decimal("-1")
    assert comparison["ohlc"]["counts"]["CLOSED_TARGET"] == 1
    assert comparison["olhc"]["counts"]["CLOSED_STOP"] == 1
    assert comparison["ohlc"]["counts"]["signal_denominator"] == 1
    assert comparison["olhc"]["counts"]["signal_denominator"] == 1


def test_t1_explicit_allowlist_rejects_mixed_and_unknown_olhc_rules():
    olhc = ScenarioAssumptionSet.btc_olhc_path_v1()
    assert olhc.calculation_version == "btc-olhc-path-scenario-v1"
    assert olhc.semantic_hash != ScenarioAssumptionSet.btc_ohlc_path_v1().semantic_hash
    with pytest.raises(ValueError, match="Unknown or contradictory"):
        replace(olhc, price_path_rule=VersionedRule(
            "OPEN_HIGH_LOW_CLOSE", "1.0.0-proposal",
        ))
    with pytest.raises(ValueError, match="Unknown or contradictory"):
        replace(olhc, scenario_version="0.2.0-proposal")
    with pytest.raises(ValueError, match="Unknown or contradictory"):
        replace(olhc, event_tie_policy=VersionedRule(
            "REJECT_SAME_LEVEL_TIE_V1", "0.0.0",
        ))


def test_t1_comparison_fail_closed_and_no_cross_path_ordinal_pairing():
    from signalforge.research.t1_synthetic_comparison import compare_synthetic_paths

    a, b, good = _t1_pair("S02")
    assert a.manifest.run_id != b.manifest.run_id
    assert a.result_id != b.result_id
    assert good["historical_method_status"] == "SCENARIO_METHOD_INCONCLUSIVE"
    assert len(good["correspondence"]) == 1
    assert good["correspondence"][0]["ohlc"] == "CREATED_CLOSED_TARGET"
    assert good["correspondence"][0]["olhc"] == "CREATED_CLOSED_STOP"
    with pytest.raises(ValueError, match="WITHHELD"):
        compare_synthetic_paths(a, a)
    with pytest.raises(ValueError, match="WITHHELD"):
        compare_synthetic_paths(replace(a, replay_verified=False), b)
    with pytest.raises(ValueError, match="WITHHELD"):
        compare_synthetic_paths(replace(a, unsupported=1), b)
    with pytest.raises(ValueError, match="WITHHELD"):
        compare_synthetic_paths(replace(a, is_observed=0), b)
    with pytest.raises(ValueError, match="WITHHELD"):
        compare_synthetic_paths(replace(a, outcomes=()), b)
    with pytest.raises(ValueError, match="WITHHELD"):
        compare_synthetic_paths(a, _t1_pair("S01")[1])
    adverse_a, adverse_b, adverse = _t1_pair(
        "S02", profile=HistoricalExecutionAssumptionProfile.adverse_raw(),
    )
    assert adverse_a.manifest.mapping()["fills"] == adverse_b.manifest.mapping()["fills"]
    assert adverse["execution_valid"] is False
    with pytest.raises(ValueError, match="WITHHELD"):
        compare_synthetic_paths(a, adverse_b)

    # S12: a contradictory OLHC manifest must not be accepted merely because
    # its simulator calculation string appears valid.
    from signalforge.research.scenario_execution import ScenarioExecutionManifest

    forged = b.manifest.mapping()
    forged["assumptions"]["price_path_rule"]["id"] = "OPEN_HIGH_LOW_CLOSE"
    with pytest.raises(ValueError, match="WITHHELD"):
        compare_synthetic_paths(
            a, replace(b, manifest=ScenarioExecutionManifest(forged)),
        )


def test_t1_existing_ohlc_mapping_and_projection_unchanged():
    # Explicit legacy semantic mapping stays intact with new OLHC registration.
    req = _request(_t1_fixture("S01"))
    result = _runner(251).run_verified(req)
    manifest = result.manifest.mapping()
    assert manifest["mode_and_schema"]["simulator"] == "btc-ohlc-path-scenario-v1"
    assert manifest["implementation"]["scenario_calculation_version"] == (
        "btc-ohlc-path-scenario-v1"
    )
    assert manifest["assumptions"]["scenario_id"] == "BTC_OHLC_PATH_V1"
    assert result.method_status is ScenarioMethodStatus.INCONCLUSIVE
    assert result.execution_valid is False


def test_t1_s03_s04_open_first_gap_entry_and_gap_exit_on_both_paths():
    req = _request(_t1_fixture("S02"))
    for assumptions in (
        ScenarioAssumptionSet.btc_ohlc_path_v1(),
        ScenarioAssumptionSet.btc_olhc_path_v1(),
    ):
        result = _runner(251).run(replace(req, assumptions=assumptions))
        entries = [x for x in result.trace if x.action == "ENTRY"]
        assert len(entries) == 1
        assert entries[0].assumed is False
        assert entries[0].modeled_base == Decimal("90500")
        # Opening is observed, not a synthetic second crossing.

    # S04: a position already OPEN at the previous bar enters the next bar
    # through an observed Open below its stop, before either hypothetical leg.
    original = _t1_fixture("S02")
    bars = list(original.dataset.bars)
    old = bars[1256]
    bars[1256] = replace(
        old, open=Price(Decimal("89000")), high=Price(Decimal("92500")),
        low=Price(Decimal("88500")), close=Price(Decimal("90000")),
    )
    source = RawDiagnosticSource(
        HistoricalBarDataset(original.dataset.manifest, tuple(bars)),
        "synthetic-t1-open-gap-stop",
    )
    for assumptions in (
        ScenarioAssumptionSet.btc_ohlc_path_v1(),
        ScenarioAssumptionSet.btc_olhc_path_v1(),
    ):
        result = _runner(251).run(replace(
            _request(source), assumptions=assumptions,
        ))
        assert result.outcomes[0].reason == "STOP"
        assert result.outcomes[0].exit_price == Decimal("89000")
        exits = [x for x in result.trace if x.action == "STOP"]
        assert len(exits) == 1 and exits[0].assumed is False


def test_t1_s07_s08_s09_s10_lifecycle_carry_eligibility_and_denominators():
    from signalforge.research.t1_synthetic_comparison import compare_synthetic_paths

    source = _source(overrides={
        i: ("100.2", "100.21", "100.1", "100.2")
        for i in range(1255, MINUTES)
    })
    req = _request(source)
    runner = _runner(251, 252)
    a = runner.run_verified(req)
    b = runner.run_verified(replace(
        req, assumptions=ScenarioAssumptionSet.btc_olhc_path_v1(),
    ))
    pair = compare_synthetic_paths(a, b)
    for result in (a, b):
        assert result.outcomes[-1].state == "OPEN"
        assert result.outcomes[-1].exit_bucket is None
        assert result.outcomes[-1].entry_bucket.date() != (
            source.dataset.bars[-1].interval.start.date()
        )
        assert result.blocked_actionable_count == 1
    for policy in ("ohlc", "olhc"):
        counts = pair[policy]["counts"]
        assert counts["source_actionable_signals"] == 2
        assert counts["created_opportunities"] == 1
        assert counts["blocked_actionable_signals"] == 1
        assert counts["right_censored"] == 1
        assert counts["signal_denominator"] == 2
        assert counts["opportunity_denominator"] == 1

    # S07: old ARMED expires at final constituent 1m Close before
    # subsequent completed-candle strategy evaluation can arm anew.
    source = _source(overrides={
        **{i: ("100", "100.05", "100", "100") for i in range(1255, 1260)},
        1260: ("100.2", "100.4", "100.1", "100.2"),
    })
    req = _request(source)
    for assumptions in (
        ScenarioAssumptionSet.btc_ohlc_path_v1(),
        ScenarioAssumptionSet.btc_olhc_path_v1(),
    ):
        result = _runner(251, 252).run(replace(req, assumptions=assumptions))
        assert any(
            x.state == "EXPIRED" and x.reason == "VALIDITY_WINDOW_END"
            for x in result.outcomes
        )
        assert all(
            x.entry_bucket != START + timedelta(minutes=1259)
            for x in result.outcomes
        )


def test_t1_s06_s13_s16_unsupported_and_budget_withhold_both_paths():
    from signalforge.research.t1_synthetic_comparison import compare_synthetic_paths

    source = _source()
    req = _request(source)
    failing_runner = ScenarioResearchRunner(registry=StrategyRegistry((
        StrategyRegistration(
            SEL.strategy_id, SEL.strategy_version,
            lambda params: _MidMinuteCutoff((251,)),
        ),
    )))
    complete = _runner(251).run_verified(req)
    for assumptions in (
        ScenarioAssumptionSet.btc_ohlc_path_v1(),
        ScenarioAssumptionSet.btc_olhc_path_v1(),
    ):
        test_req = replace(req, assumptions=assumptions)
        failed = failing_runner.run_verified(test_req)
        assert failed.failure is not None
        assert failed.unsupported == 1
        assert not failed.outcomes and not failed.trace
        with pytest.raises(ValueError, match="WITHHELD"):
            compare_synthetic_paths(
                failed if assumptions == ScenarioAssumptionSet.btc_ohlc_path_v1()
                else complete,
                failed if assumptions == ScenarioAssumptionSet.btc_olhc_path_v1()
                else _runner(251).run_verified(replace(
                    req, assumptions=ScenarioAssumptionSet.btc_olhc_path_v1(),
                )),
            )
        capped = replace(test_req, resources=replace(
            test_req.resources, max_bars=8,
        ))
        exhausted = _runner(251).run_verified(capped)
        assert exhausted.failure is not None
        assert exhausted.outcomes == ()
        assert exhausted.trace == ()


@pytest.mark.parametrize("assumptions", [
    ScenarioAssumptionSet.btc_ohlc_path_v1(),
    ScenarioAssumptionSet.btc_olhc_path_v1(),
])
def test_t1_s11_s13_s15_repeatability_exact_cap_and_no_overwrite(
    tmp_path: Path, assumptions: ScenarioAssumptionSet,
):
    req = replace(
        _request(_t1_fixture("S01")), assumptions=assumptions,
    )
    runner = _runner(251)
    first = runner.run_verified(req)
    second = runner.run_verified(req)
    assert first.manifest.run_id == second.manifest.run_id
    assert first.result_id == second.result_id
    assert first.mapping() == second.mapping()
    assert first.replay_verified
    assert first.method_status is ScenarioMethodStatus.INCONCLUSIVE

    # Exactly 50 measured one-minute buckets are permitted; 49 withholds.
    at_capacity = runner.run_verified(replace(
        req, resources=replace(req.resources, max_bars=50),
    ))
    assert at_capacity.failure is None
    past_capacity = runner.run_verified(replace(
        req, resources=replace(req.resources, max_bars=49),
    ))
    assert past_capacity.failure is not None
    assert past_capacity.failure.startswith("BUDGET_EXHAUSTED")
    assert past_capacity.outcomes == ()
    assert past_capacity.trace == ()

    path = tmp_path / "t1-synthetic.json"
    first.write_new(path)
    saved = path.read_bytes()
    with pytest.raises(FileExistsError):
        first.write_new(path)
    assert path.read_bytes() == saved
