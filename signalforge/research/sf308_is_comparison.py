"""SF-308 saved-byte, IS-only, non-economic four-policy diagnostic.

No protected source loader or scenario runner is imported here. A caller must
supply independently parent-committed T2 saved sets. Outputs never contain OOS
trades, modeled prices, R, P&L, per-minute masks or signal timestamps.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from typing import Any, cast

from signalforge.research.btc_raw_diagnostic_input import (
    FROZEN_ORIGINAL_AUDIT_SHA256,
)
from signalforge.research.historical_execution import (
    HistoricalExecutionAssumptionProfile,
)
from signalforge.research.prospective_saved_verifier import verify_v2_structure
from signalforge.research.scenario_execution import ScenarioAssumptionSet
from signalforge.research.scenario_reportability import (
    _decode_canonical,
    _items,
    _map,
    _utc,
)
from signalforge.research.sf308_historical_identity import POLICIES, PROFILES

_FILES = ("source-quality.json", "strict-reference.json", "scenario-result.json")
_COUNT_FIELDS = ("CLOSED", "EXPIRED", "REJECTED", "OPEN", "ARMED")


@dataclass(frozen=True, slots=True)
class SavedSet:
    """Detached original bytes, including separate guarded-worker and parent attestations."""

    result: bytes
    source: bytes
    strict: bytes
    worker_receipt: bytes
    parent_ack: bytes


def _require(ok: bool) -> None:
    if not ok:
        raise ValueError("SF308_WITHHELD")


def _json(raw: bytes) -> dict[str, Any]:
    obj = json.loads(raw)
    _require(type(obj) is dict)
    return cast(dict[str, Any], obj)


def _digest(raw: bytes) -> str:
    return sha256(raw).hexdigest()


def _population(result: dict[str, Any], split: datetime, begin: datetime,
                ) -> tuple[dict[str, int], set[str]]:
    """Censor all lifecycle activity at the IS boundary, regardless of OOS outcomes."""
    counts = {key: 0 for key in _COUNT_FIELDS}
    signals: set[str] = set()
    created = entered = 0
    for row in _items(result.get("outcomes"), "outcomes"):
        start = _utc(row.get("signal_interval_start"))
        end = _utc(row.get("signal_interval_end"))
        _require(end > start)
        # Full results include OOS-originating signals, which are never projected.
        if end <= begin or end > split:
            continue
        key = end.isoformat()
        _require(key not in signals)
        signals.add(key)
        created += 1
        terminal = _utc(row.get("terminal_event_bucket"))
        entry = row.get("entry_bucket")
        entered_is = entry is not None and _utc(entry) < split
        entered += int(entered_is)
        state = row.get("state")
        if terminal < split or (
            terminal == split and state == "EXPIRED"
            and row.get("reason") == "VALIDITY_WINDOW_END"
        ):
            _require(isinstance(state, str) and state in _COUNT_FIELDS)
            assert isinstance(state, str)
            counts[state] += 1
        else:
            # No post-cutoff lifecycle information may decide IS status.
            counts["OPEN" if entered_is else "ARMED"] += 1
    blocked = 0
    for row in _items(result.get("blocked_decisions"), "blocked_decisions"):
        end = _utc(row.get("interval_end"))
        if begin < end <= split:
            key = end.isoformat()
            _require(key not in signals)
            signals.add(key)
            blocked += 1
    _require(sum(counts.values()) == created)
    return {
        "actionable_signals": created + blocked,
        "created_opportunities": created,
        "blocked_actionable_signals": blocked,
        "modeled_entries_before_is_cutoff": entered,
        **counts,
        "right_censored_at_is_cutoff": counts["OPEN"] + counts["ARMED"],
        "source_signal_denominator": created + blocked,
        "created_denominator": created,
    }, signals


def _checked_set(key: tuple[str, str], evidence: SavedSet, revision: str,
                 *, synthetic_test_only: bool) -> tuple[dict[str, Any], dict[str, int], set[str]]:
    policy, profile = key
    receipt = _json(evidence.worker_receipt)
    ack = _json(evidence.parent_ack)
    files = {
        _FILES[0]: evidence.source,
        _FILES[1]: evidence.strict,
        _FILES[2]: evidence.result,
    }
    _require(
        receipt.get("schema") == "sf296-worker-receipt-v1"
        and ack.get("schema") == "sf296-complete-set-v1"
        and receipt.get("profile") == profile
        and receipt.get("attempt") == (1 if policy == POLICIES[0] else 2)
        and ack.get("name") == (
            ("ohlc" if policy == POLICIES[0] else "olhc")
            + "-" + profile.lower()
        )
        and ack.get("receipt_sha256") == _digest(evidence.worker_receipt)
        and ack.get("scope_confirmed_inactive") is True
        and receipt.get("writer") == "scenario-result-v2"
        and receipt.get("source_producer") == "canonical-source-grid-classifier-v1"
        and receipt.get("strict_producer")
            == "adr011-fail-closed-independent-strict-v1"
        and receipt.get("revision") == revision == ack.get("revision")
        and receipt.get("nonce") == ack.get("nonce")
        and receipt.get("scope") == ack.get("scope")
        and receipt.get("files") == {
            name: {"sha256": _digest(raw), "bytes": len(raw)}
            for name, raw in files.items()
        }
        and receipt.get("source_kind") == (
            "SYNTHETIC_TEST_ONLY" if synthetic_test_only
            else "SF095_ORIGINAL_AUDITED"
        )
    )
    outcome = verify_v2_structure(
        evidence.result, evidence.source, evidence.strict,
        science_scope="IS",
        historical_audit_sha256=(
            None if synthetic_test_only else FROZEN_ORIGINAL_AUDIT_SHA256
        ),
    )
    _require(outcome == "COMPLETE" and receipt.get("disposition") == outcome)
    from scripts.sf296_guarded_v2 import _saved_ids

    saved = _decode_canonical(evidence.result)
    _require(receipt.get("identities") == _saved_ids(evidence.result))
    manifest = _map(saved.get("manifest"), "manifest")
    result = _map(saved.get("result"), "result")
    assumed = _map(manifest.get("assumptions"), "assumptions")
    fill = _map(manifest.get("fills"), "fills")
    mode = _map(manifest.get("mode_and_schema"), "mode")
    implementation = _map(manifest.get("implementation"), "implementation")
    expected_calc = (
        "btc-ohlc-path-scenario-v1" if policy == POLICIES[0]
        else "btc-olhc-path-scenario-v1"
    )
    registered = (
        ScenarioAssumptionSet.btc_ohlc_path_v1()
        if policy == POLICIES[0]
        else ScenarioAssumptionSet.btc_olhc_path_v1()
    )
    approved_fill = (
        HistoricalExecutionAssumptionProfile.reference_raw()
        if profile == PROFILES[0]
        else HistoricalExecutionAssumptionProfile.adverse_raw()
    )
    _require(
        assumed == {
            **registered.mapping(), "semantic_hash": registered.semantic_hash,
        }
        and fill == approved_fill.semantic_mapping()
        and mode.get("simulator") == expected_calc
        and implementation.get("scenario_calculation_version") == expected_calc
        and implementation.get("revision") == revision
        and result.get("execution_valid") is False
        and result.get("replay_verified") is True
        and result.get("failure") is None
        and result.get("unsupported") == 0
    )
    if not synthetic_test_only:
        _require(mode.get("admission_contract") == "SF308_HISTORICAL_V1")
    windows = _map(manifest.get("session_and_window"), "windows")
    start, split = _utc(windows["is_start"]), _utc(windows["oos_start"])
    _require(start < split < _utc(windows["measured_end"]))
    population, signals = _population(result, split, start)
    return manifest, population, signals


def compare_saved_is_only(
    sets: dict[tuple[str, str], SavedSet], *, revision: str,
    synthetic_test_only: bool = False,
) -> dict[str, object]:
    """Fail closed unless all four complete, independently attested saved sets agree.

    The synthetic mode is solely for fictional guarded acceptance; it is not
    permission to read a protected source or publish protected results.
    """
    _require(
        len(revision) == 40 and all(c in "0123456789abcdef" for c in revision)
        and set(sets) == {(p, f) for p in POLICIES for f in PROFILES}
    )
    examined = {
        key: _checked_set(key, value, revision, synthetic_test_only=synthetic_test_only)
        for key, value in sets.items()
    }
    baseline = examined[(POLICIES[0], PROFILES[0])][0]
    # Only assumptions and RAW change among independent runs.
    for manifest, _, _ in examined.values():
        for field in ("source", "strategy", "session_and_window", "resource_policy",
                      "resource_policy_semantic_hash"):
            _require(manifest[field] == baseline[field])
        _require(
            _map(manifest["implementation"], "implementation")["revision"] == revision
        )
    # Source signal intervals correspond within each RAW; no trade ID pairing.
    for profile in PROFILES:
        _require(
            examined[(POLICIES[0], profile)][2]
            == examined[(POLICIES[1], profile)][2]
        )
    return {
        "status": "SYNTHETIC_TEST_ONLY" if synthetic_test_only
        else "HISTORICAL_NON_ECONOMIC_IS_DIAGNOSTIC",
        "execution_valid": False,
        "economic_release": "WITHHELD",
        "oos_release": "SEALED",
        "historical_scientific_admission": "NOT_ESTABLISHED_BY_THIS_PROJECTION",
        "profiles": {
            profile: {
                policy: examined[(policy, profile)][1]
                for policy in POLICIES
            }
            for profile in PROFILES
        },
    }
