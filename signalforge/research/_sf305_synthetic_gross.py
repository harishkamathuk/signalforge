"""SF-305: synthetic-only, privately verified, paired IS gross-R projection.

Only fixed, versioned, test-only fixture cases are admitted.
No path for historical admission, test-only cost/grants or OOS report exists.
"""
from __future__ import annotations

import os
from collections import Counter
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from scripts import sf296_guarded_v2 as guard
from signalforge.research._sf305_synthetic_fixtures import CASES
from signalforge.research.prospective_saved_verifier import verify_v2_structure
from signalforge.research.scenario_reportability import (
    _count,
    _decode_canonical,
    _economics,
    _items,
    _map,
    _number,
    _ratio,
    _utc,
)

REPORT_CONTRACT = "sf305-synthetic-is-gross-only-v1"
STATUS_CONTRACT = "sf305-owner-operational-status-v1"
DENIAL = {"contract": "sf305-public-denial-v1", "status": "DENIED"}
FLOOR = 30
POSITIVE_R = Decimal("0.25")
CEILING = Decimal("0.25")
PROFILES = guard.PROFILES


class SyntheticBlocked(ValueError):
    """Private admission or scientific failure; never expose exception text."""


class ScienceUnqualified(SyntheticBlocked):
    """Privately qualified as incomplete; no partial economic output."""


def _need(ok: bool) -> None:
    if not ok:
        raise SyntheticBlocked("BLOCKED")


def _owner_root(root: Path) -> Path:
    """Use the effective OS user and private 0700 custody as owner authority.

    No caller-supplied recipient, historical grant, or synthetic test grant is
    treated as authentication. This is intentionally local single-user only.
    """
    private = guard._root(root)
    _need(os.geteuid() == private.stat().st_uid)
    return private


def _read_pair(root: Path, attempt: int, case: str) -> dict[str, tuple[bytes, bytes, bytes]]:
    _need(attempt in (1, 2) and type(case) is str and case in CASES)
    result: dict[str, tuple[bytes, bytes, bytes]] = {}
    for profile in PROFILES:
        name = guard._name(profile, attempt)
        # This verifies the actual committed parent receipt, inactive scope,
        # original worker SHA, companion hashes and detached T1 structure.
        disposition = guard._verify_set(root, name)
        _need(disposition in ("COMPLETE", "WITHHELD"))
        ack = guard._record(root / (name + ".complete.json"), root=root)
        _need(ack.get("case") == case)
        folder = guard._private(root / name, 0o700, root=root)
        source, strict, result_bytes = (
            guard._read(folder / filename, root=root) for filename in guard.FILES
        )
        result[profile] = (result_bytes, source, strict)
    return result


def _ratio_value(top: int, bottom: int) -> dict[str, str]:
    if not bottom:
        return {"status": "UNDEFINED", "reason": "ZERO_DENOMINATOR"}
    return {"status": "DEFINED", "value": _ratio(Decimal(top), Decimal(bottom))}


def _cutoff(
    document: bytes, source: bytes, strict: bytes,
) -> tuple[dict[str, object], dict[str, Any]]:
    """Use original persisted v2, never an in-memory runner or OOS projection."""
    disposition = verify_v2_structure(
        document, source, strict, science_scope="IS",
    )
    if disposition != "COMPLETE":
        raise ScienceUnqualified("IS_SCIENCE_UNQUALIFIED")
    envelope = _decode_canonical(document)
    manifest = _map(envelope.get("manifest"), "manifest")
    outcome = _map(envelope.get("result"), "result")
    windows = _map(manifest.get("session_and_window"), "windows")
    start = _utc(windows["is_start"])
    split = _utc(windows["oos_start"])
    expected = int((split - start) / timedelta(minutes=5))
    observed = _count(outcome["is_observed"])
    _need(expected > 0 and observed == expected)
    counts: Counter[str] = Counter()
    contained: list[dict[str, Any]] = []
    for row in _items(outcome["outcomes"], "outcomes"):
        signaled = _utc(row["signal_interval_end"])
        if not start < signaled <= split:
            continue
        terminal = _utc(row["terminal_event_bucket"])
        entry = None if row["entry_bucket"] is None else _utc(row["entry_bucket"])
        if terminal >= split:
            counts["U_open" if entry is not None and entry < split else "U_armed"] += 1
        else:
            state = row["state"]
            _need(state in ("CLOSED", "REJECTED", "EXPIRED"))
            counts[{"CLOSED": "C", "REJECTED": "R", "EXPIRED": "X"}[state]] += 1
            if state == "CLOSED":
                _need(entry is not None and entry < split
                      and _utc(row["exit_bucket"]) < split)
                contained.append(row)
    blocked = sum(
        start < _utc(row["interval_end"]) <= split
        for row in _items(outcome["blocked_decisions"], "blocked_decisions")
    )
    c, u_open, u_armed, r, x = (
        counts[key] for key in ("C", "U_open", "U_armed", "R", "X")
    )
    accepted = c + u_open + u_armed + r + x
    actionable = accepted + blocked
    _need(c == len(contained))
    economics = _economics(contained, expected, observed)
    aggregate = {
        key: economics[key] for key in (
            "closed_contained", "wins", "sum_gross_r",
            "win_rate", "average_r_expectancy", "profit_factor_r",
            "maximum_cumulative_r_drawdown",
            "frequency_per_1000_expected_5m_decisions",
        )
    }
    profile = _map(manifest.get("fills"), "fills").get("profile_id")
    _need(profile in PROFILES)
    return {
        "profile_id": profile,
        "population": {
            "A": accepted, "B": blocked, "T": actionable,
            "C": c, "U_open": u_open, "U_armed": u_armed,
            "R": r, "X": x,
            "unresolved_fraction": _ratio_value(u_open + u_armed, accepted),
            "blocked_fraction": _ratio_value(blocked, actionable),
            "closed_coverage": _ratio_value(c, actionable),
        },
        "gross_r": aggregate,
    }, manifest


def _classify(profiles: list[dict[str, object]]) -> str:
    """Provisional descriptive thresholds only; never a frozen historical study."""
    _need(len(profiles) == 2)
    means: list[Decimal] = []
    for row in profiles:
        pop = _map(row["population"], "population")
        gross = _map(row["gross_r"], "gross_r")
        a = _count(pop["A"])
        t = _count(pop["T"])
        c = _count(pop["C"])
        unresolved = _count(pop["U_open"]) + _count(pop["U_armed"])
        blocked = _count(pop["B"])
        _need(a == c + unresolved + _count(pop["R"]) + _count(pop["X"]))
        _need(t == a + blocked)
        if not a or not t or c < FLOOR:
            return "INCONCLUSIVE"
        if Decimal(unresolved) / Decimal(a) > CEILING:
            return "INCONCLUSIVE"
        if Decimal(blocked) / Decimal(t) > CEILING:
            return "INCONCLUSIVE"
        metric = _map(gross["average_r_expectancy"], "average_r")
        _need(metric.get("status") == "DEFINED")
        means.append(_number(metric["value"]))
    if all(mean >= POSITIVE_R for mean in means):
        return "POSITIVE_CONDITIONAL_SCREEN"
    if all(mean <= 0 for mean in means):
        return "NEGATIVE_CONDITIONAL_SCREEN"
    if (means[0] >= POSITIVE_R and means[1] <= 0) or (
        means[1] >= POSITIVE_R and means[0] <= 0
    ):
        return "MIXED"
    return "INCONCLUSIVE"


def project_paired(
    root: Path, attempt: int = 1, case: str = "flat-v1",
) -> dict[str, object]:
    """Verify two durable sets, then project only qualified IS aggregates."""
    private = _owner_root(root)
    files = _read_pair(private, attempt, case)
    rows: list[dict[str, object]] = []
    baselines: list[dict[str, Any]] = []
    for profile in PROFILES:
        row, manifest = _cutoff(*files[profile])
        _need(row["profile_id"] == profile)
        rows.append(row)
        # No later OOS result/terminal data is compared or projected.
        baselines.append({
            key: manifest[key] for key in (
                "source", "strategy", "assumptions", "session_and_window",
                "implementation", "resource_policy",
                "resource_policy_semantic_hash", "mode_and_schema",
            )
        })
    _need(baselines[0] == baselines[1])
    windows = _map(baselines[0]["session_and_window"], "windows")
    return {
        "contract": REPORT_CONTRACT,
        "status": "IS_ONLY_QUALIFIED",
        "classification": _classify(rows),
        "source_kind": "SYNTHETIC_TEST_ONLY",
        "window": "IS",
        "is_start": windows["is_start"],
        "is_end_exclusive_1m": windows["oos_start"],
        "oos": "SEALED",
        "execution_valid": False,
        "study_outcome": "NOT_PREREGISTERED",
        "profiles": rows,
        "limitations": [
            "DESCRIPTIVE_GROSS_SCENARIO_SCREEN",
            "SHARED_SOURCE_PAIRED_RAW",
            "SERIAL_DEPENDENCE_UNASSESSED",
            "NO_ACTUAL_FILLS_OR_COSTS",
            "NO_PROTECTED_OR_OOS_RELEASE",
        ],
    }


def run_paired(
    root: Path, attempt: int = 1, case: str = "flat-v1",
) -> dict[str, object]:
    """Two sequential calls to the unchanged real systemd/cgroup guarded parent."""
    private = _owner_root(root)
    for profile in PROFILES:
        guard._parent(private, profile, attempt, case)
    return project_paired(private, attempt, case)


def owner_status(
    root: Path, attempt: int = 1, case: str = "flat-v1",
) -> dict[str, str]:
    """Separate fixed owner-only operational surface, never raw exception text."""
    try:
        _owner_root(root)
    except Exception:
        return dict(DENIAL)
    try:
        project_paired(root, attempt, case)
        disposition = "COMPLETE"
    except ScienceUnqualified:
        disposition = "SCIENCE_UNQUALIFIED"
    except Exception:
        disposition = "DENIED"
    return {"contract": STATUS_CONTRACT, "status": disposition}


def safe_report(
    root: Path, attempt: int = 1, case: str = "flat-v1", *,
    execute: bool = False,
) -> dict[str, object]:
    """One generic denial if private authentication, science or custody fails."""
    try:
        return (run_paired(root, attempt, case) if execute
                else project_paired(root, attempt, case))
    except Exception:
        return dict(DENIAL)
