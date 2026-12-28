from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from signalforge.config.btc_momentum_baseline_v0 import BtcMomentumBaselineV0Config
from signalforge.config.rsi_mean_reversion_v1 import RsiMeanReversionV1Config
from signalforge.domain.ids import InstrumentId
from signalforge.domain.indicators import (
    AdxRequirement,
    EmaRequirement,
    IndicatorKind,
    IndicatorReading,
    IndicatorSnapshot,
    MacdRequirement,
    RsiRequirement,
)
from signalforge.domain.strategy_evidence import (
    STRATEGY_EVIDENCE_SCHEMA,
    EvidenceProvenance,
    IndicatorDefinitionV1,
    IndicatorDisplayRole,
    IndicatorObservationReadingV1,
    IndicatorObservationV1,
    IndicatorReadiness,
    StrategyEvidenceBindingV1,
    indicator_definitions_for_requirements,
)
from signalforge.domain.time import IST, CandleInterval
from signalforge.runtime.btc_momentum_baseline_v0 import BtcMomentumBaselineV0Strategy
from signalforge.runtime.rsi_mean_reversion_v1 import RsiMeanReversionV1Strategy

BTC_INSTRUMENT = InstrumentId("DELTA:BTCUSD")
RSI_INSTRUMENT = InstrumentId("NSE:RELIANCE")
INTERVAL_5M = CandleInterval(
    datetime(2026, 1, 1, 8, 55, tzinfo=UTC),
    datetime(2026, 1, 1, 9, 0, tzinfo=UTC),
)
CALC_VERSION = "indicators-v1"


def _btc_binding() -> StrategyEvidenceBindingV1:
    strategy = BtcMomentumBaselineV0Strategy(BtcMomentumBaselineV0Config())
    return StrategyEvidenceBindingV1.for_strategy(
        strategy=strategy.identity,
        strategy_config_hash=strategy.config_identity.config_hash,
        requirements=strategy.indicator_requirements,
        timeframe_minutes=5,
        calculation_version=CALC_VERSION,
        diagnostic_only_keys=frozenset({"macd:12:26:9"}),
    )


def _rsi_binding() -> StrategyEvidenceBindingV1:
    strategy = RsiMeanReversionV1Strategy(RsiMeanReversionV1Config())
    return StrategyEvidenceBindingV1.for_strategy(
        strategy=strategy.identity,
        strategy_config_hash=strategy.config_identity.config_hash,
        requirements=strategy.indicator_requirements,
        timeframe_minutes=5,
        calculation_version=CALC_VERSION,
    )


def _btc_ready_snapshot(interval: CandleInterval = INTERVAL_5M) -> IndicatorSnapshot:
    return IndicatorSnapshot(
        instrument_id=BTC_INSTRUMENT,
        interval=interval,
        calculation_version=CALC_VERSION,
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


def test_btc_momentum_definitions_and_ready_observation_round_trip() -> None:
    binding = _btc_binding()
    defs = binding.definitions

    assert [d.key for d in defs] == [
        "adx:14",
        "ema:20",
        "ema:50",
        "ema:9",
        "macd:12:26:9",
        "rsi:14",
    ]
    by_key = {d.key: d for d in defs}
    assert by_key["ema:9"].display_role is IndicatorDisplayRole.OVERLAY
    assert by_key["ema:9"].diagnostic_only is False
    assert by_key["macd:12:26:9"].display_role is IndicatorDisplayRole.OSCILLATOR
    assert by_key["macd:12:26:9"].outputs == ("line", "signal", "histogram")
    assert by_key["macd:12:26:9"].diagnostic_only is True

    # Definition mapping round-trip.
    for definition in defs:
        assert IndicatorDefinitionV1.from_mapping(definition.to_mapping()) == definition

    obs = IndicatorObservationV1.from_snapshot(
        _btc_ready_snapshot(),
        binding=binding,
        provenance=EvidenceProvenance.ORIGINAL_CAPTURED,
        continuity_healthy=True,
    )
    payload = obs.to_mapping()
    assert payload["schema_version"] == STRATEGY_EVIDENCE_SCHEMA
    assert payload["provenance"] == "ORIGINAL_CAPTURED"
    restored = IndicatorObservationV1.from_mapping(payload, binding=binding)
    assert restored == obs

    readings_by_key = {r.key: r for r in restored.readings}
    assert readings_by_key["ema:9"].value_map == {"value": "100.8"}
    assert readings_by_key["macd:12:26:9"].value_map == {
        "line": "0.42",
        "signal": "0.31",
        "histogram": "0.11",
    }
    assert all(r.readiness is IndicatorReadiness.READY for r in restored.readings)


def test_second_strategy_rsi_mean_reversion_uses_identical_contract() -> None:
    binding = _rsi_binding()
    defs = binding.definitions
    assert len(defs) == 1
    assert defs[0].key == "rsi:14"
    assert defs[0].kind is IndicatorKind.RSI
    assert defs[0].display_role is IndicatorDisplayRole.OSCILLATOR
    assert defs[0].diagnostic_only is False

    ready_snap = IndicatorSnapshot(
        instrument_id=RSI_INSTRUMENT,
        interval=INTERVAL_5M,
        calculation_version=CALC_VERSION,
        readings=(IndicatorReading(RsiRequirement(14), Decimal("28.4000")),),
    )
    obs = IndicatorObservationV1.from_snapshot(
        ready_snap,
        binding=binding,
        provenance=EvidenceProvenance.ORIGINAL_CAPTURED,
        continuity_healthy=True,
    )
    assert IndicatorObservationV1.from_mapping(obs.to_mapping(), binding=binding) == obs
    assert obs.readings[0].value_map == {"value": "28.4"}
    assert obs.readings[0].readiness is IndicatorReadiness.READY

    # Warmup state preserves explicit None without fabricating zero.
    warmup_snap = IndicatorSnapshot(
        instrument_id=RSI_INSTRUMENT,
        interval=INTERVAL_5M,
        calculation_version=CALC_VERSION,
        readings=(IndicatorReading(RsiRequirement(14), None),),
    )
    warmup_obs = IndicatorObservationV1.from_snapshot(
        warmup_snap,
        binding=binding,
        provenance=EvidenceProvenance.RECONSTRUCTED_DERIVED,
        continuity_healthy=True,
    )
    assert warmup_obs.provenance is EvidenceProvenance.RECONSTRUCTED_DERIVED
    assert warmup_obs.readings[0].readiness is IndicatorReadiness.WARMUP
    assert warmup_obs.readings[0].value_map == {"value": None}
    assert (
        IndicatorObservationV1.from_mapping(warmup_obs.to_mapping(), binding=binding)
        == warmup_obs
    )


def test_warmup_partial_macd_and_broken_continuity_unavailable_states() -> None:
    binding = _btc_binding()

    # Partial MACD warmup (line ready, signal/histogram None) + null EMA50.
    partial_snap = IndicatorSnapshot(
        instrument_id=BTC_INSTRUMENT,
        interval=INTERVAL_5M,
        calculation_version=CALC_VERSION,
        readings=(
            IndicatorReading(AdxRequirement(14), None),
            IndicatorReading(EmaRequirement(20), Decimal("99.8")),
            IndicatorReading(EmaRequirement(50), None),
            IndicatorReading(EmaRequirement(9), Decimal("100.5")),
            IndicatorReading(MacdRequirement(12, 26, 9), Decimal("0.12"), None, None),
            IndicatorReading(RsiRequirement(14), Decimal("55.0")),
        ),
    )
    warmup_obs = IndicatorObservationV1.from_snapshot(
        partial_snap,
        binding=binding,
        provenance=EvidenceProvenance.ORIGINAL_CAPTURED,
        continuity_healthy=True,
    )
    by_key = {r.key: r for r in warmup_obs.readings}
    assert by_key["ema:9"].readiness is IndicatorReadiness.READY
    assert by_key["ema:50"].readiness is IndicatorReadiness.WARMUP
    assert by_key["macd:12:26:9"].readiness is IndicatorReadiness.WARMUP
    assert by_key["macd:12:26:9"].value_map == {
        "line": "0.12",
        "signal": None,
        "histogram": None,
    }

    # Broken continuity forces all readings UNAVAILABLE with explicit null outputs.
    unavail_obs = IndicatorObservationV1.from_snapshot(
        _btc_ready_snapshot(),
        binding=binding,
        provenance=EvidenceProvenance.ORIGINAL_CAPTURED,
        continuity_healthy=False,
    )
    assert all(r.readiness is IndicatorReadiness.UNAVAILABLE for r in unavail_obs.readings)
    assert all(all(v is None for v in r.value_map.values()) for r in unavail_obs.readings)


def test_canonical_interval_enforced_consistently_at_all_boundaries() -> None:
    binding = _btc_binding()
    non_utc_interval = CandleInterval(
        datetime(2026, 1, 1, 14, 25, tzinfo=IST),
        datetime(2026, 1, 1, 14, 30, tzinfo=IST),
    )
    sub_minute_interval = CandleInterval(
        datetime(2026, 1, 1, 8, 55, 30, tzinfo=UTC),
        datetime(2026, 1, 1, 9, 0, 30, tzinfo=UTC),
    )

    # Non-UTC aware interval rejected at from_snapshot and direct construction.
    with pytest.raises(ValueError, match="must be in UTC"):
        IndicatorObservationV1.from_snapshot(
            _btc_ready_snapshot(interval=non_utc_interval),
            binding=binding,
            provenance=EvidenceProvenance.ORIGINAL_CAPTURED,
            continuity_healthy=True,
        )

    # Sub-minute UTC interval rejected at from_snapshot and direct construction.
    with pytest.raises(ValueError, match="whole UTC minute"):
        IndicatorObservationV1.from_snapshot(
            _btc_ready_snapshot(interval=sub_minute_interval),
            binding=binding,
            provenance=EvidenceProvenance.ORIGINAL_CAPTURED,
            continuity_healthy=True,
        )

    valid_payload = IndicatorObservationV1.from_snapshot(
        _btc_ready_snapshot(),
        binding=binding,
        provenance=EvidenceProvenance.ORIGINAL_CAPTURED,
        continuity_healthy=True,
    ).to_mapping()

    # Non-UTC and sub-minute strings equally rejected at from_mapping.
    with pytest.raises(ValueError, match="must be in UTC"):
        IndicatorObservationV1.from_mapping(
            dict(
                valid_payload,
                interval_start=non_utc_interval.start.isoformat(),
                interval_end=non_utc_interval.end.isoformat(),
            ),
            binding=binding,
        )
    with pytest.raises(ValueError, match="whole UTC minute"):
        IndicatorObservationV1.from_mapping(
            dict(
                valid_payload,
                interval_start=sub_minute_interval.start.isoformat(),
                interval_end=sub_minute_interval.end.isoformat(),
            ),
            binding=binding,
        )


def test_legacy_snapshot_ready_override_and_explicit_continuity_enforced() -> None:
    binding = _btc_binding()
    legacy_not_ready = IndicatorSnapshot(
        instrument_id=BTC_INSTRUMENT,
        interval=INTERVAL_5M,
        calculation_version=CALC_VERSION,
        ready=False,
        ema9=Decimal("100.8"),
        ema20=Decimal("99.5"),
        ema50=Decimal("98.2"),
        rsi14=Decimal("61.25"),
        adx14=Decimal("24.8"),
        macd_line=Decimal("0.42"),
        macd_signal=Decimal("0.31"),
        macd_histogram=Decimal("0.11"),
    )
    assert legacy_not_ready.ready is False
    assert all(r.ready for r in legacy_not_ready.readings)

    # Must fail closed rather than silently labeling all readings READY.
    with pytest.raises(ValueError, match="Incompatible legacy IndicatorSnapshot"):
        IndicatorObservationV1.from_snapshot(
            legacy_not_ready,
            binding=binding,
            provenance=EvidenceProvenance.ORIGINAL_CAPTURED,
            continuity_healthy=True,
        )

    # Broken continuity explicitly forces UNAVAILABLE even for legacy snapshots.
    unavail = IndicatorObservationV1.from_snapshot(
        legacy_not_ready,
        binding=binding,
        provenance=EvidenceProvenance.ORIGINAL_CAPTURED,
        continuity_healthy=False,
    )
    assert all(r.readiness is IndicatorReadiness.UNAVAILABLE for r in unavail.readings)

    # Missing or non-bool continuity_healthy rejected.
    with pytest.raises(TypeError):
        IndicatorObservationV1.from_snapshot(  # type: ignore[call-arg]
            _btc_ready_snapshot(),
            binding=binding,
            provenance=EvidenceProvenance.ORIGINAL_CAPTURED,
        )
    with pytest.raises(TypeError, match="explicit bool"):
        IndicatorObservationV1.from_snapshot(
            _btc_ready_snapshot(),
            binding=binding,
            provenance=EvidenceProvenance.ORIGINAL_CAPTURED,
            continuity_healthy=1,  # type: ignore[arg-type]
        )


def test_fail_closed_negative_validations() -> None:
    strategy = BtcMomentumBaselineV0Strategy(BtcMomentumBaselineV0Config())
    binding = _btc_binding()
    valid_payload = IndicatorObservationV1.from_snapshot(
        _btc_ready_snapshot(),
        binding=binding,
        provenance=EvidenceProvenance.ORIGINAL_CAPTURED,
        continuity_healthy=True,
    ).to_mapping()

    # 1. Binary float rejected (exact decimal string required).
    float_payload = dict(valid_payload)
    float_payload["readings"] = [
        {**r, "values": {"value": 100.8}} if r["key"] == "ema:9" else r
        for r in valid_payload["readings"]
    ]
    with pytest.raises(TypeError, match="exact decimal string"):
        IndicatorObservationV1.from_mapping(float_payload, binding=binding)

    # 2. Non-finite decimal string rejected.
    nan_payload = dict(valid_payload)
    nan_payload["readings"] = [
        {**r, "values": {"value": "NaN"}} if r["key"] == "ema:9" else r
        for r in valid_payload["readings"]
    ]
    with pytest.raises(ValueError, match="finite decimal string"):
        IndicatorObservationV1.from_mapping(nan_payload, binding=binding)

    # 3. Unready (null output) marked READY rejected.
    bad_ready_payload = dict(valid_payload)
    bad_ready_payload["readings"] = [
        {**r, "readiness": "READY", "values": {"value": None}} if r["key"] == "ema:9" else r
        for r in valid_payload["readings"]
    ]
    with pytest.raises(ValueError, match="must not contain null outputs"):
        IndicatorObservationV1.from_mapping(bad_ready_payload, binding=binding)

    # 4. UNAVAILABLE with non-null output rejected.
    with pytest.raises(ValueError, match="must have all null outputs"):
        IndicatorObservationReadingV1(
            key="ema:9",
            readiness=IndicatorReadiness.UNAVAILABLE,
            values=(("value", "100.8"),),
        )

    # 5. Unknown indicator key rejected.
    unknown_key_payload = dict(valid_payload)
    unknown_key_payload["readings"] = [
        *valid_payload["readings"],
        {"key": "ema:200", "readiness": "READY", "values": {"value": "95.0"}},
    ]
    with pytest.raises(ValueError, match="Unknown indicator key"):
        IndicatorObservationV1.from_mapping(unknown_key_payload, binding=binding)

    # 6. Missing declared indicator key rejected.
    missing_key_payload = dict(valid_payload)
    missing_key_payload["readings"] = [
        r for r in valid_payload["readings"] if r["key"] != "adx:14"
    ]
    with pytest.raises(ValueError, match="do not match declared"):
        IndicatorObservationV1.from_mapping(missing_key_payload, binding=binding)

    # 7. Invalid provenance rejected.
    bad_prov_payload = dict(valid_payload, provenance="ESTIMATED")
    with pytest.raises(ValueError, match="Invalid EvidenceProvenance"):
        IndicatorObservationV1.from_mapping(bad_prov_payload, binding=binding)

    # 8. Timeframe duration mismatch rejected (1m interval on 5m binding).
    bad_tf_payload = dict(
        valid_payload,
        interval_end=(INTERVAL_5M.start + timedelta(minutes=1)).isoformat(),
    )
    with pytest.raises(ValueError, match="timeframe_minutes"):
        IndicatorObservationV1.from_mapping(bad_tf_payload, binding=binding)

    # 9. Calculation version mismatch rejected.
    bad_calc_payload = dict(valid_payload, calculation_version="indicators-v99")
    with pytest.raises(ValueError, match="calculation_version"):
        IndicatorObservationV1.from_mapping(bad_calc_payload, binding=binding)

    # 10. Unknown diagnostic_only_keys rejected.
    with pytest.raises(ValueError, match="Unknown diagnostic_only"):
        indicator_definitions_for_requirements(
            strategy.indicator_requirements,
            timeframe_minutes=5,
            calculation_version=CALC_VERSION,
            diagnostic_only_keys=frozenset({"ema:200"}),
        )

    # 11. Non-canonical decimal text (trailing zeros) rejected.
    non_canonical_payload = dict(valid_payload)
    non_canonical_payload["readings"] = [
        {**r, "values": {"value": "100.8000"}} if r["key"] == "ema:9" else r
        for r in valid_payload["readings"]
    ]
    with pytest.raises(ValueError, match="canonical decimal formatting"):
        IndicatorObservationV1.from_mapping(non_canonical_payload, binding=binding)

    # 12. Substituted syntactically valid 64-hex strategy_config_hash rejected fail-closed.
    substituted_hash_payload = dict(valid_payload, strategy_config_hash="0" * 64)
    with pytest.raises(ValueError, match="strategy_config_hash does not match"):
        IndicatorObservationV1.from_mapping(substituted_hash_payload, binding=binding)

    # 13. Wrong strategy_id rejected fail-closed.
    wrong_id_payload = dict(valid_payload, strategy_id="other_strategy")
    with pytest.raises(ValueError, match="strategy_id"):
        IndicatorObservationV1.from_mapping(wrong_id_payload, binding=binding)

    # 14. Wrong strategy_version rejected fail-closed.
    wrong_ver_payload = dict(valid_payload, strategy_version="9.9.9")
    with pytest.raises(ValueError, match="strategy_version"):
        IndicatorObservationV1.from_mapping(wrong_ver_payload, binding=binding)
