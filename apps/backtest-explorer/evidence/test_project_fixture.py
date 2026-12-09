"""Exercise the saved-byte adapter without running a strategy or reading evidence."""

import json
from pathlib import Path

import pytest
from project_fixture import IS_END, FixtureWithheld, project_fictional_decision
from synthetic_fixture import DECISION, canonical, fixture_documents

from signalforge.research.scenario_reportability import _decode_canonical, _identity

ADVERSE = ("BTC_OLHC_PATH_V1", "ADVERSE_RAW")
REFERENCE = ("BTC_OHLC_PATH_V1", "REFERENCE_RAW")


def test_projection_matches_the_frontend_fixture():
    saved, oracle = fixture_documents()
    actual = project_fictional_decision(saved, oracle, DECISION)
    fixture = Path(__file__).resolve().parents[1] / "src/signalforge/f1-saved-projection.json"
    assert actual == json.loads(fixture.read_text())
    for lane in actual["lanes"]["ADVERSE_RAW"].values():
        assert lane == {"state": "BLOCKED", "blocking_state": "OPEN"}
    assert "fixture-earlier" not in json.dumps(actual)


@pytest.mark.parametrize(
    "defect", ["out_of_window", "blocker", "missing_lane", "wrong_lane", "bad_hash", "historical"]
)
def test_rejects_inconsistent_or_out_of_scope_saved_bytes(defect):
    saved, oracle = fixture_documents()
    envelope = _decode_canonical(saved[ADVERSE])
    result = envelope["result"]
    if defect == "out_of_window":
        result["outcomes"][0]["exit_bucket"] = IS_END.isoformat()
    elif defect == "blocker":
        result["blocked_decisions"][0]["blocking_state"] = "ARMED"
    elif defect == "historical":
        envelope["manifest"]["source"]["historical_lineage"] = {}
    envelope["scenario_result_id"] = _identity({"domain": "scenario-result-v2", "result": result})
    if defect == "bad_hash":
        envelope["scenario_result_id"] = "invalid"
    saved[ADVERSE] = canonical(envelope)
    if defect == "missing_lane":
        del saved[ADVERSE]
    if defect == "wrong_lane":
        saved[ADVERSE] = saved[REFERENCE]
    with pytest.raises(FixtureWithheld, match="^EXPLORER_FIXTURE_WITHHELD$"):
        project_fictional_decision(saved, oracle, DECISION)


def test_oos_selection_is_rejected():
    saved, oracle = fixture_documents()
    with pytest.raises(FixtureWithheld):
        project_fictional_decision(saved, oracle, IS_END)
