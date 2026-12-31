"""Fail-closed SF-491 persistence and verification for SF-308 V3 IS economics."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.scope import LANES
from signalforge.persistence.research_models import (
    economics_lanes,
    economics_reports,
    qualifications,
    studies,
)
from signalforge.persistence.research_provenance import parse_provenance

ECONOMICS_SCHEMA = "sf-research-economics-v1"
V3_REPORT_SCHEMA = "sf308-private-owner-is-gross-r-v3"
IS_START_ISO = "2025-10-31T00:00:00Z"
IS_END_ISO = "2026-07-01T00:00:00Z"

ABSENT_V3_FIELDS: tuple[str, ...] = (
    "exclusion_fraction",
    "expected_5m_decisions",
    "observed_5m_decisions",
)
ABSENT_FROM_V3_MARKER: dict[str, str] = {
    "status": "UNAVAILABLE",
    "reason_code": "ABSENT_FROM_V3_REPORT",
}
PER_TRADE_R_WITHHELD: dict[str, str] = {
    "status": "WITHHELD",
    "reason_code": "NOT_APPROVED",
}

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_DECIMAL_TEXT_RE = re.compile(r"^[+-]?[0-9]+(?:\.[0-9]+)?$")
_DECIMAL_SCI_RE = re.compile(r"^[+-]?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?$")
_EXPECTED_LANE_KEYS: dict[tuple[str, str], str] = {
    (policy, profile): f"science-{policy.lower()}-{profile.lower()}"
    for policy, profile in sorted(LANES)
}
_CUTOFF_LIFECYCLE_KEYS = frozenset(
    {"CLOSED", "EXPIRED", "REJECTED", "right_censored_open", "right_censored_armed"}
)
VALID_FOUR_SET_CLASSIFICATIONS = frozenset({"POSITIVE", "NEGATIVE", "INCONCLUSIVE"})
PERMITTED_ECONOMIC_BASIS = "GROSS_MODELED_PRICE_DISTANCE_R_NOT_NET_OR_EXECUTABLE"
_DRAWDOWN_KEYS = frozenset({"value", "basis", "reason"})
_DRAWDOWN_BASIS = "MODELED_CLOSE_BUCKET_ORDER"
_DRAWDOWN_REASONS = frozenset({None, "EMPTY_COHORT"})
_EXIT_REASON_KEYS = frozenset({"STOP", "TARGET"})
_FREQ_UNIT = "CLOSED_CONTAINED_PER_1000_EXPECTED_5M_DECISIONS"


def _canonical_json(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, val in pairs:
        if key in out:
            raise ValueError(f"Duplicate JSON key: {key!r}")
        out[key] = val
    return out


def _reject_floats(value: Any, path: str = "root") -> None:
    if isinstance(value, float):
        raise ValueError(f"Binary float forbidden at {path}")
    if isinstance(value, Mapping):
        for k, v in value.items():
            _reject_floats(v, f"{path}.{k}")
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            _reject_floats(item, f"{path}[{idx}]")


def _require_hex64(value: object, name: str) -> str:
    if type(value) is not str or not _HEX64_RE.fullmatch(value):
        raise ValueError(f"{name} must be a 64-char lowercase hex SHA-256")
    return value


def _require_non_empty_str(value: object, name: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _require_non_neg_int(value: object, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _require_decimal_text(value: object, name: str) -> str:
    """Validate fixed-point decimal text matching the DB column CHECK constraint."""
    if type(value) is not str or not _DECIMAL_TEXT_RE.fullmatch(value):
        raise ValueError(f"{name} must be an exact finite fixed-point decimal string")
    try:
        parsed = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"{name} is not a valid decimal") from exc
    if not parsed.is_finite():
        raise ValueError(f"{name} must be finite")
    return value


def _require_finite_decimal_str(value: object, name: str) -> tuple[str, Decimal]:
    """Validate exact str(Decimal) text (including scientific notation) without normalizing."""
    if type(value) is not str or not _DECIMAL_SCI_RE.fullmatch(value):
        raise ValueError(f"{name} must be an exact finite decimal string")
    try:
        parsed = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"{name} is not a valid decimal") from exc
    if not parsed.is_finite():
        raise ValueError(f"{name} must be finite")
    return value, parsed


def _validate_scalar_metric(
    value: object,
    name: str,
    *,
    allowed_undefined_reasons: frozenset[str],
    require_value_none_on_undefined: bool = True,
    min_value: Decimal | None = None,
    max_value: Decimal | None = None,
    required_unit: str | None = None,
) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a JSON object")
    _reject_floats(value, name)
    status = value.get("status")
    if status == "DEFINED":
        expected_keys = (
            {"status", "value"} if required_unit is None else {"status", "value", "unit"}
        )
        if set(value.keys()) != expected_keys:
            raise ValueError(f"{name} DEFINED keys must equal {sorted(expected_keys)}")
        raw_val, parsed = _require_finite_decimal_str(value.get("value"), f"{name}.value")
        if min_value is not None and parsed < min_value:
            raise ValueError(f"{name}.value must be >= {min_value}")
        if max_value is not None and parsed > max_value:
            raise ValueError(f"{name}.value must be <= {max_value}")
        if required_unit is not None and value.get("unit") != required_unit:
            raise ValueError(f"{name}.unit must be {required_unit!r}")
        out: dict[str, Any] = {"status": "DEFINED", "value": raw_val}
        if required_unit is not None:
            out["unit"] = required_unit
        return out
    if status == "UNDEFINED":
        expected_keys = (
            {"status", "reason", "value"}
            if require_value_none_on_undefined
            else {"status", "reason"}
        )
        if set(value.keys()) != expected_keys:
            raise ValueError(f"{name} UNDEFINED keys must equal {sorted(expected_keys)}")
        reason = value.get("reason")
        if type(reason) is not str or reason not in allowed_undefined_reasons:
            raise ValueError(
                f"{name}.reason must be one of {sorted(allowed_undefined_reasons)}"
            )
        if require_value_none_on_undefined and value.get("value") is not None:
            raise ValueError(f"{name}.value must be None when UNDEFINED")
        out_undef: dict[str, Any] = {"status": "UNDEFINED", "reason": reason}
        if require_value_none_on_undefined:
            out_undef["value"] = None
        return out_undef
    raise ValueError(f"{name}.status must be DEFINED or UNDEFINED")


def _validate_holding_duration(
    value: object,
    lane_key: str,
    *,
    qualified_q: int,
) -> dict[str, Any]:
    name = f"{lane_key}.holding_duration_1m_buckets"
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a JSON object")
    _reject_floats(value, name)
    status = value.get("status")
    if status == "UNDEFINED":
        if set(value.keys()) != {"status", "reason"} or value.get("reason") != "NO_CLOSED_TRADES":
            raise ValueError(
                f"{name} UNDEFINED must have exact keys status/reason=NO_CLOSED_TRADES"
            )
        if qualified_q != 0:
            raise ValueError(f"{name} cannot be UNDEFINED when qualified_is_closed_q > 0")
        return {"status": "UNDEFINED", "reason": "NO_CLOSED_TRADES"}
    if status == "DEFINED":
        expected = {"status", "minimum_1m_buckets", "maximum_1m_buckets", "average_1m_buckets"}
        if set(value.keys()) != expected:
            raise ValueError(f"{name} DEFINED keys must equal {sorted(expected)}")
        if qualified_q == 0:
            raise ValueError(f"{name} cannot be DEFINED when qualified_is_closed_q == 0")
        min_b = value.get("minimum_1m_buckets")
        max_b = value.get("maximum_1m_buckets")
        if type(min_b) is not int or min_b <= 0 or type(max_b) is not int or max_b < min_b:
            raise ValueError(f"{name} min/max buckets must be positive integers with min <= max")
        avg_raw, avg_dec = _require_finite_decimal_str(
            value.get("average_1m_buckets"), f"{name}.average_1m_buckets"
        )
        if not (Decimal(min_b) <= avg_dec <= Decimal(max_b)):
            raise ValueError(f"{name}.average_1m_buckets must lie within [min, max]")
        return {
            "status": "DEFINED",
            "minimum_1m_buckets": min_b,
            "maximum_1m_buckets": max_b,
            "average_1m_buckets": avg_raw,
        }
    raise ValueError(f"{name}.status must be DEFINED or UNDEFINED")


def _validate_cutoff_lifecycle(
    value: object,
    lane_key: str,
    *,
    created_a: int,
    qualified_q: int,
) -> dict[str, int]:
    if not isinstance(value, dict):
        raise ValueError(f"{lane_key}.cutoff_lifecycle must be a JSON object")
    if set(value.keys()) != _CUTOFF_LIFECYCLE_KEYS:
        raise ValueError(
            f"{lane_key}.cutoff_lifecycle keys must equal {sorted(_CUTOFF_LIFECYCLE_KEYS)}"
        )
    out: dict[str, int] = {}
    for k, v in value.items():
        _require_non_empty_str(k, f"{lane_key}.cutoff_lifecycle key")
        out[k] = _require_non_neg_int(v, f"{lane_key}.cutoff_lifecycle.{k}")
    if out["CLOSED"] != qualified_q or sum(out.values()) != created_a:
        raise ValueError(f"{lane_key}.cutoff_lifecycle counts inconsistent with cohort A/Q")
    return out


def _validate_drawdown_dict(
    value: object,
    lane_key: str,
    *,
    qualified_q: int,
) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value.keys()) != _DRAWDOWN_KEYS:
        raise ValueError(
            f"{lane_key}.maximum_cumulative_r_drawdown must contain exact keys "
            f"{sorted(_DRAWDOWN_KEYS)}"
        )
    _reject_floats(value, f"{lane_key}.maximum_cumulative_r_drawdown")
    raw_val, parsed = _require_finite_decimal_str(
        value.get("value"), f"{lane_key}.maximum_cumulative_r_drawdown.value"
    )
    if parsed < 0:
        raise ValueError(f"{lane_key}.maximum_cumulative_r_drawdown.value must be non-negative")
    if value.get("basis") != _DRAWDOWN_BASIS:
        raise ValueError(
            f"{lane_key}.maximum_cumulative_r_drawdown.basis must be {_DRAWDOWN_BASIS!r}"
        )
    reason = value.get("reason")
    if reason is not None and type(reason) is not str:
        raise ValueError(
            f"{lane_key}.maximum_cumulative_r_drawdown.reason must be None or 'EMPTY_COHORT'"
        )
    if reason not in _DRAWDOWN_REASONS:
        raise ValueError(
            f"{lane_key}.maximum_cumulative_r_drawdown.reason must be None or 'EMPTY_COHORT'"
        )
    if qualified_q == 0:
        if reason != "EMPTY_COHORT" or parsed != 0:
            raise ValueError(
                f"{lane_key}.maximum_cumulative_r_drawdown must be zero with EMPTY_COHORT when Q=0"
            )
    elif reason is not None:
        raise ValueError(
            f"{lane_key}.maximum_cumulative_r_drawdown.reason must be None when Q > 0"
        )
    return {
        "value": raw_val,
        "basis": _DRAWDOWN_BASIS,
        "reason": reason,
    }


def _validate_exit_reason_counts(
    value: object,
    lane_key: str,
    *,
    qualified_q: int,
) -> dict[str, int]:
    if not isinstance(value, dict):
        raise ValueError(f"{lane_key}.modeled_exit_reason_counts must be a JSON object")
    out: dict[str, int] = {}
    for k, v in value.items():
        if type(k) is not str or k not in _EXIT_REASON_KEYS:
            raise ValueError(
                f"{lane_key}.modeled_exit_reason_counts keys must be subset of "
                f"{sorted(_EXIT_REASON_KEYS)}"
            )
        out[k] = _require_non_neg_int(v, f"{lane_key}.modeled_exit_reason_counts.{k}")
    if sum(out.values()) != qualified_q:
        raise ValueError(
            f"{lane_key}.modeled_exit_reason_counts sum must equal qualified_is_closed_q"
        )
    return out


def _validate_assumption_sensitivity(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("assumption_sensitivity must be a JSON object")
    _reject_floats(value, "assumption_sensitivity")
    if set(value.keys()) != {
        "basis",
        "path_ohlc_minus_olhc_by_profile",
        "raw_reference_minus_adverse_by_path",
    }:
        raise ValueError("assumption_sensitivity keys mismatch")
    if value.get("basis") != "INDEPENDENT_NON_POOLED_RESULTS":
        raise ValueError("assumption_sensitivity.basis must be INDEPENDENT_NON_POOLED_RESULTS")
    by_profile = value.get("path_ohlc_minus_olhc_by_profile")
    by_path = value.get("raw_reference_minus_adverse_by_path")
    if not isinstance(by_profile, dict) or set(by_profile.keys()) != {
        "REFERENCE_RAW",
        "ADVERSE_RAW",
    }:
        raise ValueError("assumption_sensitivity.path_ohlc_minus_olhc_by_profile keys mismatch")
    if not isinstance(by_path, dict) or set(by_path.keys()) != {
        "BTC_OHLC_PATH_V1",
        "BTC_OLHC_PATH_V1",
    }:
        raise ValueError("assumption_sensitivity.raw_reference_minus_adverse_by_path keys mismatch")
    validated_profile = {
        k: _validate_scalar_metric(
            entry,
            f"assumption_sensitivity.by_profile.{k}",
            allowed_undefined_reasons=frozenset({"CONSTITUENT_UNDEFINED"}),
            require_value_none_on_undefined=False,
        )
        for k, entry in by_profile.items()
    }
    validated_path = {
        k: _validate_scalar_metric(
            entry,
            f"assumption_sensitivity.by_path.{k}",
            allowed_undefined_reasons=frozenset({"CONSTITUENT_UNDEFINED"}),
            require_value_none_on_undefined=False,
        )
        for k, entry in by_path.items()
    }
    return {
        "basis": "INDEPENDENT_NON_POOLED_RESULTS",
        "path_ohlc_minus_olhc_by_profile": validated_profile,
        "raw_reference_minus_adverse_by_path": validated_path,
    }


@dataclass(frozen=True, slots=True)
class ValidatedEconomicsLane:
    """Validated per-lane SF-308 V3 aggregate economics record (14 present fields)."""

    policy: str
    profile: str
    lane_key: str
    actionable_d: int
    created_a: int
    blocked_b: int
    qualified_is_closed_q: int
    excluded_unresolved_x: int
    gross_modeled_r_total_text: str
    gross_modeled_r_mean_per_q: dict[str, Any]
    win_rate: dict[str, Any]
    profit_factor_r: dict[str, Any]
    frequency_per_1000_expected_5m_decisions: dict[str, Any]
    holding_duration_1m_buckets: dict[str, Any]
    cutoff_lifecycle: dict[str, int]
    maximum_cumulative_r_drawdown: dict[str, Any]
    modeled_exit_reason_counts: dict[str, int]
    lane_sha256: str

    def canonical_payload(self) -> dict[str, Any]:
        return {
            "policy": self.policy,
            "profile": self.profile,
            "lane_key": self.lane_key,
            "actionable_d": self.actionable_d,
            "created_a": self.created_a,
            "blocked_b": self.blocked_b,
            "qualified_is_closed_q": self.qualified_is_closed_q,
            "excluded_unresolved_x": self.excluded_unresolved_x,
            "gross_modeled_r_total": self.gross_modeled_r_total_text,
            "gross_modeled_r_mean_per_q": self.gross_modeled_r_mean_per_q,
            "win_rate": self.win_rate,
            "profit_factor_r": self.profit_factor_r,
            "frequency_per_1000_expected_5m_decisions": (
                self.frequency_per_1000_expected_5m_decisions
            ),
            "holding_duration_1m_buckets": self.holding_duration_1m_buckets,
            "cutoff_lifecycle": self.cutoff_lifecycle,
            "maximum_cumulative_r_drawdown": self.maximum_cumulative_r_drawdown,
            "modeled_exit_reason_counts": self.modeled_exit_reason_counts,
        }

    def api_payload(self) -> dict[str, Any]:
        return {
            **self.canonical_payload(),
            "exclusion_fraction": dict(ABSENT_FROM_V3_MARKER),
            "expected_5m_decisions": dict(ABSENT_FROM_V3_MARKER),
            "observed_5m_decisions": dict(ABSENT_FROM_V3_MARKER),
        }


@dataclass(frozen=True, slots=True)
class ValidatedEconomicsBundle:
    """Validated report-level + 4-lane SF-308 V3 IS economics bundle."""

    source_study_id: str
    classification: str
    report_schema: str
    report_sha256: str
    receipt_sha256: str
    execution_valid: bool
    t09b_status: str
    certainty: str
    window_scope: str
    oos_status: str
    economic_basis: str
    four_set_classification: str
    assumption_sensitivity: dict[str, Any]
    provenance: dict[str, Any]
    absent_fields: tuple[str, ...]
    lanes: tuple[ValidatedEconomicsLane, ...]
    payload_sha256: str


def _compute_bundle_sha256(
    *,
    classification: str,
    report_schema: str,
    report_sha256: str,
    receipt_sha256: str,
    t09b_status: str,
    economic_basis: str,
    four_set_classification: str,
    assumption_sensitivity: Mapping[str, Any],
    provenance: Mapping[str, Any],
    absent_fields: tuple[str, ...],
    lane_digests: list[tuple[str, str, str]],
) -> str:
    return _sha256_bytes(
        _canonical_json(
            {
                "classification": classification,
                "report_schema": report_schema,
                "report_sha256": report_sha256,
                "receipt_sha256": receipt_sha256,
                "execution_valid": False,
                "t09b_status": t09b_status,
                "certainty": "SCENARIO_CONDITIONED",
                "window_scope": "IS_ONLY",
                "oos_status": "SEALED",
                "economic_basis": economic_basis,
                "four_set_classification": four_set_classification,
                "assumption_sensitivity": assumption_sensitivity,
                "provenance": provenance,
                "absent_fields": list(absent_fields),
                "lanes": sorted(lane_digests),
            }
        )
    )


def parse_v3_economics_bundle(
    report_bytes: bytes,
    *,
    expected_report_sha256: str,
    receipt_sha256: str,
    classification: str,
) -> ValidatedEconomicsBundle:
    """Strictly validate raw V3 IS disclosure bytes before PostgreSQL persistence."""
    expected_hash = _require_hex64(expected_report_sha256, "expected_report_sha256")
    receipt_hash = _require_hex64(receipt_sha256, "receipt_sha256")
    if classification not in ("FICTIONAL", "AUTHENTIC"):
        raise ValueError("classification must be FICTIONAL or AUTHENTIC")
    actual_hash = _sha256_bytes(report_bytes)
    if actual_hash != expected_hash:
        raise ValueError("Report SHA-256 mismatch: bundle bytes failed integrity verification")

    raw = json.loads(report_bytes.decode("utf-8"), object_pairs_hook=_reject_duplicate_keys)
    if not isinstance(raw, dict):
        raise ValueError("V3 report must be a JSON object")
    _reject_floats(raw)

    if raw.get("schema") != V3_REPORT_SCHEMA:
        raise ValueError(f"Unsupported V3 economics schema: {raw.get('schema')!r}")
    source_study_id = _require_non_empty_str(raw.get("study_id"), "study_id")
    if raw.get("oos") != "SEALED":
        raise ValueError("V3 economics report must declare oos == 'SEALED'")
    if raw.get("execution_valid") is not False:
        raise ValueError("V3 economics report must declare execution_valid == False")
    if raw.get("t09b") != "UNPROVEN_NOT_PASS":
        raise ValueError("V3 economics report must declare t09b == 'UNPROVEN_NOT_PASS'")
    if raw.get("certainty") != "SCENARIO_CONDITIONED":
        raise ValueError("V3 economics report must declare certainty == 'SCENARIO_CONDITIONED'")
    if (
        raw.get("is_start_inclusive") != IS_START_ISO
        or raw.get("is_end_exclusive") != IS_END_ISO
    ):
        raise ValueError("V3 economics report IS window bounds mismatch")

    strict_ref = raw.get("strict_reference")
    if not isinstance(strict_ref, dict) or strict_ref.get("scope") != "IS_ONLY":
        raise ValueError("V3 economics report must declare strict_reference.scope == 'IS_ONLY'")

    economic_basis = raw.get("economic_basis")
    if economic_basis != PERMITTED_ECONOMIC_BASIS:
        raise ValueError(f"economic_basis must be {PERMITTED_ECONOMIC_BASIS!r}")
    four_set_classification = raw.get("classification")
    if (
        type(four_set_classification) is not str
        or four_set_classification not in VALID_FOUR_SET_CLASSIFICATIONS
    ):
        raise ValueError(
            "V3 economics report classification must be one of "
            f"{sorted(VALID_FOUR_SET_CLASSIFICATIONS)}"
        )
    assumption_sensitivity = _validate_assumption_sensitivity(raw.get("assumption_sensitivity"))
    provenance = raw.get("provenance")
    if not isinstance(provenance, dict) or not provenance:
        raise ValueError("V3 economics report provenance must be a non-empty JSON object")

    scenario_sets = raw.get("scenario_sets")
    if not isinstance(scenario_sets, dict):
        raise ValueError("V3 economics report scenario_sets must be a JSON object")
    expected_keys = set(_EXPECTED_LANE_KEYS.values())
    if set(scenario_sets.keys()) != expected_keys:
        raise ValueError("V3 economics report scenario_sets must match the 4 canonical lanes")

    validated_lanes: list[ValidatedEconomicsLane] = []
    lane_digests: list[tuple[str, str, str]] = []
    for (policy, profile), lane_key in sorted(_EXPECTED_LANE_KEYS.items()):
        entry = scenario_sets[lane_key]
        if not isinstance(entry, dict):
            raise ValueError(f"Lane {lane_key!r} must be a JSON object")
        if entry.get("policy") != policy or entry.get("profile") != profile:
            raise ValueError(f"Lane {lane_key!r} policy/profile mismatch")
        # Refuse silently fabricated or smuggled absent fields.
        for forbidden in ABSENT_V3_FIELDS:
            if forbidden in entry:
                raise ValueError(
                    f"Unexpected {forbidden!r} in V3 lane {lane_key!r}; "
                    "V3 ingestion must not silently populate absent fields"
                )
        actionable_d = _require_non_neg_int(entry.get("actionable_d"), f"{lane_key}.actionable_d")
        created_a = _require_non_neg_int(entry.get("created_a"), f"{lane_key}.created_a")
        blocked_b = _require_non_neg_int(entry.get("blocked_b"), f"{lane_key}.blocked_b")
        qualified_q = _require_non_neg_int(
            entry.get("qualified_is_closed_q"), f"{lane_key}.qualified_is_closed_q"
        )
        excluded_x = _require_non_neg_int(
            entry.get("excluded_unresolved_x"), f"{lane_key}.excluded_unresolved_x"
        )
        if created_a + blocked_b != actionable_d or created_a != qualified_q + excluded_x:
            raise ValueError(f"Lane {lane_key!r} opportunity count invariant failed")
        r_total_text = _require_decimal_text(
            entry.get("gross_modeled_r_total"), f"{lane_key}.gross_modeled_r_total"
        )
        mean_per_q = _validate_scalar_metric(
            entry.get("gross_modeled_r_mean_per_q"),
            f"{lane_key}.gross_modeled_r_mean_per_q",
            allowed_undefined_reasons=frozenset({"NO_CLOSED_TRADES"}),
        )
        win_rate = _validate_scalar_metric(
            entry.get("win_rate"),
            f"{lane_key}.win_rate",
            allowed_undefined_reasons=frozenset({"NO_CLOSED_TRADES"}),
            min_value=Decimal(0),
            max_value=Decimal(1),
        )
        profit_factor = _validate_scalar_metric(
            entry.get("profit_factor_r"),
            f"{lane_key}.profit_factor_r",
            allowed_undefined_reasons=frozenset({"NO_CLOSED_TRADES", "NO_LOSING_R"}),
            min_value=Decimal(0),
        )
        freq = _validate_scalar_metric(
            entry.get("frequency_per_1000_expected_5m_decisions"),
            f"{lane_key}.frequency_per_1000_expected_5m_decisions",
            allowed_undefined_reasons=frozenset({"NO_MEASURED_DECISIONS"}),
            min_value=Decimal(0),
            required_unit=_FREQ_UNIT,
        )
        holding = _validate_holding_duration(
            entry.get("holding_duration_1m_buckets"),
            lane_key,
            qualified_q=qualified_q,
        )
        cutoff = _validate_cutoff_lifecycle(
            entry.get("cutoff_lifecycle"),
            lane_key,
            created_a=created_a,
            qualified_q=qualified_q,
        )
        drawdown = _validate_drawdown_dict(
            entry.get("maximum_cumulative_r_drawdown"),
            lane_key,
            qualified_q=qualified_q,
        )
        exit_counts = _validate_exit_reason_counts(
            entry.get("modeled_exit_reason_counts"),
            lane_key,
            qualified_q=qualified_q,
        )

        lane_obj = ValidatedEconomicsLane(
            policy=policy,
            profile=profile,
            lane_key=lane_key,
            actionable_d=actionable_d,
            created_a=created_a,
            blocked_b=blocked_b,
            qualified_is_closed_q=qualified_q,
            excluded_unresolved_x=excluded_x,
            gross_modeled_r_total_text=r_total_text,
            gross_modeled_r_mean_per_q=mean_per_q,
            win_rate=win_rate,
            profit_factor_r=profit_factor,
            frequency_per_1000_expected_5m_decisions=freq,
            holding_duration_1m_buckets=holding,
            cutoff_lifecycle=cutoff,
            maximum_cumulative_r_drawdown=drawdown,
            modeled_exit_reason_counts=exit_counts,
            lane_sha256="",
        )
        lane_digest = _sha256_bytes(_canonical_json(lane_obj.canonical_payload()))
        lane_final = ValidatedEconomicsLane(
            policy=lane_obj.policy,
            profile=lane_obj.profile,
            lane_key=lane_obj.lane_key,
            actionable_d=lane_obj.actionable_d,
            created_a=lane_obj.created_a,
            blocked_b=lane_obj.blocked_b,
            qualified_is_closed_q=lane_obj.qualified_is_closed_q,
            excluded_unresolved_x=lane_obj.excluded_unresolved_x,
            gross_modeled_r_total_text=lane_obj.gross_modeled_r_total_text,
            gross_modeled_r_mean_per_q=lane_obj.gross_modeled_r_mean_per_q,
            win_rate=lane_obj.win_rate,
            profit_factor_r=lane_obj.profit_factor_r,
            frequency_per_1000_expected_5m_decisions=(
                lane_obj.frequency_per_1000_expected_5m_decisions
            ),
            holding_duration_1m_buckets=lane_obj.holding_duration_1m_buckets,
            cutoff_lifecycle=lane_obj.cutoff_lifecycle,
            maximum_cumulative_r_drawdown=lane_obj.maximum_cumulative_r_drawdown,
            modeled_exit_reason_counts=lane_obj.modeled_exit_reason_counts,
            lane_sha256=lane_digest,
        )
        validated_lanes.append(lane_final)
        lane_digests.append((policy, profile, lane_digest))

    payload_sha256 = _compute_bundle_sha256(
        classification=classification,
        report_schema=V3_REPORT_SCHEMA,
        report_sha256=actual_hash,
        receipt_sha256=receipt_hash,
        t09b_status="UNPROVEN_NOT_PASS",
        economic_basis=economic_basis,
        four_set_classification=four_set_classification,
        assumption_sensitivity=assumption_sensitivity,
        provenance=provenance,
        absent_fields=ABSENT_V3_FIELDS,
        lane_digests=lane_digests,
    )
    return ValidatedEconomicsBundle(
        source_study_id=source_study_id,
        classification=classification,
        report_schema=V3_REPORT_SCHEMA,
        report_sha256=actual_hash,
        receipt_sha256=receipt_hash,
        execution_valid=False,
        t09b_status="UNPROVEN_NOT_PASS",
        certainty="SCENARIO_CONDITIONED",
        window_scope="IS_ONLY",
        oos_status="SEALED",
        economic_basis=economic_basis,
        four_set_classification=four_set_classification,
        assumption_sensitivity=assumption_sensitivity,
        provenance=provenance,
        absent_fields=ABSENT_V3_FIELDS,
        lanes=tuple(validated_lanes),
        payload_sha256=payload_sha256,
    )


def _verify_bundle_study_binding(
    *,
    study_id: str,
    classification: str,
    raw_provenance: str | None,
    provenance_sha256: str | None,
    bundle: ValidatedEconomicsBundle,
) -> None:
    """Bind source V3 report identity strictly to the destination study (REV-01)."""
    if classification == "FICTIONAL":
        if bundle.source_study_id != study_id:
            raise ValueError(
                "V3 report study_id does not match destination fictional study_id"
            )
        return

    if raw_provenance is None or provenance_sha256 is None:
        raise ValueError("Authentic destination study is missing canonical provenance")
    study_prov = parse_provenance(raw_provenance, provenance_sha256)
    report_prov = bundle.provenance
    strategy = report_prov.get("strategy")
    if (
        not isinstance(strategy, Mapping)
        or strategy.get("id") != study_prov.strategy_id
        or strategy.get("version") != study_prov.strategy_version
        or report_prov.get("source_dataset_sha256") != study_prov.source_content_hash
        or report_prov.get("source_audit_sha256") != study_prov.original_audit_sha256
        or report_prov.get("matrix_sha256") != study_prov.matrix_sha256
        or report_prov.get("execution_revision") != study_prov.producer_revision
    ):
        raise ValueError("V3 report provenance does not match destination authentic study identity")


def import_v3_economics(
    connection: Connection,
    study_id: str,
    bundle: ValidatedEconomicsBundle,
) -> str:
    """Persist a validated V3 economics bundle idempotently, failing closed on conflict."""
    _require_hex64(study_id, "study_id")
    study_row = connection.execute(
        sa.select(
            studies.c.study_id,
            studies.c.classification,
            studies.c.provenance,
            studies.c.provenance_sha256,
            qualifications.c.valid,
        )
        .select_from(
            studies.join(
                qualifications,
                studies.c.qualification_id == qualifications.c.qualification_id,
            )
        )
        .where(studies.c.study_id == study_id)
    ).one_or_none()
    if study_row is None:
        raise ValueError("Target research study does not exist")
    if not study_row.valid:
        raise ValueError("Target research study qualification is not valid")
    if study_row.classification != bundle.classification:
        raise ValueError(
            f"Bundle classification {bundle.classification!r} does not match "
            f"study classification {study_row.classification!r}"
        )
    _verify_bundle_study_binding(
        study_id=study_id,
        classification=study_row.classification,
        raw_provenance=study_row.provenance,
        provenance_sha256=study_row.provenance_sha256,
        bundle=bundle,
    )

    existing = connection.execute(
        sa.select(economics_reports.c.payload_sha256).where(
            economics_reports.c.study_id == study_id
        )
    ).one_or_none()
    if existing is not None:
        existing_lanes = {
            (row.policy, row.profile): row.lane_sha256
            for row in connection.execute(
                sa.select(
                    economics_lanes.c.policy,
                    economics_lanes.c.profile,
                    economics_lanes.c.lane_sha256,
                ).where(economics_lanes.c.study_id == study_id)
            )
        }
        expected_lanes = {(lane.policy, lane.profile): lane.lane_sha256 for lane in bundle.lanes}
        if existing.payload_sha256 == bundle.payload_sha256 and existing_lanes == expected_lanes:
            return bundle.payload_sha256
        raise ValueError("Conflicting V3 economics payload already persisted for study")

    connection.execute(
        sa.insert(economics_reports).values(
            study_id=study_id,
            classification=bundle.classification,
            report_schema=bundle.report_schema,
            report_sha256=bundle.report_sha256,
            receipt_sha256=bundle.receipt_sha256,
            execution_valid=bundle.execution_valid,
            t09b_status=bundle.t09b_status,
            certainty=bundle.certainty,
            window_scope=bundle.window_scope,
            oos_status=bundle.oos_status,
            economic_basis=bundle.economic_basis,
            four_set_classification=bundle.four_set_classification,
            assumption_sensitivity=bundle.assumption_sensitivity,
            provenance=bundle.provenance,
            absent_fields=list(bundle.absent_fields),
            payload_sha256=bundle.payload_sha256,
        )
    )
    connection.execute(
        sa.insert(economics_lanes),
        [
            {
                "study_id": study_id,
                "policy": lane.policy,
                "profile": lane.profile,
                "lane_key": lane.lane_key,
                "actionable_d": lane.actionable_d,
                "created_a": lane.created_a,
                "blocked_b": lane.blocked_b,
                "qualified_is_closed_q": lane.qualified_is_closed_q,
                "excluded_unresolved_x": lane.excluded_unresolved_x,
                "gross_modeled_r_total_text": lane.gross_modeled_r_total_text,
                "gross_modeled_r_mean_per_q": lane.gross_modeled_r_mean_per_q,
                "win_rate": lane.win_rate,
                "profit_factor_r": lane.profit_factor_r,
                "frequency_per_1000_expected_5m_decisions": (
                    lane.frequency_per_1000_expected_5m_decisions
                ),
                "holding_duration_1m_buckets": lane.holding_duration_1m_buckets,
                "cutoff_lifecycle": lane.cutoff_lifecycle,
                "maximum_cumulative_r_drawdown": lane.maximum_cumulative_r_drawdown,
                "modeled_exit_reason_counts": lane.modeled_exit_reason_counts,
                "lane_sha256": lane.lane_sha256,
            }
            for lane in bundle.lanes
        ],
    )
    return bundle.payload_sha256


def import_v3_economics_files(
    engine: Engine,
    *,
    study_id: str,
    report_path: Path,
    receipt_path: Path,
    classification: str = "AUTHENTIC",
) -> str:
    """Verify V3 report & receipt files on disk and import atomically into PostgreSQL."""
    receipt_bytes = receipt_path.read_bytes()
    receipt = json.loads(receipt_bytes.decode("utf-8"), object_pairs_hook=_reject_duplicate_keys)
    if not isinstance(receipt, dict):
        raise ValueError("V3 receipt must be a JSON object")
    expected_report_sha256 = _require_hex64(receipt.get("report_sha256"), "receipt.report_sha256")
    report_bytes = report_path.read_bytes()
    bundle = parse_v3_economics_bundle(
        report_bytes,
        expected_report_sha256=expected_report_sha256,
        receipt_sha256=_sha256_bytes(receipt_bytes),
        classification=classification,
    )
    with engine.begin() as connection:
        return import_v3_economics(connection, study_id, bundle)


def economics_payload_digest(connection: Connection, study_id: str) -> str | None:
    """Return the persisted payload_sha256 for fresh-transaction stability checks."""
    return connection.execute(
        sa.select(economics_reports.c.payload_sha256).where(
            economics_reports.c.study_id == study_id
        )
    ).scalar_one_or_none()


def read_study_economics(
    connection: Connection,
    study_id: str,
    *,
    expected_classification: str,
) -> tuple[dict[str, object], str | None]:
    """Read and cryptographically verify study economics inside a read-only transaction."""
    report_row = connection.execute(
        sa.select(economics_reports).where(economics_reports.c.study_id == study_id)
    ).one_or_none()
    if report_row is None:
        return {"status": "UNAVAILABLE", "reason_code": "NOT_PERSISTED"}, None

    if (
        report_row.classification != expected_classification
        or report_row.report_schema != V3_REPORT_SCHEMA
        or report_row.execution_valid is not False
        or report_row.t09b_status != "UNPROVEN_NOT_PASS"
        or report_row.certainty != "SCENARIO_CONDITIONED"
        or report_row.window_scope != "IS_ONLY"
        or report_row.oos_status != "SEALED"
        or report_row.economic_basis != PERMITTED_ECONOMIC_BASIS
        or type(report_row.four_set_classification) is not str
        or report_row.four_set_classification not in VALID_FOUR_SET_CLASSIFICATIONS
        or tuple(report_row.absent_fields) != ABSENT_V3_FIELDS
    ):
        raise AdapterUnavailable()

    lane_rows = list(
        connection.execute(
            sa.select(economics_lanes)
            .where(economics_lanes.c.study_id == study_id)
            .order_by(economics_lanes.c.policy, economics_lanes.c.profile)
        )
    )
    if len(lane_rows) != len(LANES):
        raise AdapterUnavailable()

    seen_lanes: set[tuple[str, str]] = set()
    lane_digests: list[tuple[str, str, str]] = []
    api_lanes: list[dict[str, Any]] = []
    for row in lane_rows:
        pair = (row.policy, row.profile)
        if pair not in _EXPECTED_LANE_KEYS or row.lane_key != _EXPECTED_LANE_KEYS[pair]:
            raise AdapterUnavailable()
        seen_lanes.add(pair)
        lane_obj = ValidatedEconomicsLane(
            policy=row.policy,
            profile=row.profile,
            lane_key=row.lane_key,
            actionable_d=row.actionable_d,
            created_a=row.created_a,
            blocked_b=row.blocked_b,
            qualified_is_closed_q=row.qualified_is_closed_q,
            excluded_unresolved_x=row.excluded_unresolved_x,
            gross_modeled_r_total_text=row.gross_modeled_r_total_text,
            gross_modeled_r_mean_per_q=row.gross_modeled_r_mean_per_q,
            win_rate=row.win_rate,
            profit_factor_r=row.profit_factor_r,
            frequency_per_1000_expected_5m_decisions=(
                row.frequency_per_1000_expected_5m_decisions
            ),
            holding_duration_1m_buckets=row.holding_duration_1m_buckets,
            cutoff_lifecycle=row.cutoff_lifecycle,
            maximum_cumulative_r_drawdown=row.maximum_cumulative_r_drawdown,
            modeled_exit_reason_counts=row.modeled_exit_reason_counts,
            lane_sha256=row.lane_sha256,
        )
        recomputed_lane = _sha256_bytes(_canonical_json(lane_obj.canonical_payload()))
        if recomputed_lane != row.lane_sha256:
            raise AdapterUnavailable()
        lane_digests.append((row.policy, row.profile, recomputed_lane))
        api_lanes.append(lane_obj.api_payload())

    if seen_lanes != set(LANES):
        raise AdapterUnavailable()

    recomputed_bundle = _compute_bundle_sha256(
        classification=report_row.classification,
        report_schema=report_row.report_schema,
        report_sha256=report_row.report_sha256,
        receipt_sha256=report_row.receipt_sha256,
        t09b_status=report_row.t09b_status,
        economic_basis=report_row.economic_basis,
        four_set_classification=report_row.four_set_classification,
        assumption_sensitivity=report_row.assumption_sensitivity,
        provenance=report_row.provenance,
        absent_fields=ABSENT_V3_FIELDS,
        lane_digests=lane_digests,
    )
    if recomputed_bundle != report_row.payload_sha256:
        raise AdapterUnavailable()

    return {
        "schema": ECONOMICS_SCHEMA,
        "status": "AVAILABLE",
        "execution_valid": False,
        "t09b": report_row.t09b_status,
        "certainty": "SCENARIO_CONDITIONED",
        "window_scope": "IS_ONLY",
        "oos": "SEALED",
        "economic_basis": report_row.economic_basis,
        "per_trade_r": dict(PER_TRADE_R_WITHHELD),
        "absent_fields": {
            field: dict(ABSENT_FROM_V3_MARKER) for field in ABSENT_V3_FIELDS
        },
        "report": {
            "report_schema": report_row.report_schema,
            "report_sha256": report_row.report_sha256,
            "receipt_sha256": report_row.receipt_sha256,
            "classification": report_row.four_set_classification,
            "assumption_sensitivity": report_row.assumption_sensitivity,
            "provenance": report_row.provenance,
        },
        "lanes": api_lanes,
    }, recomputed_bundle
