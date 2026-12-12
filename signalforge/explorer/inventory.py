"""Count admitted IS decision memberships, not hypothetical actual trades.

Only the private, already authenticated four-lane cohort is an input. This
module never opens files, runs a strategy, or publishes browser evidence.
"""

from collections import Counter
from datetime import timedelta
from typing import Any

from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable
from signalforge.explorer.scope import LANES, LaneKey, utc
from signalforge.research.sf308_science_v2 import cross_lane_decision_causes

CATEGORIES = ("TARGET", "STOP", "EXPIRED", "CENSORED", "UNSUPPORTED")


def _rows(saved: dict[str, object], name: str) -> list[dict[str, Any]]:
    rows = saved[name]
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise AdapterUnavailable()
    return rows


def _category(row: dict[str, Any]) -> str:
    # Inspect the cutoff before terminal state/reason. Future exit knowledge
    # must not distinguish the categories of an IS-created censored setup.
    terminal = utc(row["terminal_event_bucket"])
    if terminal >= IS_END:
        return "CENSORED"
    if row["state"] == "CLOSED" and row["reason"] in ("STOP", "TARGET"):
        if (row["entry_bucket"] is None or row["exit_bucket"] is None
                or not IS_START <= utc(row["entry_bucket"]) <= terminal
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


def decision_inventory(
    lanes: dict[LaneKey, dict[str, object]], oracle: set[str],
) -> dict[str, object]:
    """Return deterministic counts after exact four-way causal reconciliation.

    The oracle must come from authenticated common actionable decisions.
    Lifecycle candidates are not guaranteed chart-eligible: candle context,
    disclosure permissions and per-decision projection remain separate.
    """
    if set(lanes) != set(LANES):
        raise AdapterUnavailable()
    for key in oracle:
        instant = utc(key)
        if (not IS_START < instant <= IS_END
                or (instant - IS_START) % timedelta(minutes=5) != timedelta(0)
                or instant.isoformat() != key):
            raise AdapterUnavailable()
    for saved in lanes.values():
        for name, field in (("outcomes", "signal_interval_end"),
                            ("blocked_decisions", "interval_end")):
            if any(row[field] not in oracle for row in _rows(saved, name)):
                raise AdapterUnavailable()
    ledger = cross_lane_decision_causes(lanes, oracle, is_start=IS_START, oos_start=IS_END)
    candidates = {key for key in oracle if utc(key) < IS_END}
    summaries: list[dict[str, object]] = []
    for path, profile in sorted(lanes):
        lane = (path, profile)
        saved = lanes[lane]
        by_id = {row["opportunity_id"]: row for row in _rows(saved, "outcomes")}
        counts: Counter[str] = Counter()
        for key, causes in ledger.items():
            membership, oid = causes[lane]
            if membership == "BLOCKED":
                counts["BLOCKED"] += 1
                continue
            if membership != "CREATED" or oid is None:
                raise AdapterUnavailable()
            category = _category(by_id[oid])
            counts[category] += 1
            if category not in ("TARGET", "STOP", "EXPIRED"):
                candidates.discard(key)
        created = sum(counts[category] for category in CATEGORIES)
        if created + counts["BLOCKED"] != len(oracle):
            raise AdapterUnavailable()
        summaries.append({
            "path": path, "profile": profile,
            "actionable": len(oracle), "created": created,
            "blocked": counts["BLOCKED"],
            "completed_modeled": counts["TARGET"] + counts["STOP"],
            **{category.lower(): counts[category] for category in CATEGORIES},
        })
    return {
        "schema": "sf335-private-decision-inventory-v1",
        "window": "IS", "execution_valid": False,
        "certainty": "SCENARIO_CONDITIONED",
        "unique_actionable": len(oracle),
        "lifecycle_candidates_not_chart_qualified": len(candidates),
        "exact_split_decisions": sum(utc(key) == IS_END for key in oracle),
        "scenarios": summaries,
    }
