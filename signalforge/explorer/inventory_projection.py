"""Project a previously admitted four-lane IS cohort into minimal count categories."""

from datetime import timedelta
from typing import Any

from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable
from signalforge.explorer.scope import LANES, LaneKey, utc
from signalforge.research.sf308_science_v2 import cross_lane_decision_causes

# Decision end belongs to the completed IS candle even at the exact split;
# no terminal outcome at that boundary is a contained IS execution.
CATEGORIES = ("BLOCKED", "TARGET", "STOP", "EXPIRED", "CENSORED", "UNSUPPORTED")


def _rows(saved: dict[str, object], name: str) -> list[dict[str, Any]]:
    rows = saved[name]
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise AdapterUnavailable()
    return rows


def _category(row: dict[str, Any], key: str) -> str:
    terminal = utc(row["terminal_event_bucket"])
    end = utc(key)
    if terminal < end:
        raise AdapterUnavailable()
    # Do not inspect eventual OOS lifecycle state, price or reason.
    if terminal >= IS_END:
        return "CENSORED"
    if row["state"] == "CLOSED" and row["reason"] in ("STOP", "TARGET"):
        if (row["entry_bucket"] is None or row["exit_bucket"] is None
                or not end <= utc(row["entry_bucket"]) <= terminal
                or utc(row["exit_bucket"]) != terminal):
            raise AdapterUnavailable()
        return str(row["reason"])
    if row["state"] == "EXPIRED" and row["reason"] in (
        "PRE_ENTRY_INVALIDATION", "VALIDITY_WINDOW_END",
    ):
        if row["entry_bucket"] is not None or row["exit_bucket"] is not None:
            raise AdapterUnavailable()
        return "EXPIRED"
    return "UNSUPPORTED"


def project_inventory(
    lanes: dict[LaneKey, dict[str, object]], oracle: set[str],
) -> tuple[tuple[str, str, str, str], ...]:
    """Return only decision end, path, profile and category, in stable order.

    Requires already authenticated inputs in eventual production integration.
    This pure function is not an authentication or authority mechanism.
    """
    if set(lanes) != set(LANES):
        raise AdapterUnavailable()
    for key in oracle:
        end = utc(key)
        if (not IS_START < end <= IS_END
                or (end - IS_START) % timedelta(minutes=5) != timedelta(0)):
            raise AdapterUnavailable()
    for saved in lanes.values():
        for name, field in (("outcomes", "signal_interval_end"),
                            ("blocked_decisions", "interval_end")):
            if any(row[field] not in oracle for row in _rows(saved, name)):
                raise AdapterUnavailable()
    ledger = cross_lane_decision_causes(lanes, oracle, is_start=IS_START, oos_start=IS_END)
    rows: list[tuple[str, str, str, str]] = []
    for path, profile in sorted(lanes):
        lane = (path, profile)
        by_id = {row["opportunity_id"]: row for row in _rows(lanes[lane], "outcomes")}
        for key in sorted(ledger):
            membership, oid = ledger[key][lane]
            if membership == "BLOCKED":
                category = "BLOCKED"
            elif membership == "CREATED" and oid is not None:
                category = _category(by_id[oid], key)
            else:
                raise AdapterUnavailable()
            rows.append((key, path, profile, category))
    return tuple(sorted(rows))
