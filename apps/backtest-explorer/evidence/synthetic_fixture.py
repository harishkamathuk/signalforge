"""Small synthetic canonical JSON envelopes for the Atlas F1 demonstration."""

import json
from datetime import UTC, datetime, timedelta

from project_fixture import IS_END, IS_START, PATHS, PROFILES, project_fictional_decision

from signalforge.config.identity import canonical_config_json, config_hash
from signalforge.research.scenario_execution import ScenarioExecutionManifest
from signalforge.research.scenario_reportability import _identity
from signalforge.research.sf308_science_v2 import ORACLE_SCHEMA, SCIENCE_CONTRACT

DECISION = datetime(2026, 1, 15, 14, 15, tzinfo=UTC)
EARLIER = DECISION - timedelta(minutes=10)
TERMINAL = DECISION + timedelta(minutes=15)
FIXTURE = "synthetic-atlas-f1"
SOURCE = "synthetic-atlas-f1-source"


def canonical(value: dict[str, object]) -> bytes:
    return (canonical_config_json(value) + "\n").encode()


def row(when: datetime, *, opened: bool) -> dict[str, object]:
    return {
        "opportunity_id": "fixture-earlier" if opened else "fixture-second",
        "certainty": "SCENARIO_CONDITIONED",
        "state": "CLOSED" if opened else "EXPIRED",
        "reason": "STOP" if opened else "VALIDITY_WINDOW_END",
        "signal_interval_start": (when - timedelta(minutes=5)).isoformat(),
        "signal_interval_end": when.isoformat(),
        "entry_bucket": when.isoformat() if opened else None,
        "terminal_event_bucket": TERMINAL.isoformat(),
        "exit_bucket": TERMINAL.isoformat() if opened else None,
        "entry_price": "90500" if opened else None,
        "modeled_stop_price": "89500" if opened else None,
        "modeled_target_price": None,
        "exit_price": "89500" if opened else None,
        "r": "-1" if opened else None,
    }


def fixture_documents():
    source = {
        "dataset_id": FIXTURE,
        "content_hash": "fixture-content",
        "source_diagnostic_id": SOURCE,
    }
    strategy = {
        "id": "fixture-strategy",
        "version": "1",
        "config_hash": "fixture-config",
        "engine_calculation_version": "fixture-engine",
        "synthetic_fixture_identity": FIXTURE,
    }
    windows = {"is_start": IS_START.isoformat(), "oos_start": IS_END.isoformat()}
    oracle = {
        **windows,
        "schema_version": ORACLE_SCHEMA,
        "science_contract": SCIENCE_CONTRACT,
        "source_dataset_id": source["dataset_id"],
        "source_content_hash": source["content_hash"],
        "source_diagnostic_id": SOURCE,
        "strategy_id": strategy["id"],
        "strategy_version": strategy["version"],
        "strategy_config_hash": strategy["config_hash"],
        "engine_calculation_version": strategy["engine_calculation_version"],
        "synthetic_fixture_identity": FIXTURE,
        "repository_revision": "fictional-atlas-fixture",
        "actionable_5m_decision_ends": [EARLIER.isoformat(), DECISION.isoformat()],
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
            blocked = profile == "ADVERSE_RAW"
            earlier = row(EARLIER, opened=True)
            if not blocked:
                earlier["terminal_event_bucket"] = earlier["exit_bucket"] = (
                    DECISION - timedelta(minutes=1)
                ).isoformat()
            result = {
                "scenario_run_id": ScenarioExecutionManifest(manifest).run_id,
                "schema_version": "scenario-result-v2",
                "report_contract": "sf283-contained-gross-r-v1",
                "mode": "SCENARIO_RESEARCH",
                "certainty": "SCENARIO_CONDITIONED",
                "execution_valid": False,
                "outcomes": [earlier] if blocked else [earlier, row(DECISION, opened=False)],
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


if __name__ == "__main__":
    saved, oracle_bytes = fixture_documents()
    print(json.dumps(project_fictional_decision(saved, oracle_bytes, DECISION), indent=2))
