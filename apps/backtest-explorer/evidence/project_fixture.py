"""Project a bounded fictional saved decision into the Explorer's display contract.

There is deliberately no filesystem reader or historical evidence mode in this
module. Canonical hashes protect fixture consistency, not historical custody.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from signalforge.config.identity import config_hash
from signalforge.research.historical_execution import HistoricalExecutionAssumptionProfile
from signalforge.research.scenario_execution import ScenarioAssumptionSet, ScenarioExecutionManifest
from signalforge.research.scenario_reportability import (
    _decode_canonical,
    _identity,
    _items,
    _map,
    _number,
    _utc,
)
from signalforge.research.sf308_science_v2 import (
    ORACLE_SCHEMA,
    SCIENCE_CONTRACT,
    cross_lane_decision_causes,
)

IS_START = datetime(2025, 10, 31, tzinfo=UTC)
IS_END = datetime(2026, 7, 1, tzinfo=UTC)
PATHS = {
    "BTC_OHLC_PATH_V1": ScenarioAssumptionSet.btc_ohlc_path_v1(),
    "BTC_OLHC_PATH_V1": ScenarioAssumptionSet.btc_olhc_path_v1(),
}
PROFILES = {
    "REFERENCE_RAW": HistoricalExecutionAssumptionProfile.reference_raw(),
    "ADVERSE_RAW": HistoricalExecutionAssumptionProfile.adverse_raw(),
}
MAX_DOCUMENT_BYTES = 256 * 1024
FIXTURE_CASES = {
    "synthetic-atlas-s02": "S02",
    "synthetic-atlas-s01": "S01",
    "synthetic-atlas-f1": "F1",
}

# The browser receives only these fixed reason codes, never arbitrary saved text.
TERMINAL_REASONS = {
    "CLOSED": {"STOP", "TARGET"},
    "EXPIRED": {"PRE_ENTRY_INVALIDATION", "VALIDITY_WINDOW_END"},
}
PRICE_FIELDS = ("entry_price", "modeled_stop_price", "modeled_target_price", "exit_price")


class FixtureWithheld(ValueError):
    """The fictional view could not be verified."""


def _require(condition: bool) -> None:
    if not condition:
        raise FixtureWithheld("EXPLORER_FIXTURE_WITHHELD")


def _decode(raw: bytes) -> dict[str, Any]:
    _require(type(raw) is bytes and len(raw) <= MAX_DOCUMENT_BYTES)
    return _decode_canonical(raw)


def _fixture_id(value: object) -> bool:
    return isinstance(value, str) and value.startswith("synthetic-") and len(value) > 10


def _bucket(value: object) -> datetime:
    bucket = _utc(value)
    _require(value == bucket.isoformat() and IS_START <= bucket < IS_END)
    return bucket


def _result(raw: bytes, path: str, profile: str, oracle: dict[str, Any]) -> dict[str, Any]:
    envelope = _decode(raw)
    _require(set(envelope) == {"manifest", "result", "scenario_result_id"})
    manifest = _map(envelope["manifest"], "manifest")
    result = _map(envelope["result"], "result")
    source = _map(manifest.get("source"), "source")
    strategy = _map(manifest.get("strategy"), "strategy")
    mode = _map(manifest.get("mode_and_schema"), "mode")
    implementation = _map(manifest.get("implementation"), "implementation")
    windows = _map(manifest.get("session_and_window"), "windows")
    expected = PATHS[path]
    _require(
        "admission_contract" not in mode
        and "historical_lineage" not in source
        and _fixture_id(source.get("source_diagnostic_id"))
        and source["source_diagnostic_id"] == oracle["source_diagnostic_id"]
        and _fixture_id(strategy.get("synthetic_fixture_identity"))
        and strategy["synthetic_fixture_identity"] == oracle["synthetic_fixture_identity"]
        and source.get("dataset_id") == oracle["source_dataset_id"]
        and source.get("content_hash") == oracle["source_content_hash"]
        and strategy.get("id") == oracle["strategy_id"]
        and strategy.get("version") == oracle["strategy_version"]
        and strategy.get("config_hash") == oracle["strategy_config_hash"]
        and strategy.get("engine_calculation_version") == oracle["engine_calculation_version"]
        and implementation.get("revision") == oracle["repository_revision"]
        and _utc(windows.get("is_start")) == IS_START
        and _utc(windows.get("oos_start")) == IS_END
        and manifest.get("assumptions")
        == {**expected.mapping(), "semantic_hash": expected.semantic_hash}
        and manifest.get("fills") == PROFILES[profile].semantic_mapping()
        and mode.get("simulator") == expected.calculation_version
        and result.get("schema_version") == "scenario-result-v2"
        and result.get("report_contract") == "sf283-contained-gross-r-v1"
        and result.get("mode") == "SCENARIO_RESEARCH"
        and result.get("certainty") == "SCENARIO_CONDITIONED"
        and result.get("execution_valid") is False
        and result.get("scenario_run_id") == ScenarioExecutionManifest(manifest).run_id
        and envelope["scenario_result_id"]
        == _identity({"domain": "scenario-result-v2", "result": result})
    )
    # This fixture path accepts a pre-bounded slice only. It never scans a
    # historical mixed-window container to find the rows eligible for display.
    for row in _items(result.get("outcomes"), "outcomes"):
        start = _bucket(row.get("signal_interval_start"))
        end = _bucket(row.get("signal_interval_end"))
        _require(
            row.get("certainty") == "SCENARIO_CONDITIONED"
            and end.minute % 5 == 0
            and end - start == timedelta(minutes=5)
        )
        for field in (
            "entry_bucket",
            "exit_bucket",
            "attempted_entry_bucket",
            "terminal_event_bucket",
            "valid_until_boundary",
            "strategy_cutoff_boundary",
        ):
            if row.get(field) is not None:
                _bucket(row[field])
    for row in _items(result.get("blocked_decisions"), "blocked_decisions"):
        _bucket(row.get("interval_start"))
        _bucket(row.get("interval_end"))
    _require(
        result.get("trace") == []
        and type(result.get("oos_observed")) is int
        and result["oos_observed"] == 0
    )
    return result


def _project_lane(
    result: dict[str, Any], decision: datetime, cause: tuple[str, str | None], profile: str
) -> dict[str, object]:
    membership, opportunity = cause
    if membership == "BLOCKED":
        blocked = next(
            row for row in result["blocked_decisions"] if _utc(row["interval_end"]) == decision
        )
        return {
            "membership": membership,
            "state": "BLOCKED",
            "reason": "ACTIVE_SETUP_BLOCKED",
            "blocking_state": blocked["blocking_state"],
        }
    row = next(row for row in result["outcomes"] if row["opportunity_id"] == opportunity)
    state, reason = row["state"], row["reason"]
    _require(row.get("certainty") == "SCENARIO_CONDITIONED")
    _require(reason in TERMINAL_REASONS.get(state, set()))
    start = _bucket(row.get("signal_interval_start"))
    terminal = _bucket(row.get("terminal_event_bucket"))
    _require(decision - start == timedelta(minutes=5) and terminal >= decision)
    for field in PRICE_FIELDS:
        _require(field in row)
        if row[field] is not None:
            _require(_number(row[field]) > 0)
    if state == "CLOSED":
        entry, exit_ = _bucket(row.get("entry_bucket")), _bucket(row.get("exit_bucket"))
        _require(decision <= entry <= exit_ == terminal)
        # Complete saved economics are mandatory even when this view withholds
        # adverse numbers. That distinction prevents a partial CLOSED row passing.
        entry_price, stop, target, exit_price = (_number(row[field]) for field in PRICE_FIELDS)
        gross_r = _number(row["r"])
        # Constrain presentation-size decimals before fixed-point formatting.
        for number in (entry_price, stop, target, exit_price, gross_r):
            _require(len(number.as_tuple().digits) <= 40 and abs(number.adjusted()) <= 40)
        _require(stop < entry_price < target)
        if reason == "TARGET":
            _require(exit_price > entry_price and gross_r > 0)
            if profile == "REFERENCE_RAW":
                _require(exit_price == target)
        else:
            _require(exit_price <= stop and gross_r < 0)
            if profile == "REFERENCE_RAW":
                _require(exit_price == stop)
    else:
        _require(all(row[k] is None for k in (*PRICE_FIELDS, "entry_bucket", "exit_bucket", "r")))
        _require(row.get("attempted_entry_bucket") is None)
    disclose = state == "CLOSED" and profile == "REFERENCE_RAW"
    return {
        "membership": membership,
        "state": state,
        "reason": reason,
        "terminal_bucket": terminal.isoformat(),
        "entry_bucket": row["entry_bucket"],
        "exit_bucket": row["exit_bucket"],
        "economics": "SAVED"
        if disclose
        else "WITHHELD_ADVERSE"
        if state == "CLOSED"
        else "NO_FILL",
        **{
            key: format(_number(row[key]), "f") if disclose else None
            for key in (*PRICE_FIELDS, "r")
        },
    }


def project_fictional_decision(
    saved_results: dict[tuple[str, str], bytes],
    oracle_bytes: bytes,
    decision_end: datetime,
) -> dict[str, object]:
    """Accept exact canonical scenario-result and actionable-oracle fixture bytes."""
    try:
        oracle = _decode(oracle_bytes)
        oracle_id = oracle.pop("oracle_id")
        _require(
            oracle["schema_version"] == ORACLE_SCHEMA
            and oracle["science_contract"] == SCIENCE_CONTRACT
            and _fixture_id(oracle["synthetic_fixture_identity"])
            and _fixture_id(oracle["source_diagnostic_id"])
            and _utc(oracle["is_start"]) == IS_START
            and _utc(oracle["oos_start"]) == IS_END
            and oracle_id == config_hash({"domain": ORACLE_SCHEMA, "evidence": oracle})
        )
        case = FIXTURE_CASES[oracle["synthetic_fixture_identity"]]
        for field in (
            "source_dataset_id",
            "source_content_hash",
            "strategy_id",
            "strategy_version",
            "strategy_config_hash",
            "engine_calculation_version",
            "repository_revision",
        ):
            _require(isinstance(oracle[field], str) and bool(oracle[field]))
        end = _bucket(decision_end.isoformat())
        _require(end.minute % 5 == 0 and end - timedelta(minutes=5) >= IS_START)
        actionable = oracle["actionable_5m_decision_ends"]
        _require(type(actionable) is list and all(isinstance(value, str) for value in actionable))
        buckets = [_bucket(value) for value in actionable]
        _require(all(bucket.minute % 5 == 0 and bucket > IS_START for bucket in buckets))
        decisions = {bucket.isoformat() for bucket in buckets}
        key = end.isoformat()
        _require(len(decisions) == len(actionable) and key in decisions)
        _require(set(saved_results) == {(p, f) for p in PATHS for f in PROFILES})
        lanes = {lane: _result(raw, *lane, oracle) for lane, raw in saved_results.items()}
        causes = cross_lane_decision_causes(lanes, decisions, is_start=IS_START, oos_start=IS_END)[
            key
        ]
        return {
            "schema": "signalforge-explorer-fictional-v2",
            "provenance": "FICTIONAL_CANONICAL_PROJECTION",
            "case_id": case,
            "certainty": "SCENARIO_CONDITIONED",
            "execution_valid": False,
            "decision_end": key,
            "lanes": {
                profile: {
                    path: _project_lane(lanes[path, profile], end, causes[path, profile], profile)
                    for path in PATHS
                }
                for profile in PROFILES
            },
        }
    except (
        ValueError,
        KeyError,
        TypeError,
        ArithmeticError,
        AttributeError,
        StopIteration,
        RecursionError,
    ):
        raise FixtureWithheld("EXPLORER_FIXTURE_WITHHELD") from None
