"""SF-308 v2 fictional-only source re-execution and decision-oracle regression."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from test_scenario_execution import (
    MINUTES,
    START,
    _request,
    _runner,
    _sf283_roundtrip,
    _source,
    _t1_fixture,
)

from signalforge.config.identity import canonical_config_json, config_hash
from signalforge.research.historical_execution import (
    HistoricalBarExecutionRunner,
    HistoricalExecutionAssumptionProfile,
)
from signalforge.research.prospective_saved_verifier import (
    EvidenceBlocked,
    verify_scenario_v2_saved_structure,
    verify_v2_structure,
)
from signalforge.research.scenario_execution import ScenarioAssumptionSet
from signalforge.research.scenario_report_evidence import (
    write_source_quality_evidence,
    write_strict_reference_evidence,
)
from signalforge.research.scenario_reportability import _decode_canonical
from signalforge.research.sf308_is_comparison import _population
from signalforge.research.sf308_is_economic_report import _is_pair
from signalforge.research.sf308_science_v2 import (
    ScienceEvidenceBlocked,
    actionable_decision_oracle,
    cross_lane_decision_causes,
    verify_actionable_partition,
    verify_fictional_science_sources,
)
from signalforge.research.strict_reference_producer import produce_strict_reference_evidence


def _fictional_bytes(
    tmp_path: Path, *, source_override: object | None = None,
) -> tuple[object, dict[str, bytes], object]:
    source = _source() if source_override is None else source_override
    request = _request(source)
    runner = _runner(251)
    result = runner.run_verified(request)
    quality = tmp_path / "source-quality.json"
    strict = tmp_path / "strict-reference.json"
    saved = tmp_path / "scenario-result.json"
    write_source_quality_evidence(request, result, quality)
    write_strict_reference_evidence(
        result,
        request,
        strict,
        assessed_intervals=tuple(
            bar.interval.start for bar in source.dataset.bars
            if request.is_start <= bar.interval.start < request.measured_end
        ),
        ambiguous_intervals=(),
        producer_id="synthetic-independent-strict-diagnostic-v1",
    )
    result.write_reportable_new(
        saved, source_companion=quality, strict_companion=strict,
    )
    return request, {
        "saved_result": saved.read_bytes(),
        "source_quality": quality.read_bytes(),
        "strict_reference": strict.read_bytes(),
        "oracle": actionable_decision_oracle(request, registry=runner._registry),
    }, runner._registry


def test_independently_reconstructed_actionable_decisions_and_modeled_events(
    tmp_path: Path,
) -> None:
    request, evidence, registry = _fictional_bytes(tmp_path)
    record = _decode_canonical(evidence["oracle"])
    assert len(record["actionable_5m_decision_ends"]) == 1
    assert len(record["visited_5m_decision_ends"]) == 1
    verify_fictional_science_sources(request, registry=registry, **evidence)



@pytest.mark.parametrize("mutation", [
    "missing_strict", "contradictory_strict", "unqualified_source",
    "incomplete_saved_ledger",
])
def test_scenario_v2_saved_gate_preserves_all_non_strict_science_checks(
    tmp_path: Path, mutation: str,
) -> None:
    """A relaxed strict completeness gate is not a general evidence bypass."""
    _request_value, evidence, _registry = _fictional_bytes(tmp_path)
    if mutation == "missing_strict":
        evidence["strict_reference"] = b""
    elif mutation == "contradictory_strict":
        evidence["strict_reference"] = b"{}\\n"
    elif mutation == "unqualified_source":
        evidence["source_quality"] = b"{}\\n"
    else:
        envelope = _decode_canonical(evidence["saved_result"])
        result = envelope["result"]
        assert isinstance(result, dict)
        result["outcomes"] = []
        result["event_count"] = 0
        envelope["scenario_result_id"] = config_hash({
            "domain": "scenario-result-v2", "result": result,
        })
        evidence["saved_result"] = (canonical_config_json(envelope) + "\\n").encode()
    with pytest.raises(EvidenceBlocked):
        verify_scenario_v2_saved_structure(
            evidence["saved_result"],
            evidence["source_quality"],
            evidence["strict_reference"],
        )



def test_altered_actionable_oracle_fails_closed(tmp_path: Path) -> None:
    request, evidence, registry = _fictional_bytes(tmp_path)
    record = _decode_canonical(evidence["oracle"])
    record["actionable_5m_decision_ends"] = []
    evidence["oracle"] = (canonical_config_json(record) + "\n").encode()
    with pytest.raises(ScienceEvidenceBlocked, match="SF308_SCIENCE_WITHHELD"):
        verify_fictional_science_sources(request, registry=registry, **evidence)


def test_model_crossing_inconsistent_with_source_is_rejected(
    tmp_path: Path,
) -> None:
    request, evidence, registry = _fictional_bytes(tmp_path)
    saved = _decode_canonical(evidence["saved_result"])
    result = saved["result"]
    assert isinstance(result, dict)
    # Forge a self-consistent new canonical v2 saved result identity, but a
    # trace which cannot be reproduced from the authenticated source bars.
    result["event_count"] += 1
    saved["scenario_result_id"] = config_hash({
        "domain": "scenario-result-v2", "result": result,
    })
    evidence["saved_result"] = (canonical_config_json(saved) + "\n").encode()
    with pytest.raises(ScienceEvidenceBlocked, match="SF308_SCIENCE_WITHHELD"):
        verify_fictional_science_sources(request, registry=registry, **evidence)


def test_absent_strict_companion_and_oracle_are_denied(tmp_path: Path) -> None:
    request, evidence, registry = _fictional_bytes(tmp_path)
    for field in ("strict_reference", "oracle"):
        modified = dict(evidence)
        modified[field] = b""
        with pytest.raises(ScienceEvidenceBlocked, match="SF308_SCIENCE_WITHHELD"):
            verify_fictional_science_sources(request, registry=registry, **modified)


def test_omitted_saved_action_rejected_by_oracle_before_runner_replay(
    tmp_path: Path,
) -> None:
    request, evidence, _registry = _fictional_bytes(tmp_path)
    saved = _decode_canonical(evidence["saved_result"])
    result = saved["result"]
    assert isinstance(result, dict)
    assert len(result["outcomes"]) == 1
    # Delete the genuine saved decision and re-derive internally consistent
    # aggregate bookkeeping and the canonical scenario-result-v2 identity.
    result["outcomes"] = []
    result["event_count"] = 0
    saved["scenario_result_id"] = config_hash({
        "domain": "scenario-result-v2", "result": result,
    })
    oracle = _decode_canonical(evidence["oracle"])
    with pytest.raises(ScienceEvidenceBlocked, match="SF308_SCIENCE_WITHHELD"):
        verify_actionable_partition(result, oracle, request)


def test_m1_fabricated_stop_crossing_denied_after_rehash(
    tmp_path: Path,
) -> None:
    request, evidence, registry = _fictional_bytes(
        tmp_path, source_override=_t1_fixture("S02"),
    )
    saved = _decode_canonical(evidence["saved_result"])
    result = saved["result"]
    assert isinstance(result, dict)
    assert len(result["outcomes"]) == 1
    assert result["outcomes"][0]["reason"] == "TARGET"
    assert any(row["action"] == "TARGET" for row in result["trace"])

    # Forge a different, apparently coherent STOP interpretation. Retain the
    # authentic completed-candle actionable population and rehash the saved
    # result, thereby defeating a hash-only saved-byte consistency check.
    outcome = result["outcomes"][0]
    outcome["reason"] = "STOP"
    outcome["exit_price"] = Decimal("89500")
    outcome["r"] = Decimal("-1")
    for row in result["trace"]:
        if row["action"] == "TARGET":
            row["action"] = "STOP"
            row["to_level"] = Decimal("89500")
            row["modeled_base"] = Decimal("89500")
    saved["scenario_result_id"] = config_hash({
        "domain": "scenario-result-v2", "result": result,
    })
    evidence["saved_result"] = (canonical_config_json(saved) + "\n").encode()
    with pytest.raises(ScienceEvidenceBlocked, match="SF308_SCIENCE_WITHHELD"):
        verify_fictional_science_sources(request, registry=registry, **evidence)


def test_authenticated_strict_early_stop_remains_observational_unknown(
    tmp_path: Path,
) -> None:
    source = _source(overrides={1255: ("100", "105", "98", "100")})
    baseline = _request(source)
    # Put the authentic independent early-stop inside IS, not at its end.
    request = replace(baseline, oos_start=baseline.oos_start + timedelta(minutes=5))
    runner = _runner(251)
    result = runner.run_verified(request)
    quality = tmp_path / "source-quality.json"
    strict = tmp_path / "strict-reference.json"
    saved = tmp_path / "scenario-result.json"
    write_source_quality_evidence(request, result, quality)
    produce_strict_reference_evidence(
        request, result, strict,
        runner=HistoricalBarExecutionRunner(registry=runner._registry),
    )
    strict_doc = _decode_canonical(strict.read_bytes())
    proof = strict_doc["strict_coverage_proof"]
    assert proof["strict_terminated_early"] is True
    assert proof["windows"]["IS"]["eligibility_indeterminate"] > 0
    assert proof["windows"]["IS"]["status"] == "ELIGIBILITY_INDETERMINATE"
    result.write_reportable_new(
        saved, source_companion=quality, strict_companion=strict,
    )
    # The legacy v1 gate remains WITHHELD on genuine independently produced
    # entry-versus-invalidation uncertainty. The separately versioned v2
    # saved structural gate must instead accept the complete modeled trace.
    assert verify_v2_structure(
        saved.read_bytes(), quality.read_bytes(), strict.read_bytes(),
        science_scope="IS",
    ) == "WITHHELD"
    assert verify_scenario_v2_saved_structure(
        saved.read_bytes(), quality.read_bytes(), strict.read_bytes(),
    ) == "COMPLETE"
    # Calling the legacy public API with an unapproved alternative scope
    # must still fail closed; the separate v2 validator is explicit.
    with pytest.raises(EvidenceBlocked):
        verify_v2_structure(
            saved.read_bytes(), quality.read_bytes(), strict.read_bytes(),
            science_scope="SCENARIO_V2_IS",
        )
    # A present, independently authenticated strict UNKNOWN is not a PASS;
    # but it is not itself a veto of fully verified hypothetical model science.
    verify_fictional_science_sources(
        request,
        saved_result=saved.read_bytes(),
        source_quality=quality.read_bytes(),
        strict_reference=strict.read_bytes(),
        oracle=actionable_decision_oracle(request, registry=runner._registry),
        registry=runner._registry,
    )


def test_f1_real_four_lane_created_blocked_causal_reconciliation() -> None:
    # First signal closes in REFERENCE_RAW when the 1m high crosses its
    # lower modeled target. ADVERSE_RAW's wider postfill target remains OPEN,
    # causally blocking the next completed-five-minute actionable signal.
    overrides = {1255: ("100.1", "100.4", "100.05", "100.2")}
    overrides.update({
        offset: ("100.2", "100.3", "100.15", "100.2")
        for offset in range(1256, 1266)
    })
    request = replace(
        _request(_source(overrides=overrides)),
        oos_start=_request(_source()).oos_start + timedelta(minutes=10),
    )
    runner = _runner(251, 252)
    from signalforge.research.sf308_science_v2 import (
        actionable_decision_oracle as oracle_bytes,
    )
    oracle = _decode_canonical(oracle_bytes(request, registry=runner._registry))
    decisions = set(oracle["actionable_5m_decision_ends"])
    assert len(decisions) == 2

    lanes: dict[tuple[str, str], dict[str, object]] = {}
    for path in ("BTC_OHLC_PATH_V1", "BTC_OLHC_PATH_V1"):
        for profile in ("REFERENCE_RAW", "ADVERSE_RAW"):
            variation = replace(
                request,
                assumptions=(
                    ScenarioAssumptionSet.btc_ohlc_path_v1()
                    if path == "BTC_OHLC_PATH_V1"
                    else ScenarioAssumptionSet.btc_olhc_path_v1()
                ),
                profile=(
                    HistoricalExecutionAssumptionProfile.reference_raw()
                    if profile == "REFERENCE_RAW"
                    else HistoricalExecutionAssumptionProfile.adverse_raw()
                ),
            )
            result = runner.run_verified(variation)
            assert result.failure is None
            lanes[(path, profile)] = result.reportable_mapping()
    ledger = cross_lane_decision_causes(
        lanes, decisions, is_start=request.is_start, oos_start=request.oos_start,
    )
    later = sorted(decisions)[-1]
    assert all(
        ledger[later][(path, "REFERENCE_RAW")][0] == "CREATED"
        and ledger[later][(path, "ADVERSE_RAW")][0] == "BLOCKED"
        for path in ("BTC_OHLC_PATH_V1", "BTC_OLHC_PATH_V1")
    )

    # Rehashed ordinary aggregate counts could still balance; require the
    # *specific* saved blocker ID and the lifecycle at the decision boundary.
    for field in ("blocking_opportunity_id", "blocking_state"):
        forged = deepcopy(lanes)
        for path in ("BTC_OHLC_PATH_V1",):
            item = forged[(path, "ADVERSE_RAW")]["blocked_decisions"][0]
            item[field] = (
                "forged-opportunity-id"
                if field == "blocking_opportunity_id" else "ARMED"
            )
        with pytest.raises(ScienceEvidenceBlocked, match="SF308_SCIENCE_WITHHELD"):
            cross_lane_decision_causes(
                forged, decisions, is_start=request.is_start,
                oos_start=request.oos_start,
            )

    # Reassign first and second decision memberships while preserving both
    # aggregate A/B counts and the complete two-decision identity union.
    forged = deepcopy(lanes)
    lane = forged[("BTC_OHLC_PATH_V1", "ADVERSE_RAW")]
    blocker = lane["blocked_decisions"][0]
    opportunity = lane["outcomes"][0]
    old_created_end = opportunity["signal_interval_end"]
    old_blocked_end = blocker["interval_end"]
    opportunity["signal_interval_end"] = old_blocked_end
    blocker["interval_end"] = old_created_end
    assert old_created_end != old_blocked_end
    with pytest.raises(ScienceEvidenceBlocked, match="SF308_SCIENCE_WITHHELD"):
        cross_lane_decision_causes(
            forged, decisions, is_start=request.is_start,
            oos_start=request.oos_start,
        )


def test_f2_future_only_bar_perturbation_preserves_completed_signal_prefix() -> None:
    source = _source()
    changed = _source(overrides={
        1256: ("100", "101", "99", "100.5"),
        1260: ("100.5", "101.5", "99.5", "101"),
    })
    baseline = _request(source)
    altered = _request(changed)
    registry = _runner(251, 252)._registry
    before = _decode_canonical(actionable_decision_oracle(
        baseline, registry=registry,
    ))
    after = _decode_canonical(actionable_decision_oracle(
        altered, registry=registry,
    ))
    assert before["source_content_hash"] != after["source_content_hash"]
    assert before["visited_5m_decision_ends"] == after["visited_5m_decision_ends"]
    assert before["actionable_5m_decision_ends"] == after[
        "actionable_5m_decision_ends"
    ]
    assert len(before["actionable_5m_decision_ends"]) == 1
    assert before["actionable_5m_decision_ends"][0] == baseline.oos_start.isoformat()


def test_f3_admissible_alternative_oos_preserves_is_science(tmp_path: Path) -> None:
    base = _source()
    changed = _source(overrides={
        1256: ("100", "104", "99", "103"),
        1260: ("103", "105", "102", "104"),
    })
    projections: list[dict[str, object]] = []
    for label, src in (("base", base), ("changed", changed)):
        directory = tmp_path / label
        directory.mkdir()
        request, evidence, registry = _fictional_bytes(
            directory, source_override=src,
        )
        verify_fictional_science_sources(
            request, registry=registry, **evidence,
        )
        saved = _decode_canonical(evidence["saved_result"])
        manifest, result = saved["manifest"], saved["result"]
        population, signals = _population(
            result, request.oos_start, request.is_start,
        )
        oracle = _decode_canonical(evidence["oracle"])
        assert signals == set(oracle["actionable_5m_decision_ends"])
        projections.append({
            "population": population,
            "is_science": _is_pair(manifest, result, population),
        })
    # These are private IS-only comparison objects. The source and OOS
    # identities legitimately differ, but the IS science must not.
    assert projections[0] == projections[1]


def _f1_r1_same_minute_legacy_source(
    tmp_path: Path,
) -> tuple[dict[tuple[str, str], dict[str, object]], set[str], str]:
    """Original registered engine and existing detached saved report at t."""
    prices = {
        i: ("100.2", "100.21", "100.1", "100.2")
        for i in range(1255, MINUTES)
    }
    prices[1260] = ("100.2", "105", "100.1", "100.2")
    result, report, *_ = _sf283_roundtrip(
        tmp_path, signals=(251, 252), prices=prices,
    )
    blocked = result.blocked_decisions[0]
    closed = result.outcomes[0]
    assert closed.reason == "TARGET"
    assert closed.state == "CLOSED"
    assert blocked.blocking_opportunity_id == closed.opportunity_id
    assert blocked.interval_end == closed.terminal_event_bucket
    assert blocked.interval_end == START + timedelta(minutes=1260)
    # Legacy saved-only report independently recognises same-minute block.
    assert report["windows"]["IS"]["actionable_blocked_signals"] == 1
    assert report["closed_cohort_reconciliation"]["total_closed"] == 1
    saved = result.reportable_mapping()
    identity = blocked.interval_end.isoformat()
    signals = {
        closed.signal_interval_end.isoformat(),
        identity,
    }
    lanes = {
        (path, profile): deepcopy(saved)
        for path in ("BTC_OHLC_PATH_V1", "BTC_OLHC_PATH_V1")
        for profile in ("REFERENCE_RAW", "ADVERSE_RAW")
    }
    return lanes, signals, identity


def test_f1_r1_close_at_next_bucket_start_still_blocks(
    tmp_path: Path,
) -> None:
    lanes, decisions, instant = _f1_r1_same_minute_legacy_source(tmp_path)
    ledger = cross_lane_decision_causes(
        lanes, decisions,
        is_start=START + timedelta(minutes=1250),
        oos_start=START + timedelta(minutes=1260),
    )
    assert all(
        membership[0] == "BLOCKED" for membership in ledger[instant].values()
    )
    assert all(
        membership[1] == lanes[lane]["outcomes"][0]["opportunity_id"]
        for lane, membership in ledger[instant].items()
    )


def test_f1_r1_validity_window_end_at_same_boundary_never_blocks(
    tmp_path: Path,
) -> None:
    lanes, decisions, instant = _f1_r1_same_minute_legacy_source(tmp_path)
    # At the same t the registered engine expires an ARMED opportunity
    # before evaluating the new completed candle, never after it. Altering
    # the saved cause cannot turn that pre-decision expiry into a blocker.
    forged = deepcopy(lanes)
    prior = forged[("BTC_OHLC_PATH_V1", "REFERENCE_RAW")]["outcomes"][0]
    blocked = forged[("BTC_OHLC_PATH_V1", "REFERENCE_RAW")]["blocked_decisions"][0]
    assert prior["terminal_event_bucket"] == instant
    assert blocked["interval_end"] == instant
    prior["reason"] = "VALIDITY_WINDOW_END"
    with pytest.raises(ScienceEvidenceBlocked, match="SF308_SCIENCE_WITHHELD"):
        cross_lane_decision_causes(
            forged, decisions,
            is_start=START + timedelta(minutes=1250),
            oos_start=START + timedelta(minutes=1260),
        )
