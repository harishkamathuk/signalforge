"""Versioned canonical strategy-agnostic indicator evidence contract (SF-451)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

from signalforge.domain.identity import canonical_decimal
from signalforge.domain.ids import InstrumentId
from signalforge.domain.indicators import (
    AdxRequirement,
    EmaRequirement,
    IndicatorKind,
    IndicatorReading,
    IndicatorRequirement,
    IndicatorRequirements,
    IndicatorSnapshot,
    MacdRequirement,
    RsiRequirement,
    indicator_requirement_key,
)
from signalforge.domain.provenance import StrategyIdentity
from signalforge.domain.time import CandleInterval

STRATEGY_EVIDENCE_SCHEMA = "sf-strategy-evidence-v1"
_DECIMAL_TEXT_RE = re.compile(r"^[+-]?[0-9]+(?:\.[0-9]+)?$")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


class IndicatorDisplayRole(StrEnum):
    """Generic chart presentation role driven by strategy metadata."""

    OVERLAY = "overlay"
    OSCILLATOR = "oscillator"


class IndicatorReadiness(StrEnum):
    """Completed-candle readiness classification for one indicator observation."""

    READY = "READY"
    WARMUP = "WARMUP"
    UNAVAILABLE = "UNAVAILABLE"


class EvidenceProvenance(StrEnum):
    """Explicit origin of persisted or serialized indicator observations."""

    ORIGINAL_CAPTURED = "ORIGINAL_CAPTURED"
    RECONSTRUCTED_DERIVED = "RECONSTRUCTED_DERIVED"


def _require_non_empty_str(value: object, name: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _require_positive_int(value: object, name: str) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError(f"{name} must be a strictly positive integer")
    return value


def _require_canonical_decimal_text(value: object, name: str) -> str:
    if type(value) is not str:
        raise TypeError(f"{name} must be an exact decimal string, not {type(value).__name__}")
    if not _DECIMAL_TEXT_RE.fullmatch(value):
        raise ValueError(f"{name} must be a finite decimal string: {value!r}")
    try:
        parsed = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"{name} is not a valid decimal: {value!r}") from exc
    if not parsed.is_finite():
        raise ValueError(f"{name} must be finite")
    if value != canonical_decimal(parsed):
        raise ValueError(f"{name} must use canonical decimal formatting: {value!r}")
    return value


def _require_canonical_utc_minute(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError(f"{name} must be a datetime")
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ValueError(f"{name} must be in UTC")
    if value.second != 0 or value.microsecond != 0:
        raise ValueError(f"{name} must align to a whole UTC minute")
    return value


def _parse_canonical_utc_minute(value: object, name: str) -> datetime:
    text = _require_non_empty_str(value, name)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{name} must be an ISO-8601 UTC timestamp") from exc
    return _require_canonical_utc_minute(parsed, name)


def _requirement_metadata(
    requirement: IndicatorRequirement,
) -> tuple[IndicatorKind, tuple[tuple[str, int], ...], tuple[str, ...], IndicatorDisplayRole]:
    if isinstance(requirement, EmaRequirement):
        return (
            IndicatorKind.EMA,
            (("period", requirement.period),),
            ("value",),
            IndicatorDisplayRole.OVERLAY,
        )
    if isinstance(requirement, RsiRequirement):
        return (
            IndicatorKind.RSI,
            (("period", requirement.period),),
            ("value",),
            IndicatorDisplayRole.OSCILLATOR,
        )
    if isinstance(requirement, AdxRequirement):
        return (
            IndicatorKind.ADX,
            (("period", requirement.period),),
            ("value",),
            IndicatorDisplayRole.OSCILLATOR,
        )
    if isinstance(requirement, MacdRequirement):
        return (
            IndicatorKind.MACD,
            (
                ("fast_period", requirement.fast_period),
                ("signal_period", requirement.signal_period),
                ("slow_period", requirement.slow_period),
            ),
            ("line", "signal", "histogram"),
            IndicatorDisplayRole.OSCILLATOR,
        )
    raise TypeError(f"Unsupported indicator requirement type: {type(requirement).__name__}")


def _requirement_from_definition_fields(
    kind: IndicatorKind,
    parameters: Mapping[str, int],
) -> IndicatorRequirement:
    if kind is IndicatorKind.EMA:
        if set(parameters) != {"period"}:
            raise ValueError("EMA definition requires exactly {'period'} parameter")
        return EmaRequirement(parameters["period"])
    if kind is IndicatorKind.RSI:
        if set(parameters) != {"period"}:
            raise ValueError("RSI definition requires exactly {'period'} parameter")
        return RsiRequirement(parameters["period"])
    if kind is IndicatorKind.ADX:
        if set(parameters) != {"period"}:
            raise ValueError("ADX definition requires exactly {'period'} parameter")
        return AdxRequirement(parameters["period"])
    if kind is IndicatorKind.MACD:
        if set(parameters) != {"fast_period", "slow_period", "signal_period"}:
            raise ValueError(
                "MACD definition requires exactly {'fast_period', 'slow_period', 'signal_period'}"
            )
        return MacdRequirement(
            fast_period=parameters["fast_period"],
            slow_period=parameters["slow_period"],
            signal_period=parameters["signal_period"],
        )
    raise ValueError(f"Unsupported indicator kind: {kind}")


@dataclass(frozen=True, slots=True)
class IndicatorDefinitionV1:
    """Typed, versioned declaration of one strategy indicator output."""

    key: str
    kind: IndicatorKind
    parameters: tuple[tuple[str, int], ...]
    outputs: tuple[str, ...]
    timeframe_minutes: int
    display_role: IndicatorDisplayRole
    diagnostic_only: bool
    calculation_version: str

    def __post_init__(self) -> None:
        _require_non_empty_str(self.key, "key")
        if not isinstance(self.kind, IndicatorKind):
            raise TypeError("kind must be an IndicatorKind")
        _require_positive_int(self.timeframe_minutes, "timeframe_minutes")
        if not isinstance(self.display_role, IndicatorDisplayRole):
            raise TypeError("display_role must be an IndicatorDisplayRole")
        if type(self.diagnostic_only) is not bool:
            raise TypeError("diagnostic_only must be a bool")
        _require_non_empty_str(self.calculation_version, "calculation_version")

        param_keys = tuple(k for k, _ in self.parameters)
        if not param_keys or param_keys != tuple(sorted(param_keys)) or len(param_keys) != len(
            set(param_keys)
        ):
            raise ValueError("parameters must have unique sorted non-empty keys")
        param_map: dict[str, int] = {}
        for k, v in self.parameters:
            _require_non_empty_str(k, "parameter key")
            param_map[k] = _require_positive_int(v, f"parameter {k}")

        requirement = _requirement_from_definition_fields(self.kind, param_map)
        expected_key = indicator_requirement_key(requirement)
        expected_kind, expected_params, expected_outputs, expected_role = _requirement_metadata(
            requirement
        )
        if self.key != expected_key:
            raise ValueError(
                f"Definition key {self.key!r} does not match canonical {expected_key!r}"
            )
        if self.kind is not expected_kind or self.parameters != expected_params:
            raise ValueError("Definition kind/parameters mismatch")
        if self.outputs != expected_outputs:
            raise ValueError(f"Definition outputs {self.outputs!r} must equal {expected_outputs!r}")
        if self.display_role is not expected_role:
            raise ValueError(
                f"Definition display_role {self.display_role!r} must equal {expected_role!r}"
            )

    @classmethod
    def from_requirement(
        cls,
        requirement: IndicatorRequirement,
        *,
        timeframe_minutes: int,
        calculation_version: str,
        diagnostic_only: bool = False,
    ) -> IndicatorDefinitionV1:
        """Build a canonical definition directly from a domain IndicatorRequirement."""

        kind, params, outputs, display_role = _requirement_metadata(requirement)
        return cls(
            key=indicator_requirement_key(requirement),
            kind=kind,
            parameters=params,
            outputs=outputs,
            timeframe_minutes=timeframe_minutes,
            display_role=display_role,
            diagnostic_only=diagnostic_only,
            calculation_version=calculation_version,
        )

    def to_mapping(self) -> dict[str, Any]:
        """Serialize into a deterministic JSON-safe dictionary."""

        return {
            "key": self.key,
            "kind": self.kind.value,
            "parameters": dict(self.parameters),
            "outputs": list(self.outputs),
            "timeframe_minutes": self.timeframe_minutes,
            "display_role": self.display_role.value,
            "diagnostic_only": self.diagnostic_only,
            "calculation_version": self.calculation_version,
        }

    @classmethod
    def from_mapping(cls, payload: Mapping[str, Any]) -> IndicatorDefinitionV1:
        """Deserialize strictly from a mapping, rejecting unknown or mismatched fields."""

        expected_fields = {
            "key",
            "kind",
            "parameters",
            "outputs",
            "timeframe_minutes",
            "display_role",
            "diagnostic_only",
            "calculation_version",
        }
        if not isinstance(payload, Mapping) or set(payload.keys()) != expected_fields:
            raise ValueError("IndicatorDefinitionV1 payload keys do not match schema")
        raw_params = payload["parameters"]
        if not isinstance(raw_params, Mapping):
            raise TypeError("IndicatorDefinitionV1 parameters must be a mapping")
        params = tuple(sorted((str(k), v) for k, v in raw_params.items()))
        raw_outputs = payload["outputs"]
        if not isinstance(raw_outputs, (list, tuple)) or not all(
            type(item) is str for item in raw_outputs
        ):
            raise TypeError("IndicatorDefinitionV1 outputs must be a sequence of strings")
        try:
            kind = IndicatorKind(payload["kind"])
            display_role = IndicatorDisplayRole(payload["display_role"])
        except ValueError as exc:
            raise ValueError("Invalid IndicatorDefinitionV1 enum value") from exc
        return cls(
            key=payload["key"],
            kind=kind,
            parameters=params,
            outputs=tuple(raw_outputs),
            timeframe_minutes=payload["timeframe_minutes"],
            display_role=display_role,
            diagnostic_only=payload["diagnostic_only"],
            calculation_version=payload["calculation_version"],
        )


def indicator_definitions_for_requirements(
    requirements: IndicatorRequirements,
    *,
    timeframe_minutes: int,
    calculation_version: str,
    diagnostic_only_keys: frozenset[str] = frozenset(),
) -> tuple[IndicatorDefinitionV1, ...]:
    """Derive canonical sorted IndicatorDefinitionV1 declarations for a strategy."""

    known_keys = set(requirements.keys)
    unknown = set(diagnostic_only_keys) - known_keys
    if unknown:
        raise ValueError(f"Unknown diagnostic_only indicator keys: {sorted(unknown)}")
    return tuple(
        IndicatorDefinitionV1.from_requirement(
            req,
            timeframe_minutes=timeframe_minutes,
            calculation_version=calculation_version,
            diagnostic_only=indicator_requirement_key(req) in diagnostic_only_keys,
        )
        for req in requirements.items
    )


@dataclass(frozen=True, slots=True)
class IndicatorObservationReadingV1:
    """Exact decimal-string values and readiness for one declared indicator."""

    key: str
    readiness: IndicatorReadiness
    values: tuple[tuple[str, str | None], ...]

    def __post_init__(self) -> None:
        _require_non_empty_str(self.key, "key")
        if not isinstance(self.readiness, IndicatorReadiness):
            raise TypeError("readiness must be an IndicatorReadiness")
        if not self.values:
            raise ValueError("IndicatorObservationReadingV1 requires at least one output")
        output_names = tuple(name for name, _ in self.values)
        if len(output_names) != len(set(output_names)):
            raise ValueError("IndicatorObservationReadingV1 output names must be unique")
        for output_name, raw_val in self.values:
            _require_non_empty_str(output_name, "output name")
            if raw_val is not None:
                _require_canonical_decimal_text(raw_val, f"{self.key}.{output_name}")

        non_null_count = sum(1 for _, val in self.values if val is not None)
        if self.readiness is IndicatorReadiness.READY and non_null_count != len(self.values):
            raise ValueError(f"READY indicator {self.key!r} must not contain null outputs")
        if self.readiness is IndicatorReadiness.WARMUP and non_null_count == len(self.values):
            raise ValueError(f"WARMUP indicator {self.key!r} must have at least one null output")
        if self.readiness is IndicatorReadiness.UNAVAILABLE and non_null_count != 0:
            raise ValueError(f"UNAVAILABLE indicator {self.key!r} must have all null outputs")

    @property
    def value_map(self) -> dict[str, str | None]:
        """Return output name to exact decimal string (or None) mapping."""

        return dict(self.values)

    def to_mapping(self) -> dict[str, Any]:
        """Serialize into a deterministic JSON-safe dictionary."""

        return {
            "key": self.key,
            "readiness": self.readiness.value,
            "values": dict(self.values),
        }

    @classmethod
    def from_mapping(
        cls,
        payload: Mapping[str, Any],
        *,
        definition: IndicatorDefinitionV1,
    ) -> IndicatorObservationReadingV1:
        """Deserialize strictly against its declared IndicatorDefinitionV1."""

        if not isinstance(payload, Mapping) or set(payload.keys()) != {
            "key",
            "readiness",
            "values",
        }:
            raise ValueError("IndicatorObservationReadingV1 payload keys do not match schema")
        if payload["key"] != definition.key:
            raise ValueError(
                f"Reading key {payload['key']!r} does not match definition {definition.key!r}"
            )
        try:
            readiness = IndicatorReadiness(payload["readiness"])
        except ValueError as exc:
            raise ValueError("Invalid IndicatorReadiness value") from exc
        raw_values = payload["values"]
        if not isinstance(raw_values, Mapping) or set(raw_values.keys()) != set(definition.outputs):
            raise ValueError(
                f"Reading outputs for {definition.key!r} must match {definition.outputs!r}"
            )
        ordered = tuple((name, raw_values[name]) for name in definition.outputs)
        return cls(key=definition.key, readiness=readiness, values=ordered)


def _reading_to_observation(
    reading: IndicatorReading,
    definition: IndicatorDefinitionV1,
    *,
    continuity_healthy: bool,
) -> IndicatorObservationReadingV1:
    if not continuity_healthy:
        return IndicatorObservationReadingV1(
            key=definition.key,
            readiness=IndicatorReadiness.UNAVAILABLE,
            values=tuple((name, None) for name in definition.outputs),
        )
    if isinstance(reading.requirement, MacdRequirement):
        raw_tuple: tuple[tuple[str, Decimal | None], ...] = (
            ("line", reading.value),
            ("signal", reading.signal),
            ("histogram", reading.histogram),
        )
    else:
        raw_tuple = (("value", reading.value),)
    encoded = tuple(
        (name, None if val is None else canonical_decimal(val)) for name, val in raw_tuple
    )
    readiness = IndicatorReadiness.READY if reading.ready else IndicatorReadiness.WARMUP
    return IndicatorObservationReadingV1(
        key=definition.key,
        readiness=readiness,
        values=encoded,
    )


@dataclass(frozen=True, slots=True)
class StrategyEvidenceBindingV1:
    """Trusted strategy identity, config hash, and indicator definitions (REV03)."""

    strategy_id: str
    strategy_version: str
    strategy_config_hash: str
    definitions: tuple[IndicatorDefinitionV1, ...]

    def __post_init__(self) -> None:
        _require_non_empty_str(self.strategy_id, "strategy_id")
        _require_non_empty_str(self.strategy_version, "strategy_version")
        if type(self.strategy_config_hash) is not str or not _SHA256_HEX_RE.fullmatch(
            self.strategy_config_hash
        ):
            raise ValueError("strategy_config_hash must be a 64-char lowercase hex SHA-256")
        if not self.definitions:
            raise ValueError("definitions must not be empty")
        keys = tuple(item.key for item in self.definitions)
        if len(keys) != len(set(keys)) or keys != tuple(sorted(keys)):
            raise ValueError("definitions must have unique sorted keys")
        timeframes = {item.timeframe_minutes for item in self.definitions}
        if len(timeframes) != 1:
            raise ValueError("All definitions in a binding must share timeframe_minutes")
        calc_versions = {item.calculation_version for item in self.definitions}
        if len(calc_versions) != 1:
            raise ValueError("All definitions in a binding must share calculation_version")

    @property
    def timeframe_minutes(self) -> int:
        return self.definitions[0].timeframe_minutes

    @property
    def calculation_version(self) -> str:
        return self.definitions[0].calculation_version

    @classmethod
    def for_strategy(
        cls,
        *,
        strategy: StrategyIdentity,
        strategy_config_hash: str,
        requirements: IndicatorRequirements,
        timeframe_minutes: int,
        calculation_version: str,
        diagnostic_only_keys: frozenset[str] = frozenset(),
    ) -> StrategyEvidenceBindingV1:
        """Build a trusted binding from strategy identity, config hash, and requirements."""

        if not isinstance(strategy, StrategyIdentity):
            raise TypeError("strategy must be a StrategyIdentity")
        definitions = indicator_definitions_for_requirements(
            requirements,
            timeframe_minutes=timeframe_minutes,
            calculation_version=calculation_version,
            diagnostic_only_keys=diagnostic_only_keys,
        )
        return cls(
            strategy_id=strategy.strategy_id,
            strategy_version=strategy.strategy_version,
            strategy_config_hash=strategy_config_hash,
            definitions=definitions,
        )


@dataclass(frozen=True, slots=True)
class IndicatorObservationV1:
    """Completed-candle indicator observation set bound to strategy & provenance."""

    schema_version: str
    strategy_id: str
    strategy_version: str
    strategy_config_hash: str
    calculation_version: str
    timeframe_minutes: int
    instrument_id: InstrumentId
    interval: CandleInterval
    provenance: EvidenceProvenance
    readings: tuple[IndicatorObservationReadingV1, ...]

    def __post_init__(self) -> None:
        if self.schema_version != STRATEGY_EVIDENCE_SCHEMA:
            raise ValueError(f"Unsupported schema_version: {self.schema_version!r}")
        _require_non_empty_str(self.strategy_id, "strategy_id")
        _require_non_empty_str(self.strategy_version, "strategy_version")
        if type(self.strategy_config_hash) is not str or not _SHA256_HEX_RE.fullmatch(
            self.strategy_config_hash
        ):
            raise ValueError("strategy_config_hash must be a 64-char lowercase hex SHA-256")
        _require_non_empty_str(self.calculation_version, "calculation_version")
        _require_positive_int(self.timeframe_minutes, "timeframe_minutes")
        if not isinstance(self.instrument_id, InstrumentId):
            raise TypeError("instrument_id must be an InstrumentId")
        if not isinstance(self.interval, CandleInterval):
            raise TypeError("interval must be a CandleInterval")
        _require_canonical_utc_minute(self.interval.start, "interval.start")
        _require_canonical_utc_minute(self.interval.end, "interval.end")
        if self.interval.end - self.interval.start != timedelta(minutes=self.timeframe_minutes):
            raise ValueError(
                "interval duration must match declared timeframe_minutes"
            )
        if not isinstance(self.provenance, EvidenceProvenance):
            raise TypeError("provenance must be an EvidenceProvenance")
        if not self.readings:
            raise ValueError("IndicatorObservationV1 requires at least one reading")
        keys = tuple(item.key for item in self.readings)
        if keys != tuple(sorted(keys)) or len(keys) != len(set(keys)):
            raise ValueError("IndicatorObservationV1 readings must have unique sorted keys")

    def validate_against_binding(
        self,
        binding: StrategyEvidenceBindingV1,
    ) -> None:
        """Fail closed unless identity, config hash, version, timeframe, and readings match."""

        if not isinstance(binding, StrategyEvidenceBindingV1):
            raise TypeError("binding must be a StrategyEvidenceBindingV1")
        if self.strategy_id != binding.strategy_id:
            raise ValueError(
                f"strategy_id {self.strategy_id!r} does not match expected {binding.strategy_id!r}"
            )
        if self.strategy_version != binding.strategy_version:
            raise ValueError(
                f"strategy_version {self.strategy_version!r} does not match "
                f"expected {binding.strategy_version!r}"
            )
        if self.strategy_config_hash != binding.strategy_config_hash:
            raise ValueError("strategy_config_hash does not match expected strategy configuration")
        def_by_key = {item.key: item for item in binding.definitions}
        expected_keys = tuple(sorted(def_by_key))
        actual_keys = tuple(item.key for item in self.readings)
        if actual_keys != expected_keys:
            raise ValueError(
                f"Observation keys {actual_keys!r} do not match declared {expected_keys!r}"
            )
        if self.timeframe_minutes != binding.timeframe_minutes:
            raise ValueError("Observation timeframe_minutes does not match binding")
        if self.calculation_version != binding.calculation_version:
            raise ValueError("Observation calculation_version does not match binding")
        for reading in self.readings:
            definition = def_by_key[reading.key]
            if tuple(name for name, _ in reading.values) != definition.outputs:
                raise ValueError(f"Reading {reading.key!r} outputs mismatch definition")

    @classmethod
    def from_snapshot(
        cls,
        snapshot: IndicatorSnapshot,
        *,
        binding: StrategyEvidenceBindingV1,
        provenance: EvidenceProvenance,
        continuity_healthy: bool,
    ) -> IndicatorObservationV1:
        """Build a canonical observation directly from an IndicatorSnapshot.

        Requires explicit continuity evidence (no silent healthy default) and
        rejects incompatible legacy snapshots whose aggregate ready override is
        False despite all individual readings being populated (REV05).
        """

        if not isinstance(binding, StrategyEvidenceBindingV1):
            raise TypeError("binding must be a StrategyEvidenceBindingV1")
        if type(continuity_healthy) is not bool:
            raise TypeError("continuity_healthy must be an explicit bool")
        if (
            continuity_healthy
            and not snapshot.ready
            and all(item.ready for item in snapshot.readings)
        ):
            raise ValueError(
                "Incompatible legacy IndicatorSnapshot: snapshot.ready is False "
                "despite all individual readings being populated"
            )

        def_by_key = {item.key: item for item in binding.definitions}
        snapshot_keys = tuple(
            indicator_requirement_key(item.requirement) for item in snapshot.readings
        )
        if snapshot_keys != tuple(sorted(def_by_key)):
            raise ValueError("IndicatorSnapshot requirements do not match declared definitions")

        encoded_readings = tuple(
            _reading_to_observation(
                item,
                def_by_key[indicator_requirement_key(item.requirement)],
                continuity_healthy=continuity_healthy,
            )
            for item in snapshot.readings
        )
        observation = cls(
            schema_version=STRATEGY_EVIDENCE_SCHEMA,
            strategy_id=binding.strategy_id,
            strategy_version=binding.strategy_version,
            strategy_config_hash=binding.strategy_config_hash,
            calculation_version=snapshot.calculation_version,
            timeframe_minutes=binding.timeframe_minutes,
            instrument_id=snapshot.instrument_id,
            interval=snapshot.interval,
            provenance=provenance,
            readings=encoded_readings,
        )
        observation.validate_against_binding(binding)
        return observation

    def to_mapping(self) -> dict[str, Any]:
        """Serialize into a deterministic JSON-safe dictionary."""

        return {
            "schema_version": self.schema_version,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "strategy_config_hash": self.strategy_config_hash,
            "calculation_version": self.calculation_version,
            "timeframe_minutes": self.timeframe_minutes,
            "instrument_id": str(self.instrument_id),
            "interval_start": self.interval.start.isoformat(),
            "interval_end": self.interval.end.isoformat(),
            "provenance": self.provenance.value,
            "readings": [item.to_mapping() for item in self.readings],
        }

    @classmethod
    def from_mapping(
        cls,
        payload: Mapping[str, Any],
        *,
        binding: StrategyEvidenceBindingV1,
    ) -> IndicatorObservationV1:
        """Deserialize strictly from a mapping and fail closed against a trusted binding."""

        if not isinstance(binding, StrategyEvidenceBindingV1):
            raise TypeError("binding must be a StrategyEvidenceBindingV1")
        expected_fields = {
            "schema_version",
            "strategy_id",
            "strategy_version",
            "strategy_config_hash",
            "calculation_version",
            "timeframe_minutes",
            "instrument_id",
            "interval_start",
            "interval_end",
            "provenance",
            "readings",
        }
        if not isinstance(payload, Mapping) or set(payload.keys()) != expected_fields:
            raise ValueError("IndicatorObservationV1 payload keys do not match schema")
        def_by_key = {item.key: item for item in binding.definitions}
        raw_readings = payload["readings"]
        if not isinstance(raw_readings, (list, tuple)):
            raise TypeError("IndicatorObservationV1 readings must be a sequence")
        parsed_readings: list[IndicatorObservationReadingV1] = []
        for entry in raw_readings:
            if not isinstance(entry, Mapping) or "key" not in entry:
                raise ValueError("Invalid reading entry in IndicatorObservationV1")
            key = entry["key"]
            if key not in def_by_key:
                raise ValueError(f"Unknown indicator key in observation: {key!r}")
            parsed_readings.append(
                IndicatorObservationReadingV1.from_mapping(entry, definition=def_by_key[key])
            )
        try:
            provenance = EvidenceProvenance(payload["provenance"])
        except ValueError as exc:
            raise ValueError("Invalid EvidenceProvenance value") from exc

        start = _parse_canonical_utc_minute(payload["interval_start"], "interval_start")
        end = _parse_canonical_utc_minute(payload["interval_end"], "interval_end")
        observation = cls(
            schema_version=payload["schema_version"],
            strategy_id=payload["strategy_id"],
            strategy_version=payload["strategy_version"],
            strategy_config_hash=payload["strategy_config_hash"],
            calculation_version=payload["calculation_version"],
            timeframe_minutes=payload["timeframe_minutes"],
            instrument_id=InstrumentId(
                _require_non_empty_str(payload["instrument_id"], "instrument_id")
            ),
            interval=CandleInterval(start, end),
            provenance=provenance,
            readings=tuple(parsed_readings),
        )
        observation.validate_against_binding(binding)
        return observation
