"""Fictional population coverage boundaries; representative contract stays frozen."""

import json
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

import pytest

from signalforge.explorer.contracts import IS_END, AdapterUnavailable, Lanes
from signalforge.explorer.population_context import context
from signalforge.explorer.scope import utc

ROOT = Path(__file__).resolve().parents[3]


def fixture():
    packet = json.loads((ROOT / "tests/fixtures/sf367/chart-v1.json").read_text())
    return packet["decision_id"], packet["chart"]["view"]["lanes"]


def test_early_terminal_and_lane_maximum_ignore_prospective_boundaries():
    decision, lanes = fixture()
    lane = lanes["REFERENCE_RAW"]["BTC_OHLC_PATH_V1"]
    lane["terminal_event_bucket"] = lane["exit_bucket"] = (
        utc(decision) + timedelta(minutes=7)
    ).isoformat()
    lane["strategy_cutoff_boundary"] = (utc(decision) + timedelta(minutes=300)).isoformat()
    left, right, count = context(decision, Lanes.model_validate(lanes))
    assert utc(left) == utc(decision) - timedelta(minutes=5)
    assert utc(right) == utc(decision) + timedelta(minutes=8)
    assert count == 13


def test_blocked_minimum_and_exact_120_limit():
    decision, lanes = fixture()
    blocked = lanes["ADVERSE_RAW"]["BTC_OLHC_PATH_V1"]
    only_blocked = {
        profile: {path: deepcopy(blocked) for path in paths} for profile, paths in lanes.items()
    }
    assert context(decision, Lanes.model_validate(only_blocked))[2] == 6
    lane = lanes["REFERENCE_RAW"]["BTC_OHLC_PATH_V1"]
    lane["terminal_event_bucket"] = lane["exit_bucket"] = (
        utc(decision) + timedelta(minutes=114)
    ).isoformat()
    assert context(decision, Lanes.model_validate(lanes))[2] == 120
    lane["terminal_event_bucket"] = lane["exit_bucket"] = (
        utc(decision) + timedelta(minutes=115)
    ).isoformat()
    with pytest.raises(AdapterUnavailable):
        context(decision, Lanes.model_validate(lanes))


def test_exclusive_is_end_and_oos_terminal_opening_are_distinct():
    decision, lanes = fixture()
    at = IS_END - timedelta(minutes=5)
    for paths in lanes.values():
        for lane in paths.values():
            for field in (
                "entry_bucket",
                "exit_bucket",
                "terminal_event_bucket",
                "valid_until_boundary",
            ):
                if lane.get(field):
                    lane[field] = (at + (utc(lane[field]) - utc(decision))).isoformat()
    assert utc(context(at.isoformat(), Lanes.model_validate(lanes))[1]) == IS_END
    lane = lanes["REFERENCE_RAW"]["BTC_OHLC_PATH_V1"]
    lane["terminal_event_bucket"] = lane["exit_bucket"] = IS_END.isoformat()
    with pytest.raises(AdapterUnavailable):
        context(at.isoformat(), Lanes.model_validate(lanes))
