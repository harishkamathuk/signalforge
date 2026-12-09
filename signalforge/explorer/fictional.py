"""SF-335 fictional-only explorer backed by existing synthetic scenario contracts.

S01/S02/F1 are synthetic fixtures. No protected source or historical replay
is read. The existing scenario engine and completed-candle oracle own outcomes.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Any

from signalforge.config.btc_momentum_baseline_v0 import BtcMomentumBaselineV0Config
from signalforge.config.identity import canonical_config_json
from signalforge.config.strategy_registry import (
    StrategyRegistration,
    StrategyRegistry,
    StrategySelection,
)
from signalforge.domain.ids import InstrumentId
from signalforge.domain.money import Price
from signalforge.domain.time import CandleInterval
from signalforge.research.btc_raw_diagnostic_input import RawDiagnosticSource
from signalforge.research.historical_bars import (
    HistoricalBarDataset,
    HistoricalPriceBasis,
    load_historical_bar_fixture,
)
from signalforge.research.historical_execution import HistoricalExecutionAssumptionProfile
from signalforge.research.historical_grid import HistoricalBarGrid
from signalforge.research.scenario_execution import (
    ScenarioAssumptionSet,
    ScenarioMode,
    ScenarioResearchRequest,
    ScenarioResearchRunner,
    ScenarioResourcePolicy,
)
from signalforge.research.scenario_reportability import _decode_canonical
from signalforge.research.sf308_science_v2 import (
    actionable_decision_oracle,
    cross_lane_decision_causes,
)
from signalforge.runtime.btc_momentum_baseline_v0 import (
    BtcMomentumBaselineDecision,
    BtcMomentumBaselineV0Strategy,
)
from signalforge.runtime.strategy import CompletedCandleStrategyContext

IS_START = datetime(2025, 10, 31, tzinfo=UTC)
IS_END = datetime(2026, 7, 1, tzinfo=UTC)
START = datetime(2025, 11, 3, 2, 55, tzinfo=UTC)
MINUTES = 1300
SPLIT_OFFSET = 1270
SOURCE_FILE = (
    Path(__file__).resolve().parents[2]
    / "examples/research/historical-bars-one-session.json"
)
DECISION_CASES = ("S02", "S01", "F1")
SCENARIOS = (
    ("BTC_OHLC_PATH_V1", "REFERENCE_RAW"),
    ("BTC_OLHC_PATH_V1", "REFERENCE_RAW"),
    ("BTC_OHLC_PATH_V1", "ADVERSE_RAW"),
    ("BTC_OLHC_PATH_V1", "ADVERSE_RAW"),
)
SELECTION = StrategySelection("btc_momentum_baseline_v0", "0.1.0-experimental", {})


class EvidenceError(ValueError):
    """Reject contradictory or unauthorised fictional visualization evidence."""


class _SyntheticSignal(BtcMomentumBaselineV0Strategy):
    """The same explicit synthetic signal override used by repository tests."""

    def __init__(self, counts: tuple[int, ...]) -> None:
        super().__init__(BtcMomentumBaselineV0Config())
        self.counts = counts

    def evaluate_completed_candle(
        self, context: CompletedCandleStrategyContext,
    ) -> BtcMomentumBaselineDecision:
        actionable = context.completed_regular_session_candles in self.counts
        return BtcMomentumBaselineDecision(
            context.candle.instrument_id,
            context.candle.interval,
            actionable,
            actionable,
            ("synthetic_signal",) if actionable else ("synthetic_no_signal",),
            None,
        )


@dataclass(frozen=True)
class Candle:
    at: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


@dataclass(frozen=True)
class Lane:
    scenario: tuple[str, str]
    membership: str
    opportunity_id: str | None
    blocking_opportunity_id: str | None
    blocking_state: str | None
    state: str
    reason: str
    raw_trigger: Decimal | None
    entry: Decimal | None
    entry_bucket: datetime | None
    stop: Decimal | None
    target: Decimal | None
    exit: Decimal | None
    gross_r: Decimal | None
    signal_start: datetime | None
    signal_end: datetime
    valid_until: datetime | None
    terminal_bucket: datetime | None
    events: tuple[dict[str, Any], ...]
    trace_available: bool


@dataclass(frozen=True)
class Example:
    case: str
    decision_id: str
    source_identity: str
    configuration_identity: str
    candles: tuple[Candle, ...]
    lanes: tuple[Lane, ...]
    oracle_identity: str
    causal_memberships: tuple[
        tuple[str, str | None, str | None, str | None], ...
    ]


def _source(
    case: str, *,
    perturb_fictional_oos: bool = False,
    perturb_at_offset: int = SPLIT_OFFSET + 1,
) -> RawDiagnosticSource:
    """Build only in-memory synthetic candles from a public repository fixture."""
    if case not in DECISION_CASES:
        raise EvidenceError("UNKNOWN_FICTIONAL_CASE")
    if case in ("S01", "S02"):
        prices = {1250: ("90400", "90410", "89500", "90400")}
        prices.update({
            offset: ("90400", "90410", "90400", "90400")
            for offset in range(1251, 1255)
        })
        if case == "S01":
            prices[1255] = ("90000", "91000", "89000", "90200")
        else:
            prices[1255] = ("90500", "90510", "90495", "90500")
            prices[1256] = ("90000", "92500", "89000", "90500")
    else:
        # The approved F1 four-lane causal blocking example.
        prices = {1255: ("100.1", "100.4", "100.05", "100.2")}
        prices.update({
            offset: ("100.2", "100.3", "100.15", "100.2")
            for offset in range(1256, 1266)
        })
    if perturb_fictional_oos:
        # Changes only public synthetic bars AFTER the fictional IS split.
        # The decision oracle and selected IS projection must not change.
        prices[perturb_at_offset] = (
            ("100.2", "150", "50", "100.2")
            if case == "F1" else ("102", "103", "101", "102.5")
        )
    public = load_historical_bar_fixture(SOURCE_FILE)
    template = public.bars[0]
    instrument = InstrumentId("DELTA:BTCUSD")
    bars = []
    for offset in range(MINUTES):
        at = START + timedelta(minutes=offset)
        o, high, low, close = prices.get(offset, ("100", "100.05", "99.95", "100"))
        bars.append(replace(
            template,
            instrument_id=instrument,
            interval=CandleInterval(at, at + timedelta(minutes=1)),
            open=Price(Decimal(o)),
            high=Price(Decimal(high)),
            low=Price(Decimal(low)),
            close=Price(Decimal(close)),
            volume=(offset % 23) + 1,
            provider_timestamp_raw=at.isoformat(),
            provider_timestamp_interpreted=at,
        ))
    manifest = replace(
        public.manifest,
        instrument_id=instrument,
        requested_instrument="BTCUSD",
        resolved_provider_instrument="BTCUSD",
        expected_session_dates=(),
        price_basis=HistoricalPriceBasis.TRADED,
        limitations=("UNQUALIFIED_HISTORICAL_METADATA", "SYNTHETIC_TEST_ONLY"),
        grid=HistoricalBarGrid(
            "scenario-synthetic",
            "1",
            (CandleInterval(START, START + timedelta(minutes=MINUTES)),),
        ),
        requested_start=START,
        requested_end=START + timedelta(minutes=MINUTES),
        returned_start=START,
        returned_end=START + timedelta(minutes=MINUTES),
        raw_row_count=MINUTES,
        canonical_row_count=MINUTES,
        missing_interval_count=0,
        duplicate_observation_count=0,
        corrupt_rejected_count=0,
    )
    return RawDiagnosticSource(
        HistoricalBarDataset(manifest, tuple(bars)),
        "synthetic-sf335-" + case.lower(),
    )


def _request(source: RawDiagnosticSource, case: str) -> ScenarioResearchRequest:
    return ScenarioResearchRequest(
        mode=ScenarioMode.SCENARIO_RESEARCH,
        source=source,
        strategy_selection=SELECTION,
        engine_calculation_version="synthetic-engine-v1",
        assumptions=ScenarioAssumptionSet.btc_ohlc_path_v1(),
        profile=HistoricalExecutionAssumptionProfile.reference_raw(),
        resources=ScenarioResourcePolicy(
            "FINITE_FAIL_CLOSED", "1.0.0", 100, 1000, 1000, 1000, 1,
        ),
        is_start=START + timedelta(minutes=1250),
        oos_start=START + timedelta(minutes=SPLIT_OFFSET),
        measured_end=START + timedelta(minutes=MINUTES),
        repository_revision="sf335-fictional-no-historical-replay",
        synthetic_fixture_identity="synthetic-sf335-existing-" + case.lower(),
    )


def _lane(
    result: Any,
    membership: tuple[str, str | None],
    decision: datetime,
    split: datetime,
    scenario: tuple[str, str],
    case: str,
) -> Lane:
    status, local_id = membership
    if status == "BLOCKED":
        blockers = [
            blocker for blocker in result.blocked_decisions
            if blocker.interval_end == decision
            and blocker.blocking_opportunity_id == local_id
        ]
        if len(blockers) != 1 or blockers[0].blocking_state not in ("ARMED", "OPEN"):
            raise EvidenceError("UNVERIFIED_CAUSAL_BLOCKER")
        return Lane(
            scenario, "BLOCKED", None, local_id, blockers[0].blocking_state,
            "BLOCKED", "ACTIVE_SETUP_BLOCKED",
            None, None, None, None, None, None, None, None,
            decision, None, None, (), False,
        )
    outcomes = [
        outcome for outcome in result.outcomes
        if outcome.signal_interval_end == decision
        and outcome.opportunity_id == local_id
    ]
    if status != "CREATED" or len(outcomes) != 1:
        raise EvidenceError("INVALID_CREATED_IDENTITY")
    outcome = outcomes[0]
    if (
        outcome.terminal_event_bucket is None
        or (
            outcome.terminal_event_bucket >= split
            and not (
                outcome.state == "EXPIRED"
                and outcome.reason == "VALIDITY_WINDOW_END"
                and outcome.terminal_event_bucket == split
            )
        )
    ):
        # Preserve the saved active state at split instead of inventing
        # terminal economics or collapsing OPEN and ARMED into one label.
        active_state = (
            "OPEN"
            if outcome.entry_bucket is not None and outcome.entry_bucket < split
            else "ARMED"
        )
        return Lane(
            scenario, "CREATED", local_id, None, None, "IS_CUTOFF_" + active_state,
            "IS_CUTOFF_ACTIVE_" + active_state,
            Decimal("90490.4") if case in ("S01", "S02") else None,
            None, None, None, None, None, None,
            outcome.signal_interval_start, decision,
            outcome.valid_until_boundary, None, (), False,
        )
    if outcome.state == "EXPIRED" and outcome.entry_price is not None:
        raise EvidenceError("EXPIRED_HAS_ENTRY")
    if outcome.state == "CLOSED" and (
        outcome.entry_price is None
        or outcome.exit_price is None
        or outcome.r is None
    ):
        raise EvidenceError("INCOMPLETE_CLOSED_OUTCOME")
    events: tuple[dict[str, Any], ...] = ()
    trace_available = False
    if len(result.outcomes) == 1:
        chosen = [
            trace.mapping() for trace in result.trace
            if decision <= trace.bucket_start <= outcome.terminal_event_bucket
            and trace.bucket_start < split
            and trace.action != "ASSUMED_SEGMENT"
        ]
        actions = [event["action"] for event in chosen]
        if (
            outcome.state == "CLOSED"
            and actions.count("ENTRY") == 1
            and actions.count(outcome.reason) == 1
        ):
            events = tuple(chosen)
            trace_available = True
        elif outcome.state == "EXPIRED" and "ENTRY" not in actions:
            events = tuple(chosen)
            trace_available = True
    return Lane(
        scenario, "CREATED", local_id, None, None,
        outcome.state, outcome.reason,
        Decimal("90490.4") if case in ("S01", "S02") else None,
        outcome.entry_price, outcome.entry_bucket,
        outcome.modeled_stop_price,
        outcome.modeled_target_price if outcome.entry_price is not None else None,
        outcome.exit_price, outcome.r,
        outcome.signal_interval_start, decision,
        outcome.valid_until_boundary, outcome.terminal_event_bucket,
        events, trace_available,
    )


def validate(example: Example) -> None:
    """Fail closed for mixed windows, identities, candles and lifecycle contradictions."""
    if len(example.lanes) != 4 or tuple(x.scenario for x in example.lanes) != SCENARIOS:
        raise EvidenceError("INVALID_FOUR_LANE_SET")
    for digest in (
        example.source_identity,
        example.configuration_identity,
        example.oracle_identity,
    ):
        if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            raise EvidenceError("UNAUTHENTICATED_FICTIONAL_SOURCE")
    if not example.decision_id or not example.candles:
        raise EvidenceError("MISSING_DECISION_OR_CANDLES")
    split = START + timedelta(minutes=SPLIT_OFFSET)
    if len(example.causal_memberships) != len(SCENARIOS):
        raise EvidenceError("MISSING_CAUSAL_ORACLE_MEMBERSHIP")
    previous: datetime | None = None
    for candle in example.candles:
        if (
            candle.at.tzinfo is None
            or candle.at.utcoffset() != timedelta(0)
            or not IS_START <= candle.at < IS_END
            or candle.at >= split
            or candle.at.second != 0 or candle.at.microsecond != 0
            or (
                previous is not None
                and candle.at != previous + timedelta(minutes=1)
            )
        ):
            raise EvidenceError("INCOMPLETE_CANDLE_SEQUENCE_OR_OOS")
        if (
            type(candle.volume) is not int or candle.volume < 0
            or not all(
                value.is_finite()
                for value in (candle.open, candle.high, candle.low, candle.close)
            )
            or candle.low <= 0
            or candle.low > min(candle.open, candle.close)
            or candle.high < max(candle.open, candle.close)
        ):
            raise EvidenceError("INVALID_FICTIONAL_OHLCV")
        previous = candle.at
    projected = {
        "domain": "sf335-fictional-is-view-v1",
        "decision": example.decision_id,
        "candles": [
            (bar.at.isoformat(), str(bar.open), str(bar.high), str(bar.low),
             str(bar.close), bar.volume)
            for bar in example.candles
        ],
    }
    if sha256(canonical_config_json(projected).encode("utf-8")).hexdigest() != (
        example.source_identity
    ):
        raise EvidenceError("CHANGED_IS_PROJECTION_IDENTITY")
    all_candles = {bar.at: bar for bar in example.candles}
    for lane, expected in zip(example.lanes, example.causal_memberships, strict=True):
        if (
            (lane.membership, lane.opportunity_id, lane.blocking_opportunity_id,
             lane.blocking_state) != expected
        ):
            raise EvidenceError("FORGED_CAUSAL_MEMBERSHIP")
        if (
            lane.signal_end.isoformat() != example.decision_id
            or lane.signal_end > split
            or lane.signal_end <= IS_START
            or lane.signal_end.second != 0
            or lane.signal_end.microsecond != 0
            or (lane.signal_end - START) % timedelta(minutes=5)
        ):
            raise EvidenceError("UNVERIFIED_DECISION_JOIN")
        for level in (
            lane.raw_trigger, lane.entry, lane.stop, lane.target, lane.exit,
        ):
            if level is not None and (
                not isinstance(level, Decimal) or not level.is_finite() or level <= 0
            ):
                raise EvidenceError("INVALID_POSITIVE_MODELED_LEVEL")
        if lane.gross_r is not None and (
            not isinstance(lane.gross_r, Decimal) or not lane.gross_r.is_finite()
        ):
            raise EvidenceError("NONFINITE_MODELED_R")
        if lane.membership == "BLOCKED":
            if (
                not lane.blocking_opportunity_id
                or lane.blocking_state not in ("ARMED", "OPEN")
                or lane.opportunity_id is not None
                or lane.events
                or any(value is not None for value in (
                    lane.entry, lane.entry_bucket, lane.target, lane.stop,
                    lane.exit, lane.gross_r,
                ))
            ):
                raise EvidenceError("FABRICATED_BLOCKED_OPPORTUNITY")
        elif lane.membership != "CREATED" or not lane.opportunity_id:
            raise EvidenceError("MISSING_LANE_LOCAL_OPPORTUNITY")
        if lane.membership == "BLOCKED":
            if (
                lane.state != "BLOCKED" or lane.reason != "ACTIVE_SETUP_BLOCKED"
                or lane.raw_trigger is not None or lane.signal_start is not None
                or lane.valid_until is not None or lane.terminal_bucket is not None
                or lane.trace_available
            ):
                raise EvidenceError("INVALID_BLOCKED_LIFECYCLE")
        else:
            if lane.blocking_opportunity_id is not None or lane.blocking_state is not None:
                raise EvidenceError("CREATED_HAS_BLOCKER")
            if lane.state not in (
                "CLOSED", "EXPIRED", "IS_CUTOFF_OPEN", "IS_CUTOFF_ARMED",
            ):
                raise EvidenceError("UNKNOWN_CREATED_LIFECYCLE")
            if (
                lane.signal_start is None
                or lane.signal_end - lane.signal_start != timedelta(minutes=5)
            ):
                raise EvidenceError("INVALID_SIGNAL_INTERVAL")
        if lane.state == "EXPIRED" and any(value is not None for value in (
            lane.entry, lane.entry_bucket, lane.target, lane.exit, lane.gross_r,
        )):
            raise EvidenceError("FABRICATED_EXPIRED_FILL")
        if lane.state == "EXPIRED" and (
            lane.reason not in (
                "PRE_ENTRY_INVALIDATION", "VALIDITY_WINDOW_END", "STRATEGY_CUTOFF",
            )
            or lane.terminal_bucket is None
        ):
            raise EvidenceError("INVALID_EXPIRED_LIFECYCLE")
        if lane.state == "CLOSED":
            if (
                lane.entry is None or lane.entry_bucket is None
                or lane.stop is None or lane.target is None
                or lane.exit is None or lane.gross_r is None
                or lane.terminal_bucket is None
                or lane.reason not in ("STOP", "TARGET")
            ):
                raise EvidenceError("INCOMPLETE_CLOSED_LIFECYCLE")
            if not lane.stop < lane.entry < lane.target:
                raise EvidenceError("CONTRADICTORY_CLOSED_LEVELS")
            if not lane.signal_end <= lane.entry_bucket <= lane.terminal_bucket:
                raise EvidenceError("INVALID_ENTRY_TERMINAL_ORDER")
        if lane.state in ("IS_CUTOFF_OPEN", "IS_CUTOFF_ARMED") and (
            lane.reason != "IS_CUTOFF_ACTIVE_" + lane.state.removeprefix("IS_CUTOFF_")
            or lane.terminal_bucket is not None
            or lane.events or lane.trace_available
            or any(value is not None for value in (
                lane.entry, lane.entry_bucket, lane.stop, lane.target,
                lane.exit, lane.gross_r,
            ))
        ):
            raise EvidenceError("INVALID_IS_RIGHT_CENSOR")
        if lane.membership == "CREATED":
            signal_buckets = [
                lane.signal_end - timedelta(minutes=offset)
                for offset in range(1, 6)
            ]
            if any(bucket not in all_candles for bucket in signal_buckets):
                raise EvidenceError("INCOMPLETE_COMPLETED_SIGNAL_CANDLE")
            if lane.signal_start != signal_buckets[-1]:
                raise EvidenceError("WRONG_SIGNAL_START")
            if lane.valid_until is not None and (
                lane.valid_until <= lane.signal_end
                or lane.valid_until.second != 0
                or lane.valid_until.microsecond != 0
            ):
                raise EvidenceError("INVALID_VALIDITY_BOUNDARY")
            if lane.entry_bucket is not None and lane.entry_bucket not in all_candles:
                raise EvidenceError("ENTRY_BUCKET_NOT_DISPLAYED")
            if lane.terminal_bucket is not None:
                if (
                    lane.terminal_bucket < lane.signal_end
                    or lane.terminal_bucket > split
                    or lane.terminal_bucket >= IS_END
                    or (
                        lane.terminal_bucket != split
                        and lane.terminal_bucket not in all_candles
                    )
                    or (
                        lane.terminal_bucket == split
                        and not (
                            lane.state == "EXPIRED"
                            and lane.reason == "VALIDITY_WINDOW_END"
                        )
                    )
                ):
                    raise EvidenceError("INVALID_TERMINAL_BUCKET")
        if not lane.trace_available and lane.events:
            raise EvidenceError("UNATTRIBUTABLE_TRACE_PRESENT")
        previous_event: datetime | None = None
        actions: list[str] = []
        for event in lane.events:
            bucket = event["bucket_start"]
            at = datetime.fromisoformat(bucket) if isinstance(bucket, str) else bucket
            if (
                at < lane.signal_end or at >= split or at >= IS_END
                or at not in all_candles or at.second or at.microsecond
            ):
                raise EvidenceError("EVENT_OUTSIDE_IS")
            if event["action"] not in ("ENTRY", "STOP", "TARGET", "INVALIDATION"):
                raise EvidenceError("UNSUPPORTED_TRACE")
            if event["ordering"] not in ("ASSUMED", "OBSERVED_OPEN"):
                raise EvidenceError("INVALID_MODELED_ORDERING")
            if previous_event is not None and at < previous_event:
                raise EvidenceError("REORDERED_MODEL_TRACE")
            previous_event = at
            level = event.get("to_level")
            base = event.get("modeled_base")
            origin = event.get("from_level")
            if (
                not isinstance(level, Decimal) or not level.is_finite()
                or not isinstance(origin, Decimal) or not origin.is_finite()
                or not isinstance(base, Decimal) or base != level
            ):
                raise EvidenceError("INCOMPLETE_TRACE_PRICE")
            if event["ordering"] == "OBSERVED_OPEN" and origin != level:
                raise EvidenceError("FORGED_OBSERVED_OPEN")
            source_bar = all_candles[at]
            if (
                level < source_bar.low or level > source_bar.high
                or (event["ordering"] == "OBSERVED_OPEN" and level != source_bar.open)
            ):
                raise EvidenceError("TRACE_CROSSING_OUTSIDE_CANDLE")
            actions.append(str(event["action"]))
        if lane.trace_available and lane.state == "CLOSED" and (
            actions.count("ENTRY") != 1 or actions.count(lane.reason) != 1
            or actions[0] != "ENTRY" or actions[-1] != lane.reason
        ):
            raise EvidenceError("CONTRADICTORY_CLOSED_TRACE")
        if lane.trace_available and lane.state == "EXPIRED" and "ENTRY" in actions:
            raise EvidenceError("EXPIRED_HAS_ENTRY_TRACE")
        if lane.trace_available and lane.state == "CLOSED":
            entries = [event for event in lane.events if event["action"] == "ENTRY"]
            terminals = [
                event for event in lane.events if event["action"] == lane.reason
            ]
            if (
                datetime.fromisoformat(entries[0]["bucket_start"]) != lane.entry_bucket
                or datetime.fromisoformat(terminals[0]["bucket_start"])
                != lane.terminal_bucket
            ):
                raise EvidenceError("TRACE_BUCKET_MISMATCH")


def _build(case: str, *, perturb_fictional_oos: bool = False) -> Example:
    """Build and verify fictional source/decision through existing runner and oracle."""
    if case not in DECISION_CASES:
        raise EvidenceError("UNKNOWN_FICTIONAL_CASE")
    source = _source(case, perturb_fictional_oos=perturb_fictional_oos)
    request = _request(source, case)
    signals = (251, 252) if case == "F1" else (251,)
    registry = StrategyRegistry((
        StrategyRegistration(
            SELECTION.strategy_id,
            SELECTION.strategy_version,
            lambda params: _SyntheticSignal(signals),
        ),
    ))
    oracle = _decode_canonical(actionable_decision_oracle(request, registry=registry))
    decisions = oracle["actionable_5m_decision_ends"]
    if len(decisions) != (2 if case == "F1" else 1):
        raise EvidenceError("INCOMPLETE_ACTIONABLE_ORACLE")
    identity = decisions[-1]
    decision = datetime.fromisoformat(identity)
    results: dict[tuple[str, str], Any] = {}
    mappings: dict[tuple[str, str], dict[str, object]] = {}
    for scenario in SCENARIOS:
        path, profile = scenario
        variation = replace(
            request,
            assumptions=(
                ScenarioAssumptionSet.btc_ohlc_path_v1()
                if path == "BTC_OHLC_PATH_V1"
                else ScenarioAssumptionSet.btc_olhc_path_v1()
            ),
            profile=(
                HistoricalExecutionAssumptionProfile.reference_raw()
                if profile == "REFERENCE_RAW"
                else HistoricalExecutionAssumptionProfile.adverse_raw()
            ),
        )
        result = ScenarioResearchRunner(registry=registry).run_verified(variation)
        if (
            result.failure is not None
            or result.unsupported
            or not result.replay_verified
        ):
            raise EvidenceError("UNQUALIFIED_FICTIONAL_RESULT")
        results[scenario] = result
        mappings[scenario] = result.reportable_mapping()
    ledger = cross_lane_decision_causes(
        mappings, set(decisions),
        is_start=request.is_start, oos_start=request.oos_start,
    )
    if set(ledger[identity]) != set(SCENARIOS):
        raise EvidenceError("INCOMPLETE_CAUSAL_JOIN")
    lanes = tuple(
        _lane(results[key], ledger[identity][key], decision, request.oos_start, key, case)
        for key in SCENARIOS
    )
    begin = decision - timedelta(minutes=6)
    end = min(decision + timedelta(minutes=8), request.oos_start)
    candles = tuple(
        Candle(
            bar.interval.start,
            bar.open.value, bar.high.value, bar.low.value, bar.close.value,
            bar.volume,
        )
        for bar in source.dataset.bars
        if begin <= bar.interval.start < end
        and IS_START <= bar.interval.start < IS_END
    )
    # A digest of permitted IS-only presentation rows, not the underlying
    # mixed-window source dataset identity (which depends on fictional OOS).
    projection_digest = sha256(canonical_config_json({
        "domain": "sf335-fictional-is-view-v1",
        "decision": identity,
        "candles": [
            (bar.at.isoformat(), str(bar.open), str(bar.high), str(bar.low),
             str(bar.close), bar.volume)
            for bar in candles
        ],
    }).encode("utf-8")).hexdigest()
    evidence = Example(
        case, identity, projection_digest,
        str(oracle["strategy_config_hash"]), candles, lanes,
        str(oracle["oracle_id"]),
        tuple(
            (
                ledger[identity][scenario][0],
                ledger[identity][scenario][1]
                if ledger[identity][scenario][0] == "CREATED" else None,
                ledger[identity][scenario][1]
                if ledger[identity][scenario][0] == "BLOCKED" else None,
                next((
                    item.blocking_state
                    for item in results[scenario].blocked_decisions
                    if item.interval_end == decision
                ), None)
                if ledger[identity][scenario][0] == "BLOCKED" else None,
            )
            for scenario in SCENARIOS
        ),
    )
    validate(evidence)
    return evidence


@lru_cache(maxsize=3)
def fixture(case: str = "S02") -> Example:
    return _build(case)


def fictional_oos_noninterference(case: str = "S02") -> bool:
    """Re-run *only fictional* post-split suffix and compare permitted IS view.

    Mixed-window oracle and full-source digest may change, but they must
    never appear in the returned IS view or its chart.
    """
    original = fixture(case)
    changed = _build(case, perturb_fictional_oos=True)
    def presented_lanes(example: Example) -> tuple[Lane, ...]:
        # Original run/opportunity/blocker IDs may bind to full-source hashes.
        # Verify their relationships internally, but do NOT include them
        # in the permitted IS-only comparison or browser representation.
        return tuple(replace(
            lane, opportunity_id=None, blocking_opportunity_id=None,
        ) for lane in example.lanes)

    return (
        original.decision_id == changed.decision_id
        and original.source_identity == changed.source_identity
        and original.configuration_identity == changed.configuration_identity
        and original.candles == changed.candles
        and presented_lanes(original) == presented_lanes(changed)
    )


def fictional_active_split_noninterference() -> dict[str, object]:
    """F1 synthetic-only OPEN-at-split counterfactual, never historical data.

    Runs the existing research engine for the same fictional IS prefix, then
    changes a strictly post-split bar. The actual post-split outcome must
    change while the permitted IS view (not private run IDs) stays identical.
    """
    split = START + timedelta(minutes=1260)
    decision = START + timedelta(minutes=1255)
    from signalforge.config.identity import config_hash

    registry = StrategyRegistry((
        StrategyRegistration(
            SELECTION.strategy_id, SELECTION.strategy_version,
            lambda params: _SyntheticSignal((251,)),
        ),
    ))
    views: list[dict[str, object]] = []
    outcomes: list[tuple[object, ...]] = []
    for changed in (False, True):
        source = _source(
            "F1", perturb_fictional_oos=changed, perturb_at_offset=1261,
        )
        request = replace(
            _request(source, "F1"),
            oos_start=split,
            assumptions=ScenarioAssumptionSet.btc_ohlc_path_v1(),
            profile=HistoricalExecutionAssumptionProfile.adverse_raw(),
        )
        result = ScenarioResearchRunner(registry=registry).run_verified(request)
        if result.failure is not None or result.unsupported or not result.replay_verified:
            raise EvidenceError("UNQUALIFIED_ACTIVE_SPLIT_FIXTURE")
        matches = [
            item for item in result.outcomes
            if item.signal_interval_end == decision
        ]
        if len(matches) != 1:
            raise EvidenceError("INCOMPLETE_ACTIVE_SPLIT_OUTCOME")
        outcome = matches[0]
        lane = _lane(
            result, ("CREATED", outcome.opportunity_id),
            decision, split, SCENARIOS[2], "F1",
        )
        if lane.state != "IS_CUTOFF_OPEN":
            raise EvidenceError("EXPECTED_OPEN_AT_SPLIT")
        if any(value is not None for value in (
            lane.entry, lane.stop, lane.target, lane.exit, lane.gross_r,
            lane.entry_bucket, lane.terminal_bucket,
        )):
            raise EvidenceError("CUTOFF_TERMINAL_ECONOMICS_EXPOSED")
        candles = tuple(
            Candle(
                bar.interval.start, bar.open.value, bar.high.value,
                bar.low.value, bar.close.value, bar.volume,
            )
            for bar in source.dataset.bars
            if decision - timedelta(minutes=5) <= bar.interval.start < split
        )
        # Only public fictional pre-split candle inputs and static selection
        # determine this presentation ID. It cannot encode the suffix.
        presentation_id = config_hash({
            "domain": "sf335-f1-open-is-view-v1",
            "decision": decision.isoformat(),
            "candles": tuple(
                (bar.at.isoformat(), str(bar.open), str(bar.high),
                 str(bar.low), str(bar.close), bar.volume)
                for bar in candles
            ),
        })
        views.append({
            "decision": decision.isoformat(),
            "scenario": SCENARIOS[2],
            "state": lane.state,
            "reason": lane.reason,
            "membership": lane.membership,
            "entry": lane.entry,
            "stop": lane.stop,
            "target": lane.target,
            "exit": lane.exit,
            "gross_r": lane.gross_r,
            "presentation_id": presentation_id,
            "candles": candles,
        })
        outcomes.append((
            outcome.state, outcome.reason, outcome.exit_price,
            outcome.r, outcome.terminal_event_bucket,
        ))
    if outcomes[0] == outcomes[1]:
        raise EvidenceError("POST_SPLIT_OUTCOMES_NOT_DIFFERENT")
    if views[0] != views[1]:
        raise EvidenceError("POST_SPLIT_AFFECTED_PERMITTED_IS_VIEW")
    return {
        "post_split_outcomes_differ": outcomes[0] != outcomes[1],
        "permitted_is_views_identical": views[0] == views[1],
        "at_split_state": views[0]["state"],
        "presentation_id_stable": (
            views[0]["presentation_id"] == views[1]["presentation_id"]
        ),
        "null_terminal_economics": all(
            views[0][name] is None
            for name in ("entry", "stop", "target", "exit", "gross_r")
        ),
    }
