"""SF-308 v2 fictional-only source re-execution and decision-oracle regression."""
from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from test_scenario_execution import _request, _runner, _source, _t1_fixture

from signalforge.config.identity import canonical_config_json, config_hash
from signalforge.research.historical_execution import HistoricalBarExecutionRunner
from signalforge.research.scenario_report_evidence import (
    write_source_quality_evidence,
    write_strict_reference_evidence,
)
from signalforge.research.scenario_reportability import _decode_canonical
from signalforge.research.sf308_science_v2 import (
    ScienceEvidenceBlocked,
    actionable_decision_oracle,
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
