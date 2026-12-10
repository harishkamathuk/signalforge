"""Deterministic saved-format documents for the fictional Atlas cases."""

import json
from datetime import UTC, datetime, timedelta

from project_fixture import (
    APPROVED_STRATEGY,
    IS_END,
    IS_START,
    PATHS,
    PROFILES,
    project_fictional_decision,
)

from signalforge.config.identity import canonical_config_json, config_hash
from signalforge.research.scenario_execution import ScenarioExecutionManifest
from signalforge.research.scenario_reportability import _identity
from signalforge.research.sf308_science_v2 import ORACLE_SCHEMA, SCIENCE_CONTRACT

DECISION = datetime(2026, 1, 15, 14, 15, tzinfo=UTC)
EARLIER = DECISION - timedelta(minutes=10)
TERMINAL = DECISION + timedelta(minutes=15)
CASE_DECISIONS = {
    "S02": DECISION.replace(minute=5),
    "S01": DECISION.replace(minute=5),
    "F1": DECISION,
}

# Exact economics from the owner-approved fictional ambiguity cases at
# 59199ed465163d5efcf8ecc5d0ca915a8d16f993 (closed PR #336). The Atlas
# chart has separate illustrative bucket dates and candles. Adverse numbers
# are checked in the saved-format fixture and withheld from the browser.
S02_ECONOMICS = {
    ("REFERENCE_RAW", "TARGET"): ("90500", "89500", "92000", "92000", "1.5"),
    ("REFERENCE_RAW", "STOP"): ("90500", "89500", "92000", "89500", "-1"),
    ("ADVERSE_RAW", "TARGET"): (
        "90590.500",
        "89500",
        "92226.2500",
        "92134.0237500",
        "1.415427556166895919303071985",
    ),
    ("ADVERSE_RAW", "STOP"): (
        "90590.500",
        "89500",
        "92226.2500",
        "89410.500",
        "-1.082072443833104080696928015",
    ),
}
S01_ECONOMICS = {
    "REFERENCE_RAW": ("90490.400", "89500", "91976.0000", "89500", "-1"),
    "ADVERSE_RAW": (
        "90580.890400",
        "89500",
        "92202.2260000",
        "89410.500",
        "-1.082802104635215559320352924",
    ),
}


def canonical(value: dict[str, object]) -> bytes:
    """Serialize a fixture with the SignalForge canonical encoder."""
    return (canonical_config_json(value) + "\n").encode()


def _row(when: datetime, *, opened: bool) -> dict[str, object]:
    return {
        "opportunity_id": "fixture-earlier" if opened else "fixture-second",
        "certainty": "SCENARIO_CONDITIONED",
        "state": "CLOSED" if opened else "EXPIRED",
        "reason": "STOP" if opened else "VALIDITY_WINDOW_END",
        "signal_interval_start": (when - timedelta(minutes=5)).isoformat(),
        "signal_interval_end": when.isoformat(),
        "entry_bucket": when.isoformat() if opened else None,
        "terminal_event_bucket": (TERMINAL if opened else when + timedelta(minutes=5)).isoformat(),
        "valid_until_boundary": (when + timedelta(minutes=5)).isoformat(),
        "strategy_cutoff_boundary": None,
        "attempted_entry_bucket": None,
        "holding_span_1m_buckets": (
            1 + int((TERMINAL - when).total_seconds() / 60) if opened else None
        ),
        "exit_bucket": TERMINAL.isoformat() if opened else None,
        "entry_price": "90500" if opened else None,
        "modeled_stop_price": "89500",
        "modeled_target_price": "92000" if opened else None,
        "exit_price": "89500" if opened else None,
        "r": "-1" if opened else None,
    }


def _ambiguity_row(case: str, path: str, profile: str) -> dict[str, object]:
    decision = CASE_DECISIONS[case]
    terminal = decision.replace(minute=18 if case == "S02" else 9)
    result = _row(decision, opened=False)
    result["terminal_event_bucket"] = terminal.isoformat()
    high_first = path == "BTC_OHLC_PATH_V1"
    if case == "S01" and not high_first:
        result["reason"] = "PRE_ENTRY_INVALIDATION"
        return result
    reason = "TARGET" if case == "S02" and high_first else "STOP"
    values = S02_ECONOMICS[profile, reason] if case == "S02" else S01_ECONOMICS[profile]
    result.update(
        {
            "state": "CLOSED",
            "reason": reason,
            "entry_bucket": decision.replace(minute=9).isoformat(),
            "exit_bucket": terminal.isoformat(),
        }
    )
    result["holding_span_1m_buckets"] = 1 + int(
        (terminal - datetime.fromisoformat(result["entry_bucket"])).total_seconds() / 60
    )
    result.update(
        zip(
            ("entry_price", "modeled_stop_price", "modeled_target_price", "exit_price", "r"),
            values,
            strict=True,
        )
    )
    return result


def fixture_documents(case: str = "F1") -> tuple[dict[tuple[str, str], bytes], bytes]:
    """Build a deterministic exact-key four-lane case and decision oracle."""
    fixture = f"synthetic-atlas-{case.lower()}"
    source_id = f"{fixture}-source"
    decision = CASE_DECISIONS[case]
    source = {
        "dataset_id": fixture,
        "content_hash": "fixture-content",
        "source_diagnostic_id": source_id,
    }
    strategy = {
        "id": APPROVED_STRATEGY.strategy_id,
        "version": APPROVED_STRATEGY.strategy_version,
        "config_hash": APPROVED_STRATEGY.identify().config_hash,
        "engine_calculation_version": "fixture-engine",
        "synthetic_fixture_identity": fixture,
    }
    windows = {"is_start": IS_START.isoformat(), "oos_start": IS_END.isoformat()}
    oracle = {
        **windows,
        "schema_version": ORACLE_SCHEMA,
        "science_contract": SCIENCE_CONTRACT,
        "source_dataset_id": source["dataset_id"],
        "source_content_hash": source["content_hash"],
        "source_diagnostic_id": source_id,
        "strategy_id": strategy["id"],
        "strategy_version": strategy["version"],
        "strategy_config_hash": strategy["config_hash"],
        "engine_calculation_version": strategy["engine_calculation_version"],
        "synthetic_fixture_identity": fixture,
        "repository_revision": "fictional-atlas-fixture",
        "actionable_5m_decision_ends": ([EARLIER.isoformat()] if case == "F1" else [])
        + [decision.isoformat()],
    }
    oracle["oracle_id"] = config_hash({"domain": ORACLE_SCHEMA, "evidence": oracle})
    lanes = {}
    for path, assumptions in PATHS.items():
        for profile, fills in PROFILES.items():
            manifest = {
                "source": source,
                "strategy": strategy,
                "session_and_window": windows,
                "mode_and_schema": {"simulator": assumptions.calculation_version},
                "implementation": {"revision": oracle["repository_revision"]},
                "assumptions": {
                    **assumptions.mapping(),
                    "semantic_hash": assumptions.semantic_hash,
                },
                "fills": fills.semantic_mapping(),
            }
            blocked = case == "F1" and profile == "ADVERSE_RAW"
            earlier = _row(EARLIER, opened=True)
            earlier.update(zip(
                ("entry_price", "modeled_stop_price", "modeled_target_price", "exit_price", "r"),
                S02_ECONOMICS[profile, "STOP"], strict=True,
            ))
            if not blocked:
                earlier["terminal_event_bucket"] = earlier["exit_bucket"] = (
                    DECISION - timedelta(minutes=1)
                ).isoformat()
                earlier["holding_span_1m_buckets"] = 1 + int(
                    (DECISION - timedelta(minutes=1) - EARLIER).total_seconds() / 60
                )
            outcomes = (
                ([earlier] if blocked else [earlier, _row(decision, opened=False)])
                if case == "F1"
                else [_ambiguity_row(case, path, profile)]
            )
            result = {
                "scenario_run_id": ScenarioExecutionManifest(manifest).run_id,
                "schema_version": "scenario-result-v2",
                "report_contract": "sf283-contained-gross-r-v1",
                "mode": "SCENARIO_RESEARCH",
                "certainty": "SCENARIO_CONDITIONED",
                "execution_valid": False,
                "outcomes": outcomes,
                "blocked_decisions": [
                    {
                        "interval_start": (DECISION - timedelta(minutes=5)).isoformat(),
                        "interval_end": DECISION.isoformat(),
                        "blocking_state": "OPEN",
                        "blocking_opportunity_id": "fixture-earlier",
                    }
                ]
                if blocked
                else [],
                "trace": [],
                "oos_observed": 0,
            }
            lanes[path, profile] = canonical(
                {
                    "manifest": manifest,
                    "result": result,
                    "scenario_result_id": _identity(
                        {"domain": "scenario-result-v2", "result": result}
                    ),
                }
            )
    return lanes, canonical(oracle)


def presentation_fixtures(cases: tuple[str, ...] = tuple(CASE_DECISIONS)) -> dict[str, object]:
    """Project the requested fictional cases using the common adapter."""
    return {
        case: project_fictional_decision(*fixture_documents(case), CASE_DECISIONS[case])
        for case in cases
    }


if __name__ == "__main__":
    print(json.dumps(presentation_fixtures(), indent=2))
