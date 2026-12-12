"""Independent fictional count and cutoff oracles for the private inventory."""

from copy import deepcopy
from datetime import timedelta

import pytest

from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable
from signalforge.explorer.inventory import decision_inventory
from signalforge.explorer.scope import LANES
from signalforge.research.sf308_science_v2 import ScienceEvidenceBlocked


def _row(key, oid, state, reason, terminal, entry=None, exit_=None):
    return {
        "opportunity_id": oid,
        "signal_interval_end": key.isoformat(),
        "signal_interval_start": (key - timedelta(minutes=5)).isoformat(),
        "state": state,
        "reason": reason,
        "terminal_event_bucket": terminal.isoformat(),
        "entry_bucket": entry.isoformat() if entry is not None else None,
        "exit_bucket": exit_.isoformat() if exit_ is not None else None,
    }


def _fixture():
    a = IS_START + timedelta(minutes=5)
    b = a + timedelta(minutes=5)
    c = b + timedelta(minutes=10)
    d = IS_END - timedelta(minutes=5)
    e = IS_END
    oracle = {key.isoformat() for key in (a, b, c, d, e)}
    lanes = {}
    for lane in LANES:
        reason = "TARGET" if lane[1] == "REFERENCE_RAW" else "STOP"
        rows = [
            _row(a, "first", "CLOSED", reason, b + timedelta(minutes=1),
                 a, b + timedelta(minutes=1)),
            _row(c, "expired", "EXPIRED", "VALIDITY_WINDOW_END",
                 c + timedelta(minutes=5)),
            _row(d, "censored", "CLOSED", "TARGET", e + timedelta(minutes=1),
                 d, e + timedelta(minutes=1)),
        ]
        blocked = [
            {"interval_start": a.isoformat(), "interval_end": b.isoformat(),
             "blocking_opportunity_id": "first", "blocking_state": "OPEN"},
            {"interval_start": d.isoformat(), "interval_end": e.isoformat(),
             "blocking_opportunity_id": "censored", "blocking_state": "OPEN"},
        ]
        lanes[lane] = {"outcomes": rows, "blocked_decisions": blocked}
    return lanes, oracle


def test_handwritten_populations_and_determinism():
    lanes, oracle = _fixture()
    result = decision_inventory(lanes, oracle)
    assert result["unique_actionable"] == 5
    assert result["exact_split_decisions"] == 1
    assert result["lifecycle_candidates_not_chart_qualified"] == 3
    assert result["execution_valid"] is False
    for scenario in result["scenarios"]:
        assert scenario["actionable"] == 5
        assert scenario["created"] == 3
        assert scenario["blocked"] == 2
        assert scenario["completed_modeled"] == 1
        assert scenario["expired"] == 1
        assert scenario["censored"] == 1
        assert scenario["unsupported"] == 0
        reference = scenario["profile"] == "REFERENCE_RAW"
        assert scenario["target"] == int(reference)
        assert scenario["stop"] == int(not reference)
    reordered = deepcopy(lanes)
    for saved in reordered.values():
        saved["outcomes"].reverse()
        saved["blocked_decisions"].reverse()
    assert decision_inventory(reordered, oracle) == result


def test_oos_continuation_does_not_change_inventory():
    lanes, oracle = _fixture()
    alternative = deepcopy(lanes)
    for saved in alternative.values():
        row = saved["outcomes"][-1]
        row["reason"] = "STOP"
        row["terminal_event_bucket"] = (IS_END + timedelta(days=1)).isoformat()
        row["exit_bucket"] = row["terminal_event_bucket"]
        row["r"] = "-999.999"
    assert decision_inventory(lanes, oracle) == decision_inventory(alternative, oracle)


def test_empty_inventory_is_explicit_zero():
    lanes = {lane: {"outcomes": [], "blocked_decisions": []} for lane in LANES}
    result = decision_inventory(lanes, set())
    assert result["unique_actionable"] == 0
    assert result["lifecycle_candidates_not_chart_qualified"] == 0
    assert all(row["actionable"] == 0 for row in result["scenarios"])


@pytest.mark.parametrize("defect", ["missing_lane", "duplicate", "missing", "oos", "wrong_blocker"])
def test_invalid_cohorts_are_denied(defect):
    lanes, oracle = _fixture()
    lane = sorted(lanes)[0]
    if defect == "missing_lane":
        del lanes[lane]
    elif defect == "duplicate":
        lanes[lane]["outcomes"].append(lanes[lane]["outcomes"][0])
    elif defect == "missing":
        lanes[lane]["blocked_decisions"].pop()
    elif defect == "oos":
        oracle.add((IS_END + timedelta(minutes=5)).isoformat())
    else:
        lanes[lane]["blocked_decisions"][0]["blocking_state"] = "ARMED"
    with pytest.raises((AdapterUnavailable, ScienceEvidenceBlocked)):
        decision_inventory(lanes, oracle)


def test_exact_split_terminal_is_censored():
    lanes, oracle = _fixture()
    for saved in lanes.values():
        row = saved["outcomes"][-1]
        row["terminal_event_bucket"] = IS_END.isoformat()
        row["exit_bucket"] = IS_END.isoformat()
    result = decision_inventory(lanes, oracle)
    assert all(row["censored"] == 1 for row in result["scenarios"])


def test_unsupported_state_is_not_a_trade_or_chart_candidate():
    lanes, oracle = _fixture()
    for saved in lanes.values():
        saved["outcomes"][1]["state"] = "REJECTED"
        saved["outcomes"][1]["reason"] = "UNSUPPORTED"
    result = decision_inventory(lanes, oracle)
    assert result["lifecycle_candidates_not_chart_qualified"] == 2
    assert all(row["unsupported"] == 1 and row["completed_modeled"] == 1
               for row in result["scenarios"])
