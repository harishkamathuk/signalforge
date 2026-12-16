"""Frozen BTC validity and no-fill economics at the authentic wire boundary."""

import json
from datetime import timedelta
from decimal import Decimal

import pytest
from explorer_fixtures import DECISION, EARLIER, chart, lanes, scope, view_bytes

from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable, AuthenticView
from signalforge.explorer.projection import project_approved_decision
from signalforge.research.sf308_science_v2 import cross_lane_decision_causes


def when(offset: int) -> str:
    return (DECISION + timedelta(minutes=offset)).isoformat()


def wire():
    """Extend only fictional chart context so invalid windows still fit the chart."""
    data = json.loads(view_bytes())
    last = data["candles"][-1]
    for offset in range(7, 12):
        data["candles"].append({**last, "bucket_start": when(offset)})
    return data


@pytest.mark.parametrize("patch", [
    {"valid_until_boundary": when(0), "terminal_event_bucket": when(0)},
    {"valid_until_boundary": when(10), "terminal_event_bucket": when(10)},
    {"terminal_event_bucket": when(4)},
    {"terminal_event_bucket": when(6)},
    {"strategy_cutoff_boundary": when(2)},
    {"reason": "PRE_ENTRY_INVALIDATION", "terminal_event_bucket": when(2),
     "strategy_cutoff_boundary": when(2)},
    {"reason": "STRATEGY_CUTOFF", "terminal_event_bucket": when(2),
     "strategy_cutoff_boundary": when(2)},
    {"modeled_target_price": {"status": "SAVED", "value": "101.5"}},
    {"modeled_target_price": {"status": "UNAVAILABLE", "reason_code": "NOT_PERSISTED"}},
])
def test_expired_denies_contradictions(patch):
    data = wire()
    data["lanes"]["REFERENCE_RAW"]["BTC_OLHC_PATH_V1"].update(patch)
    with pytest.raises(ValueError):
        AuthenticView.model_validate(data)


@pytest.mark.parametrize("patch", [
    {},
    {"strategy_cutoff_boundary": when(5)},
    {"strategy_cutoff_boundary": when(6)},
    {"reason": "PRE_ENTRY_INVALIDATION", "terminal_event_bucket": when(1),
     "strategy_cutoff_boundary": when(2)},
    {"modeled_target_price": {"status": "WITHHELD", "reason_code": "NOT_APPROVED"}},
])
def test_valid_expired_setup_retains_stop(patch):
    data = wire()
    data["lanes"]["REFERENCE_RAW"]["BTC_OLHC_PATH_V1"].update(patch)
    view = AuthenticView.model_validate(data)
    expired = view.lanes.REFERENCE_RAW.BTC_OLHC_PATH_V1
    assert expired.modeled_stop_price.value == "99"
    assert expired.modeled_target_price.status in ("NOT_APPLICABLE", "WITHHELD")


def test_filled_position_may_close_after_validity_and_cutoff():
    data = wire()
    lane = data["lanes"]["REFERENCE_RAW"]["BTC_OHLC_PATH_V1"]
    lane.update(strategy_cutoff_boundary=when(1), exit_bucket=when(7),
                terminal_event_bucket=when(7))
    assert AuthenticView.model_validate(data)
    lane["entry_bucket"] = when(1)
    with pytest.raises(ValueError):
        AuthenticView.model_validate(data)


def test_closed_rejects_extended_validity():
    data = wire()
    data["lanes"]["REFERENCE_RAW"]["BTC_OHLC_PATH_V1"]["valid_until_boundary"] = when(10)
    with pytest.raises(ValueError):
        AuthenticView.model_validate(data)


@pytest.mark.parametrize("disclose", [True, False])
def test_projection_rejects_expired_target_even_if_withheld(disclose):
    saved = lanes()
    causes = cross_lane_decision_causes(
        saved, {EARLIER.isoformat(), DECISION.isoformat()}, is_start=IS_START, oos_start=IS_END,
    )
    saved[("BTC_OLHC_PATH_V1", "REFERENCE_RAW")]["outcomes"][1]["modeled_target_price"] = (
        Decimal("101.5")
    )
    approved = scope()
    if not disclose:
        permissions = [
            p.model_copy(update={"fields": [f for f in p.fields if f != "modeled_target_price"]})
            for p in approved.disclosure.lanes
        ]
        approved = approved.model_copy(update={
            "disclosure": approved.disclosure.model_copy(update={"lanes": permissions}),
        })
    with pytest.raises(AdapterUnavailable):
        project_approved_decision(saved, causes[DECISION.isoformat()], chart(), approved)
