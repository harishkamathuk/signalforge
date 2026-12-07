"""SF-308 Stage 4 fictional source-bound scientific evidence primitives.

This module is an isolated v2 route. It does not change v1 saved verification,
release grants, execution semantics, or historical access authority.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from hashlib import sha256

from signalforge.config.identity import canonical_config_json, config_hash
from signalforge.config.strategy_registry import (
    DEFAULT_STRATEGY_REGISTRY,
    StrategyRegistry,
)
from signalforge.domain.market import CandleQuality
from signalforge.research.historical_bars import aggregate_one_minute_to_five_minute
from signalforge.research.scenario_execution import (
    ScenarioResearchRequest,
    ScenarioResearchRunner,
)
from signalforge.research.scenario_reportability import (
    _companion,
    _decode_canonical,
    _items,
    _map,
    _source_quality,
    _strict_reference,
    _utc,
)
from signalforge.runtime.indicators import IndicatorContinuity, IndicatorEngine
from signalforge.runtime.strategy import CompletedCandleStrategyContext

SCIENCE_CONTRACT = "sf308-scenario-conditioned-science-v2"
ORACLE_SCHEMA = "sf308-actionable-decisions-v1"


class ScienceEvidenceBlocked(ValueError):
    """No economic content may be returned when admission cannot be proved."""


def _require(condition: bool) -> None:
    if not condition:
        raise ScienceEvidenceBlocked("SF308_SCIENCE_WITHHELD")


def _fictional(request: ScenarioResearchRequest) -> None:
    # Fixture source provenance checks are already in the typed request;
    # nevertheless reject all protected input, even with a caller-supplied ID.
    source = request.source
    _require(
        request.historical_admission is None
        and request.synthetic_fixture_identity is not None
        and source.source_diagnostic_id.startswith("synthetic-")
        and source.dataset.manifest.provider == "fixture"
        and source.dataset.manifest.acquisition_adapter == "repository-fixture"
        and "SYNTHETIC_TEST_ONLY" in source.dataset.manifest.limitations
        and not source.dataset.manifest.acquisition_evidence
        and all(bar.source_provider == "fixture" for bar in source.dataset.bars)
    )


def actionable_decision_oracle(
    request: ScenarioResearchRequest,
    *,
    registry: StrategyRegistry = DEFAULT_STRATEGY_REGISTRY,
) -> bytes:
    """Independently evaluate the *decision* stream, never scenario outcomes.

    Only uses the approved completed-five-minute evaluator and indicators.
    The complete interval grid is checked; it does not trust saved A/B totals.
    """
    _fictional(request)
    return _actionable_decision_oracle_core(request, registry=registry)


def protected_actionable_decision_oracle(
    request: ScenarioResearchRequest,
    *,
    registry: StrategyRegistry = DEFAULT_STRATEGY_REGISTRY,
) -> bytes:
    """Original-audited historical decision oracle; never a source loader/grant."""
    _protected_source(request)
    return _actionable_decision_oracle_core(request, registry=registry)


def _protected_source(request: ScenarioResearchRequest) -> None:
    from signalforge.research.btc_raw_diagnostic_input import RawDiagnosticSource
    from signalforge.research.sf308_historical_identity import (
        HISTORICAL_ADMISSION_CONTRACT,
        require_original_lineage,
    )

    _require(request.historical_admission == HISTORICAL_ADMISSION_CONTRACT)
    _require(request.synthetic_fixture_identity is None)
    _require(isinstance(request.source, RawDiagnosticSource))
    assert isinstance(request.source, RawDiagnosticSource)
    try:
        require_original_lineage(request.source)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ScienceEvidenceBlocked("SF308_SCIENCE_WITHHELD") from None


def _actionable_decision_oracle_core(
    request: ScenarioResearchRequest,
    *,
    registry: StrategyRegistry,
) -> bytes:
    dataset = request.source.dataset
    bars = dataset.bars
    _require(
        dataset.manifest.missing_interval_count == 0
        and len(bars) == dataset.manifest.effective_grid.expected_minute_count
    )
    candles = aggregate_one_minute_to_five_minute(dataset)
    _require(all(c.quality is CandleQuality.VALID for c in candles))
    strategy = registry.resolve(request.strategy_selection)
    engine = IndicatorEngine(
        dataset.manifest.instrument_id,
        request.engine_calculation_version,
        requirements=strategy.indicator_requirements,
    )
    visited: list[str] = []
    actionable: list[str] = []
    completed = 0
    for candle in candles:
        if candle.interval.end > request.measured_end:
            break
        snapshot = engine.update(candle)
        completed += 1
        decision = strategy.evaluate_completed_candle(CompletedCandleStrategyContext(
            candle=candle,
            indicators=snapshot,
            completed_regular_session_candles=completed,
            continuity=IndicatorContinuity.HEALTHY,
            feed_state=None,
        ))
        if request.is_start < candle.interval.end <= request.oos_start:
            interval = candle.interval.end.isoformat()
            visited.append(interval)
            if decision.actionable:
                actionable.append(interval)
    expected = int((request.oos_start - request.is_start) / timedelta(minutes=5))
    _require(
        len(visited) == expected
        and len(set(visited)) == expected
        and len(set(actionable)) == len(actionable)
        and all(key in visited for key in actionable)
    )
    result: dict[str, object] = {
        "schema_version": ORACLE_SCHEMA,
        "science_contract": SCIENCE_CONTRACT,
        "source_dataset_id": str(dataset.dataset_id),
        "source_content_hash": dataset.content_hash,
        "source_diagnostic_id": request.source.source_diagnostic_id,
        "strategy_id": strategy.identity.strategy_id,
        "strategy_version": strategy.identity.strategy_version,
        "strategy_config_hash": strategy.config_identity.config_hash,
        "engine_calculation_version": request.engine_calculation_version,
        "repository_revision": request.repository_revision,
        "synthetic_fixture_identity": request.synthetic_fixture_identity,
        "is_start": request.is_start.isoformat(),
        "oos_start": request.oos_start.isoformat(),
        "expected_5m_decisions": expected,
        "visited_5m_decision_ends": visited,
        "actionable_5m_decision_ends": actionable,
    }
    result["oracle_id"] = config_hash({
        "domain": ORACLE_SCHEMA, "evidence": result,
    })
    return (canonical_config_json(result) + "\n").encode("utf-8")



def verify_actionable_partition(
    result: dict[str, object],
    oracle: dict[str, object],
    request: ScenarioResearchRequest,
) -> None:
    """Reject missing/duplicate actionable identities from *saved* evidence.

    This independent decision-oracle check must not use a regenerated runner
    outcome to build the partition: an omitted saved decision could otherwise
    pass an inadvertently self-consistent evidence ledger.
    """
    required = oracle.get("actionable_5m_decision_ends")
    _require(type(required) is list and all(type(k) is str for k in required))
    assert isinstance(required, list)
    expected = set(required)
    _require(len(expected) == len(required))
    created: set[str] = set()
    blocked: set[str] = set()
    for item in _items(result.get("outcomes"), "outcomes"):
        when = item.get("signal_interval_end")
        if when is None:
            continue
        end = _utc(when)
        if request.is_start < end <= request.oos_start:
            key = end.isoformat()
            _require(key not in created)
            created.add(key)
    for item in _items(result.get("blocked_decisions"), "blocked_decisions"):
        when = item.get("interval_end")
        end = _utc(when)
        if request.is_start < end <= request.oos_start:
            key = end.isoformat()
            _require(key not in blocked)
            blocked.add(key)
    _require(not (created & blocked) and (created | blocked) == expected)



def cross_lane_decision_causes(
    lanes: dict[tuple[str, str], dict[str, object]],
    oracle: set[str],
    *,
    is_start: datetime,
    oos_start: datetime,
) -> dict[str, dict[tuple[str, str], tuple[str, str | None]]]:
    """Independently audit saved created/blocked memberships and active blockers.

    This private decision-level ledger is not released by the operator. Every
    blocked decision must refer to an earlier saved, still-active opportunity
    with the actual ARMED/OPEN state at that completed-candle boundary.
    Different path/profile lanes may legitimately have different memberships.
    """
    _require(isinstance(is_start, datetime) and isinstance(oos_start, datetime))
    begin, split = is_start, oos_start
    _require(begin < split)
    _require(set(lanes) == {
        (path, profile)
        for path in ("BTC_OHLC_PATH_V1", "BTC_OLHC_PATH_V1")
        for profile in ("REFERENCE_RAW", "ADVERSE_RAW")
    })
    ledger: dict[str, dict[tuple[str, str], tuple[str, str | None]]] = {
        key: {} for key in oracle
    }
    for lane, saved in lanes.items():
        outcome_rows = _items(saved.get("outcomes"), "outcomes")
        blocked_rows = _items(saved.get("blocked_decisions"), "blocked_decisions")
        opportunities: dict[str, dict[str, object]] = {}
        member: dict[str, tuple[str, str | None]] = {}
        for outcome in outcome_rows:
            oid = outcome.get("opportunity_id")
            _require(type(oid) is str and bool(oid) and oid not in opportunities)
            assert isinstance(oid, str)
            opportunities[oid] = outcome
            signal = _utc(outcome.get("signal_interval_end"))
            if begin < signal <= split:
                key = signal.isoformat()
                _require(key in oracle and key not in member)
                member[key] = ("CREATED", oid)
        for blocked in blocked_rows:
            instant = _utc(blocked.get("interval_end"))
            if not begin < instant <= split:
                continue
            key = instant.isoformat()
            oid = blocked.get("blocking_opportunity_id")
            state = blocked.get("blocking_state")
            _require(
                key in oracle and key not in member
                and type(oid) is str and oid in opportunities
                and state in ("OPEN", "ARMED")
            )
            assert isinstance(oid, str)
            active = opportunities[oid]
            earlier = _utc(active.get("signal_interval_end"))
            blocked_start = _utc(blocked.get("interval_start"))
            terminal = _utc(active.get("terminal_event_bucket"))
            entry = active.get("entry_bucket")
            entered = entry is not None and _utc(entry) < instant
            _require(
                instant - blocked_start == timedelta(minutes=5)
                and earlier <= blocked_start
                and (
                    instant < terminal
                    or (instant == terminal
                        and active.get("reason") != "VALIDITY_WINDOW_END")
                )
                and state == ("OPEN" if entered else "ARMED")
                and active.get("state") in (
                    "CLOSED", "OPEN", "ARMED", "REJECTED", "EXPIRED"
                )
            )
            member[key] = ("BLOCKED", oid)
        _require(set(member) == oracle)
        for key in oracle:
            ledger[key][lane] = member[key]
    # At every changed membership, the causal BLOCKED side was individually
    # audited above against saved source-bound opportunity lifecycle.
    _require(all(len(lanes_at_signal) == 4 for lanes_at_signal in ledger.values()))
    return ledger


def verify_fictional_science_sources(
    request: ScenarioResearchRequest,
    *,
    saved_result: bytes,
    source_quality: bytes,
    strict_reference: bytes,
    oracle: bytes,
    registry: StrategyRegistry = DEFAULT_STRATEGY_REGISTRY,
) -> None:
    """Verify fictional detached bytes against independently re-run source.

    The separate T2 parent/worker custody gate must ALSO pass before full v2
    science admission. This function deliberately does not issue release.
    """
    _fictional(request)
    _verify_source_replay_core(
        request, saved_result=saved_result, source_quality=source_quality,
        strict_reference=strict_reference, oracle=oracle, registry=registry,
        protected=False,
    )


def verify_protected_science_sources(
    request: ScenarioResearchRequest,
    *,
    saved_result: bytes,
    source_quality: bytes,
    strict_reference: bytes,
    oracle: bytes,
    registry: StrategyRegistry = DEFAULT_STRATEGY_REGISTRY,
) -> None:
    """Authenticated original-source independent replay; no grant or release."""
    _protected_source(request)
    _verify_source_replay_core(
        request, saved_result=saved_result, source_quality=source_quality,
        strict_reference=strict_reference, oracle=oracle, registry=registry,
        protected=True,
    )


def _verify_source_replay_core(
    request: ScenarioResearchRequest,
    *,
    saved_result: bytes,
    source_quality: bytes,
    strict_reference: bytes,
    oracle: bytes,
    registry: StrategyRegistry,
    protected: bool,
) -> None:
    try:
        actual_oracle = _decode_canonical(oracle)
        independent_oracle = (
            protected_actionable_decision_oracle(request, registry=registry)
            if protected else actionable_decision_oracle(request, registry=registry)
        )
        _require(oracle == independent_oracle)
        _require(actual_oracle.get("schema_version") == ORACLE_SCHEMA)
        _require(type(actual_oracle.get("actionable_5m_decision_ends")) is list)
        independent = ScenarioResearchRunner(registry=registry).run_verified(request)
        _require(
            independent.failure is None
            and independent.unsupported == 0
            and independent.replay_verified
        )
        saved = _decode_canonical(saved_result)
        _require(set(saved) == {"manifest", "result", "scenario_result_id"})
        _require(saved.get("manifest") == independent.manifest.mapping())
        row = _map(saved.get("result"), "result")
        binding = _map(row.get("companion_sha256"), "companion")
        _require(
            set(binding) == {"source_quality", "strict_reference"}
            and binding["source_quality"] == sha256(source_quality).hexdigest()
            and binding["strict_reference"] == sha256(strict_reference).hexdigest()
            and saved.get("scenario_result_id") == config_hash({
                "domain": "scenario-result-v2", "result": row,
            })
        )
        verify_actionable_partition(row, actual_oracle, request)
        expected = independent.reportable_mapping()
        without_companions = dict(row)
        without_companions.pop("companion_sha256")
        # Full saved trace/outcome/event/price comparison, not self-attestation.
        _require(without_companions == expected)
        run_id = independent.manifest.run_id
        legacy_id = independent.result_id
        source = _companion(
            source_quality, binding["source_quality"], "source-quality",
            run_id, legacy_id,
        )
        strict = _companion(
            strict_reference, binding["strict_reference"], "strict-reference",
            run_id, legacy_id,
        )
        _require(source.get("producer_id") == "canonical-source-grid-classifier-v1")
        _require(strict.get("producer_id") in (
            {"adr011-fail-closed-independent-strict-v1"} if protected else {
                "adr011-fail-closed-independent-strict-v1",
                "synthetic-independent-strict-diagnostic-v1",
            }
        ))
        bounds = {
            "IS": (request.is_start, request.oos_start),
            "OOS": (request.oos_start, request.measured_end),
        }
        _source_quality(source, bounds, qualified_windows=frozenset({"IS"}))
        # Structurally authenticate independent strict evidence. Do not demand
        # strict eligible-minute completeness for the hypothetical estimand.
        _strict_reference(strict, bounds, independent.manifest.mapping(),
                          qualified_windows=frozenset())
    except ScienceEvidenceBlocked:
        raise
    except (ValueError, KeyError, TypeError, AttributeError, ArithmeticError):
        raise ScienceEvidenceBlocked("SF308_SCIENCE_WITHHELD") from None
