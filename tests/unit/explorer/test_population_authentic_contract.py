"""Authentic-population contract boundaries, using invented identity pins only.

No original research data, database publication or protected execution is used.
"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from signalforge.explorer.artifact import Receipt
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.create_artifact import QUALIFICATION
from signalforge.explorer.population import prepare_authentic_population
from signalforge.explorer.population_cohort import PopulationPins, population_pins_payload
from signalforge.explorer.population_context import (
    ASSURANCE,
    AUTHENTIC_ASSURANCE,
    population_assurance,
)
from signalforge.persistence.research_provenance import OriginalLane


def _lanes() -> tuple[OriginalLane, ...]:
    rows = []
    for i, (path, profile) in enumerate((
        ("BTC_OHLC_PATH_V1", "ADVERSE_RAW"),
        ("BTC_OHLC_PATH_V1", "REFERENCE_RAW"),
        ("BTC_OLHC_PATH_V1", "ADVERSE_RAW"),
        ("BTC_OLHC_PATH_V1", "REFERENCE_RAW"),
    ), start=1):
        rows.append(OriginalLane.model_validate({
            "path": path,
            "profile": profile,
            "run_id": f"{i:064x}",
            "result_sha256": "a" * 64,
            "oracle_sha256": "b" * 64,
            "custody_sha256": "c" * 64,
        }))
    return tuple(rows)


def _pins() -> dict[str, object]:
    return {
        "schema_id": "sf367-population-authentic-pins-v1",
        "classification": "AUTHENTIC",
        "study_id": "1" * 64,
        "qualification_id": "2" * 64,
        "authority_sha256": "3" * 64,
        "selection_sha256": "4" * 64,
        "inventory_sha256": "5" * 64,
        "parent_bindings_sha256": "6" * 64,
        "anchor_case": "accepted_case",
        "source_key": "7" * 64,
        "study_provenance_sha256": "8" * 64,
        "manifest_sha256": "9" * 64,
        "lanes": _lanes(),
    }


def test_authentic_pins_require_distinct_version_and_all_original_bindings():
    pins = PopulationPins.model_validate(_pins())
    assert pins.classification == "AUTHENTIC"
    for field, value in (
        ("schema_id", "sf367-population-fictional-pins-v1"),
        ("classification", "FICTIONAL"),
        ("anchor_case", None),
        ("anchor_case", "../retained"),
        ("source_key", None),
        ("study_provenance_sha256", None),
        ("manifest_sha256", None),
    ):
        altered = {**_pins(), field: value}
        with pytest.raises((AdapterUnavailable, ValidationError)):
            PopulationPins.model_validate(altered)


def test_fictional_pins_cannot_carry_authentic_authority():
    raw = {**_pins(), "schema_id": "sf367-population-fictional-pins-v1",
           "classification": "FICTIONAL"}
    for field in ("anchor_case", "source_key", "study_provenance_sha256", "manifest_sha256"):
        raw[field] = None
    assert PopulationPins.model_validate(raw).classification == "FICTIONAL"
    raw["source_key"] = "e" * 64
    with pytest.raises((AdapterUnavailable, ValidationError)):
        PopulationPins.model_validate(raw)


def test_legacy_fictional_pin_bytes_remain_unchanged():
    """Auth-only null fields cannot invalidate existing immutable v1 receipts."""
    raw = {
        **_pins(),
        "schema_id": "sf367-population-fictional-pins-v1",
        "classification": "FICTIONAL",
        "anchor_case": None,
        "source_key": None,
        "study_provenance_sha256": None,
        "manifest_sha256": None,
    }
    pins = PopulationPins.model_validate(raw)
    payload = population_pins_payload(pins)
    assert set(payload) == {
        "schema_id", "classification", "study_id", "qualification_id",
        "authority_sha256", "selection_sha256", "inventory_sha256",
        "parent_bindings_sha256", "lanes",
    }
    assert payload == pins.model_dump(mode="json", exclude={
        "anchor_case", "source_key", "study_provenance_sha256",
        "manifest_sha256",
    })


def test_authentic_assurance_is_not_a_fictional_success_or_bulk_grant():
    assert population_assurance("FICTIONAL") == ASSURANCE
    assert population_assurance("AUTHENTIC") == AUTHENTIC_ASSURANCE
    assert AUTHENTIC_ASSURANCE["adoption"] == "PROPOSED"
    assert AUTHENTIC_ASSURANCE["verification"] == "AUTHENTIC_POPULATION_NOT_VERIFIED"
    assert AUTHENTIC_ASSURANCE["execution_valid"] is False
    with pytest.raises(AdapterUnavailable):
        population_assurance("INVALID")


def test_receipts_cannot_cross_fictional_authentic_authority():
    raw = {
        "schema": "sf367-population-authentic-publication-v1",
        "payload_sha256": "1" * 64,
        "qualification_sha256": "2" * 64,
        "selection_sha256": "3" * 64,
        "creator_revision": "a" * 40,
        "qualification_reference": QUALIFICATION,
        "authority": "SF367_AUTHENTIC_POPULATION_PROPOSED_NONOPERATIVE_V1",
        "provenance": {},
    }
    assert Receipt.model_validate(raw).schema_id == raw["schema"]
    for change in (
        {"authority": "FICTIONAL_SF367_POPULATION_REVIEW_V1"},
        {"schema": "sf367-population-fictional-publication-v1"},
    ):
        with pytest.raises((AdapterUnavailable, ValidationError)):
            Receipt.model_validate({**raw, **change})


def test_authentic_entry_cannot_admit_without_source_parents_or_bulk_process():
    pins = PopulationPins.model_validate(_pins())
    with pytest.raises(AdapterUnavailable):
        # No DB, source root or real bytes are needed for the denial.
        prepare_authentic_population(
            None, None, None, pins, None, None, (),
            revision="a" * 40, authentic_bulk_gate=lambda: None,
            diagnostic_report=Path("/not-used-diagnostic"),
            evidence_report=Path("/not-used-evidence"),
        )


@pytest.mark.parametrize("omitted", [0, 1, 2])
def test_required_original_parent_coverage_rejects_omissions(omitted):
    from types import SimpleNamespace

    from signalforge.explorer.contracts import IS_END, IS_START
    from signalforge.explorer.population import _require_original_parent_coverage
    from signalforge.research.delta_historical_dataset_acquisition import (
        build_sf088_chunk_plan,
    )

    chunks = tuple(
        chunk for chunk in build_sf088_chunk_plan()
        if IS_START <= chunk.start and chunk.end <= IS_END
    )[:3]
    assert len(chunks) == 3
    parents = tuple(
        SimpleNamespace(binding=SimpleNamespace(chunk_identity=chunk.identity))
        for chunk in chunks
    )
    windows = ((chunks[0].start.isoformat(), chunks[-1].end.isoformat()),)
    _require_original_parent_coverage(parents, windows)
    with pytest.raises(AdapterUnavailable):
        _require_original_parent_coverage(
            tuple(parent for i, parent in enumerate(parents) if i != omitted),
            windows,
        )
    _require_original_parent_coverage(parents, ())


@pytest.mark.parametrize("audit", [None, "a" * 64, "b" * 64])
def test_structural_wrapper_preserves_audit_binding(monkeypatch, audit):
    from signalforge.explorer import population_cohort as cohort

    calls = []

    def verify(*args, **kwargs):
        calls.append((args, kwargs))
        return "FICTIONAL_POPULATION_T1_INTERNAL_V1"

    monkeypatch.setattr(cohort, "_verify_v2_structure", verify)
    validator = object()
    blobs = {
        "scenario-result.json": b"result",
        "source-quality.json": b"source",
        "strict-reference.json": b"strict",
    }
    cohort._structural(blobs, validator, historical_audit_sha256=audit)
    assert calls == [(
        (b"result", b"source", b"strict"),
        {"science_scope": "SCENARIO_V2_IS",
         "historical_audit_sha256": audit, "_population": validator},
    )]


def test_structural_wrapper_does_not_suppress_verifier_failure(monkeypatch):
    from signalforge.explorer import population_cohort as cohort

    def deny(*args, **kwargs):
        raise AdapterUnavailable()

    monkeypatch.setattr(cohort, "_verify_v2_structure", deny)
    with pytest.raises(AdapterUnavailable):
        cohort._structural(
            {"scenario-result.json": b"", "source-quality.json": b"",
             "strict-reference.json": b""},
            object(), historical_audit_sha256="a" * 64,
        )


@pytest.mark.parametrize("authentic", [True, False])
def test_cohort_routes_checked_audit_to_both_passes(monkeypatch, authentic):
    """Exercise the actual caller with invented lane metadata and stubbed IO."""
    from types import SimpleNamespace as NS

    from signalforge.explorer import population_cohort as c

    raw = _pins()
    if not authentic:
        raw.update(schema_id="sf367-population-fictional-pins-v1",
                   classification="FICTIONAL", anchor_case=None, source_key=None,
                   study_provenance_sha256=None, manifest_sha256=None)
    pins = PopulationPins.model_validate(raw)
    audit = "d" * 64
    start = "2025-10-31T00:00:00+00:00"
    split = "2026-07-01T00:00:00+00:00"
    finish = c.saved_evidence.OOS_END.isoformat()
    lanes = tuple(NS(name=str(i), policy=p.path, profile=p.profile,
                     components=NS(scenario_result=NS(sha256=p.result_sha256),
                                   actionable_decisions=NS(sha256=p.oracle_sha256)),
                     records=NS(model_dump=lambda: {}))
                  for i, p in enumerate(pins.lanes))
    scope = NS(sets=lanes, source_binding=NS(independent_audit_sha256=audit),
               model_dump=lambda **kw: {}, is_start=start, is_end=split,
               disclosure=NS(lanes=tuple(NS(policy=p.path, profile=p.profile, fields=())
                                         for p in pins.lanes)))
    calls = []
    progress = []
    monkeypatch.setattr(c, "_validate", lambda rows: None)
    monkeypatch.setattr(c, "_digest", lambda rows: pins.inventory_sha256)
    # Distinguish the initial selection digest from subsequent custody digests.
    digests = iter([pins.selection_sha256] + ["c" * 64] * 4)
    monkeypatch.setattr(c, "digest", lambda value: next(digests))
    monkeypatch.setattr(c.saved_evidence, "check_anchors", lambda s: calls.append("anchors"))

    def authenticate(s, lane, reader, used):
        for values in used:
            values.update((lane.name + "a", lane.name + "b"))
        return {"scenario-result.json": lane.name, "actionable-decisions.json": "oracle"}

    monkeypatch.setattr(c.saved_evidence, "authenticate_lane", authenticate)

    class Validator:
        economic_phase = False

        def __init__(self, *args):
            pass

        def decode(self, value):
            if value == "oracle":
                return {"expected_5m_decisions": c.decode_test_number}
            lane = lanes[int(value)]
            assumptions = (c.ScenarioAssumptionSet.btc_ohlc_path_v1()
                           if lane.policy == "BTC_OHLC_PATH_V1"
                           else c.ScenarioAssumptionSet.btc_olhc_path_v1())
            fills = (c.HistoricalExecutionAssumptionProfile.reference_raw()
                     if lane.profile == "REFERENCE_RAW"
                     else c.HistoricalExecutionAssumptionProfile.adverse_raw())
            return {"manifest": {
                "strategy": {"synthetic_fixture_identity":
                             None if authentic else "synthetic-test"},
                "session_and_window": {"is_start": start, "oos_start": split,
                                       "measured_end": finish},
                "assumptions": {**assumptions.mapping(),
                                "semantic_hash": assumptions.semantic_hash},
                "fills": fills.semantic_mapping(),
            }, "result": {"scenario_run_id": pins.lanes[int(value)].run_id, "outcomes": []}}

    from signalforge.explorer.population_canonical import decode

    monkeypatch.setattr(c, "decode_test_number",
                        decode(b'["int","0"]', maximum_bytes=32, check=lambda: None),
                        raising=False)
    monkeypatch.setattr(c, "_IntegratedScope", Validator)
    monkeypatch.setattr(c, "validate_shapes", lambda e: None)
    monkeypatch.setattr(c, "canonical_bytes", lambda v: b"configuration")
    monkeypatch.setattr("signalforge.config.identity.canonical_config_json",
                        lambda v: "configuration")
    monkeypatch.setattr(c.saved_evidence, "_common_identity", lambda *args: ("same", set()))
    monkeypatch.setattr(c.saved_evidence, "_retain_is", lambda *args: {"outcomes": []})
    monkeypatch.setattr(c, "cross_lane_decision_causes", lambda *args, **kw: {})
    monkeypatch.setattr(c, "_structural", lambda raw, validator, **kw: calls.append(
        (validator.economic_phase, kw["historical_audit_sha256"])))
    c.prepare_cohort(scope, None, pins, (), maximum_component_bytes=32,
                     check=lambda: None, progress=lambda *args: progress.append(args))
    expected = audit if authentic else None
    assert calls == ["anchors"] + [(False, expected)] * 4 + [(True, expected)] * 4
    assert progress[-1] == ("IS_NUMERICAL_VALIDATION", 4, 4)
