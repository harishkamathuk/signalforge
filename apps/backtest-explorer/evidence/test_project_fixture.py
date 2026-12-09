"""Exercise fictional saved-byte admission without running or opening real evidence."""

import json
from datetime import timedelta
from pathlib import Path

import pytest
from project_fixture import IS_END, FixtureWithheld, project_fictional_decision
from synthetic_fixture import CASE_DECISIONS, canonical, fixture_documents, presentation_fixtures

from signalforge.config.identity import config_hash
from signalforge.research.scenario_execution import ScenarioExecutionManifest
from signalforge.research.scenario_reportability import _decode_canonical, _identity
from signalforge.research.sf308_science_v2 import ORACLE_SCHEMA

ADVERSE = ("BTC_OLHC_PATH_V1", "ADVERSE_RAW")
REFERENCE = ("BTC_OHLC_PATH_V1", "REFERENCE_RAW")


def _rebind(envelope):
    manifest, result = envelope["manifest"], envelope["result"]
    result["scenario_run_id"] = ScenarioExecutionManifest(manifest).run_id
    envelope["scenario_result_id"] = _identity({"domain": "scenario-result-v2", "result": result})
    return canonical(envelope)


def test_projection_matches_frontend_and_is_deterministic():
    for case in CASE_DECISIONS:
        assert fixture_documents(case) == fixture_documents(case)
    actual = presentation_fixtures()
    fixture = Path(__file__).resolve().parents[1] / "src/signalforge/saved-projections.json"
    assert fixture.read_bytes() == (json.dumps(actual, indent=2) + "\n").encode("utf-8")
    for case, decision in actual.items():
        assert decision["decision_end"] == CASE_DECISIONS[case].isoformat()
        assert decision["case_id"] == case
        assert decision["execution_valid"] is False
        assert decision["certainty"] == "SCENARIO_CONDITIONED"
        assert sum(len(group) for group in decision["lanes"].values()) == 4
    text = json.dumps(actual)
    for field in ("fixture-earlier", "scenario_result_id", "oracle_id", "source_content_hash"):
        assert field not in text


@pytest.mark.parametrize(
    ("case", "profile", "path", "state", "reason", "r"),
    [
        ("S02", "REFERENCE", "OHLC", "CLOSED", "TARGET", "1.5"),
        ("S02", "REFERENCE", "OLHC", "CLOSED", "STOP", "-1"),
        ("S02", "ADVERSE", "OHLC", "CLOSED", "TARGET", None),
        ("S02", "ADVERSE", "OLHC", "CLOSED", "STOP", None),
        ("S01", "REFERENCE", "OHLC", "CLOSED", "STOP", "-1"),
        ("S01", "REFERENCE", "OLHC", "EXPIRED", "PRE_ENTRY_INVALIDATION", None),
        ("S01", "ADVERSE", "OHLC", "CLOSED", "STOP", None),
        ("S01", "ADVERSE", "OLHC", "EXPIRED", "PRE_ENTRY_INVALIDATION", None),
        ("F1", "REFERENCE", "OHLC", "EXPIRED", "VALIDITY_WINDOW_END", None),
        ("F1", "REFERENCE", "OLHC", "EXPIRED", "VALIDITY_WINDOW_END", None),
        ("F1", "ADVERSE", "OHLC", "BLOCKED", "ACTIVE_SETUP_BLOCKED", None),
        ("F1", "ADVERSE", "OLHC", "BLOCKED", "ACTIVE_SETUP_BLOCKED", None),
    ],
)
def test_all_lanes(case, profile, path, state, reason, r):
    saved, oracle = fixture_documents(case)
    projection = project_fictional_decision(saved, oracle, CASE_DECISIONS[case])
    lane = projection["lanes"][f"{profile}_RAW"][f"BTC_{path}_PATH_V1"]
    assert lane["state"] == state
    assert lane["reason"] == reason
    if state == "BLOCKED":
        assert lane == {
            "state": "BLOCKED",
            "membership": "BLOCKED",
            "reason": "ACTIVE_SETUP_BLOCKED",
            "blocking_state": "OPEN",
        }
    else:
        assert lane["membership"] == "CREATED"
        assert lane["r"] == r
        if r is None:
            assert all(
                lane[field] is None
                for field in (
                    "entry_price",
                    "modeled_stop_price",
                    "modeled_target_price",
                    "exit_price",
                )
            )
        if state == "EXPIRED":
            assert lane["entry_bucket"] is None and lane["exit_bucket"] is None
        if case == "S02" and profile == "REFERENCE":
            assert tuple(
                lane[field]
                for field in (
                    "entry_price",
                    "modeled_stop_price",
                    "modeled_target_price",
                    "exit_price",
                )
            ) == ("90500", "89500", "92000", "92000" if path == "OHLC" else "89500")


@pytest.mark.parametrize(
    ("case", "defect"),
    [
        ("F1", "out_of_window"),
        ("F1", "blocker"),
        ("F1", "forged_blocker"),
        ("F1", "duplicate_membership"),
        ("F1", "missing_lane"),
        ("F1", "wrong_lane"),
        ("F1", "bad_hash"),
        ("F1", "historical"),
        ("S02", "missing_modeled_price"),
        ("S02", "null_adverse_fill"),
        ("S02", "wrong_stop"),
        ("S02", "wrong_config"),
        ("S02", "wrong_source"),
        ("S02", "wrong_schema"),
        ("S02", "trace"),
        ("S02", "malformed_bucket"),
        ("S02", "wrong_decision"),
        ("S02", "cutoff_censored"),
        ("S01", "invented_fill"),
    ],
)
def test_rejects_inconsistent_or_out_of_scope_saved_bytes(case, defect):
    saved, oracle = fixture_documents(case)
    lane = REFERENCE if defect == "wrong_stop" else ADVERSE
    envelope = _decode_canonical(saved[lane])
    result = envelope["result"]
    row = result["outcomes"][0]
    if defect == "out_of_window":
        row["exit_bucket"] = IS_END.isoformat()
    elif defect == "blocker":
        result["blocked_decisions"][0]["blocking_state"] = "ARMED"
    elif defect == "forged_blocker":
        result["blocked_decisions"][0]["blocking_opportunity_id"] = "forged"
    elif defect == "duplicate_membership":
        result["blocked_decisions"] *= 2
    elif defect == "historical":
        envelope["manifest"]["source"]["historical_lineage"] = {}
    elif defect == "missing_modeled_price":
        del row["modeled_target_price"]
    elif defect == "null_adverse_fill":
        row["exit_price"] = None
    elif defect == "wrong_stop":
        row["modeled_stop_price"] = row["entry_price"]
    elif defect == "wrong_config":
        envelope["manifest"]["strategy"]["config_hash"] = "forged-config"
    elif defect == "wrong_source":
        envelope["manifest"]["source"]["content_hash"] = "forged-source"
    elif defect == "wrong_schema":
        result["schema_version"] = "scenario-result-v1"
    elif defect == "trace":
        result["trace"] = [{"bucket_start": CASE_DECISIONS[case].isoformat()}]
    elif defect == "malformed_bucket":
        row["entry_bucket"] = row["entry_bucket"].replace(":00+00:00", ":01+00:00")
    elif defect == "wrong_decision":
        row["signal_interval_end"] = (CASE_DECISIONS[case] + timedelta(minutes=5)).isoformat()
    elif defect == "cutoff_censored":
        row.update(state="OPEN", reason="IS_CUTOFF_OPEN")
    elif defect == "invented_fill":
        row["exit_price"] = "89500"

    saved[lane] = _rebind(envelope)
    if defect == "bad_hash":
        envelope["scenario_result_id"] = "invalid"
        saved[lane] = canonical(envelope)
    if defect == "missing_lane":
        del saved[lane]
    if defect == "wrong_lane":
        saved[lane] = saved[REFERENCE]
    with pytest.raises(FixtureWithheld, match="^EXPLORER_FIXTURE_WITHHELD$"):
        project_fictional_decision(saved, oracle, CASE_DECISIONS[case])


def test_opaque_source_identity_changes_do_not_change_the_view():
    saved, oracle = fixture_documents("S02")
    decision = CASE_DECISIONS["S02"]
    original = project_fictional_decision(saved, oracle, decision)
    oracle_data = _decode_canonical(oracle)
    del oracle_data["oracle_id"]
    oracle_data["source_content_hash"] = "fictional-different-full-source-hash"
    oracle_data["oracle_id"] = config_hash({"domain": ORACLE_SCHEMA, "evidence": oracle_data})
    for lane, raw in saved.items():
        envelope = _decode_canonical(raw)
        envelope["manifest"]["source"]["content_hash"] = oracle_data["source_content_hash"]
        saved[lane] = _rebind(envelope)
    assert project_fictional_decision(saved, canonical(oracle_data), decision) == original


def test_oos_selection_is_rejected():
    saved, oracle = fixture_documents()
    with pytest.raises(FixtureWithheld, match="^EXPLORER_FIXTURE_WITHHELD$"):
        project_fictional_decision(saved, oracle, IS_END)
