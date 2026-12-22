"""Explicit selected-decision allowlist; never publish raw saved dictionaries."""

from datetime import timedelta
from decimal import Decimal
from typing import Any

from signalforge.explorer.contracts import AdapterUnavailable, AuthenticView, Candle, minute
from signalforge.explorer.inspection_scope import ProjectionSelection
from signalforge.explorer.scope import ApprovedScope, LaneKey, utc


def _rows(saved: dict[str, object], key: str) -> list[dict[str, Any]]:
    values = saved[key]
    if not isinstance(values, list) or any(not isinstance(v, dict) for v in values):
        raise AdapterUnavailable()
    return values


def _economics(row: dict[str, Any], key: str, fields: set[str]) -> dict[str, object]:
    if key not in fields:
        return {"status": "WITHHELD", "reason_code": "NOT_APPROVED"}
    amount = row[key]
    if amount is None:
        return {"status": "UNAVAILABLE", "reason_code": "NOT_PERSISTED"}
    if not isinstance(amount, Decimal) or not amount.is_finite():
        raise AdapterUnavailable()
    return {"status": "SAVED", "value": format(amount, "f")}


def decision_fields(
    lanes: dict[LaneKey, dict[str, object]],
    causes: dict[LaneKey, tuple[str, str | None]],
    candles: list[Candle], scope: ApprovedScope | ProjectionSelection,
) -> dict[str, Any]:
    """Build allowlisted fields after causal admission, before context validation."""
    end = minute(scope.selected_decision_end)
    start = end - timedelta(minutes=5)
    display: dict[str, dict[str, object]] = {"REFERENCE_RAW": {}, "ADVERSE_RAW": {}}
    absent = {"status": "UNAVAILABLE", "reason_code": "NOT_PERSISTED"}
    if set(lanes) != set(causes):
        raise AdapterUnavailable()
    for permission in scope.disclosure.lanes:
        key = (permission.policy, permission.profile)
        fields: set[str] = set(permission.fields)
        if not {"membership", "state", "reason"} <= fields:
            raise AdapterUnavailable()
        membership, opportunity = causes[key]
        saved = lanes[key]
        if membership == "BLOCKED":
            if "blocking_state" not in fields:
                raise AdapterUnavailable()
            matches = [
                row for row in _rows(saved, "blocked_decisions")
                if row["interval_end"] == scope.selected_decision_end
                and row["blocking_opportunity_id"] == opportunity
            ]
            if len(matches) != 1 or utc(matches[0]["interval_start"]) != start:
                raise AdapterUnavailable()
            projected: dict[str, object] = {
                "membership": "BLOCKED", "state": "BLOCKED",
                "reason": "ACTIVE_SETUP_BLOCKED",
                "blocking_state": matches[0]["blocking_state"],
            }
        elif membership == "CREATED":
            matches = [
                row for row in _rows(saved, "outcomes")
                if row["opportunity_id"] == opportunity
                and row["signal_interval_end"] == scope.selected_decision_end
            ]
            if len(matches) != 1:
                raise AdapterUnavailable()
            row = matches[0]
            if (utc(row["signal_interval_start"]) != start
                    or row["state"] not in ("CLOSED", "EXPIRED")
                    or not {"terminal_event_bucket", "valid_until_boundary",
                            "strategy_cutoff_boundary"} <= fields):
                raise AdapterUnavailable()
            # The wire validator enforces contained bucket chronology, including
            # selected CLOSED outcomes that eventually finish beyond the split.
            minute(row["terminal_event_bucket"])
            if row["state"] == "CLOSED":
                if not {"entry_bucket", "exit_bucket"} <= fields:
                    raise AdapterUnavailable()
                minute(row["entry_bucket"])
                minute(row["exit_bucket"])
            projected = {
                "membership": "CREATED", "state": row["state"], "reason": row["reason"],
                "terminal_event_bucket": row["terminal_event_bucket"],
                "valid_until_boundary": row["valid_until_boundary"],
                "strategy_cutoff_boundary": row["strategy_cutoff_boundary"],
                "entry_bucket": row["entry_bucket"], "exit_bucket": row["exit_bucket"],
            }
            # Post-fill target/economics cannot exist on an unfilled setup,
            # even when the corresponding field is not approved for disclosure.
            no_fill_fields = ("entry_price", "modeled_target_price", "exit_price", "r")
            if row["state"] == "EXPIRED" and any(row[f] is not None for f in no_fill_fields):
                raise AdapterUnavailable()
            for field in ("entry_price", "modeled_stop_price", "modeled_target_price",
                          "exit_price", "r"):
                if row["state"] == "EXPIRED" and field in fields and field in no_fill_fields:
                    projected[field] = {"status": "NOT_APPLICABLE", "reason_code": "NO_FILL"}
                else:
                    projected[field] = _economics(row, field, fields)
        else:
            raise AdapterUnavailable()
        display[permission.profile][permission.policy] = projected
    return {
        "schema": "signalforge-explorer-authentic-is-v1",
        "provenance": "AUTHENTIC_SAVED_IS",
        "view_id": "APPROVED_SINGLE_DECISION",
        "certainty": "SCENARIO_CONDITIONED", "execution_valid": False, "window": "IS",
        "decision": {
            "signal_interval_start": start.isoformat(), "signal_interval_end": end.isoformat(),
            "raw_trigger": absent, "signal_stop": absent, "indicators": absent,
            "exact_trace": {"status": "UNAVAILABLE", "reason_code": "UNSUPPORTED"},
        },
        "units": {
            "price_unit": scope.candle_binding.price_unit,
            "price_basis": "RAW_TRADED_SOURCE",
            "volume_unit": (scope.candle_binding.volume_unit
                            if scope.disclosure.allow_context_volume else "UNAVAILABLE"),
        },
        "candles": candles, "lanes": display,
    }


def project_approved_decision(
    lanes: dict[LaneKey, dict[str, object]],
    causes: dict[LaneKey, tuple[str, str | None]],
    candles: list[Candle], scope: ApprovedScope | ProjectionSelection,
) -> AuthenticView:
    """Select only after full causal admission; preserve representative validation."""
    return AuthenticView.model_validate(decision_fields(lanes, causes, candles, scope))
