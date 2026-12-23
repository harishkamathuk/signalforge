"""Fictional review proof only; never read original or private evidence."""

from copy import deepcopy
from decimal import Decimal, localcontext
from hashlib import sha256

import pytest
from test_scenario_execution import _sf260_strict_roundtrip

from signalforge.config.identity import canonical_config_json, config_hash
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.population_canonical import canonical_bytes, decode, identity
from signalforge.explorer.population_saved_prototype import verify_fictional_saved_bytes
from signalforge.research.prospective_saved_verifier import verify_scenario_v2_saved_structure
from signalforge.research.scenario_reportability import FUTURE_FIELDS, _decode_canonical


def raw(value):
    return (canonical_config_json(value) + "\n").encode()


def pins(blobs):
    return tuple(sha256(v).hexdigest() for v in blobs)


def verify(blobs, *, expected=None, check=lambda: None):
    calls = []
    verdict = verify_fictional_saved_bytes(
        *blobs, expected_sha256=expected or pins(blobs),
        maximum_component_bytes=max(map(len, blobs)),
        check=check, on_conversion=lambda: calls.append(True),
    )
    return verdict, len(calls)


def rebind(blobs, mutate, *, companions=lambda source, strict: None):
    """Independent fictional producers only; not a source authentication bypass."""
    envelope, source, strict = [_decode_canonical(v) for v in blobs]
    mutate(envelope)
    result = envelope["result"]
    legacy = deepcopy(result)
    legacy["schema_version"] = "scenario-result-v1"
    del legacy["report_contract"], legacy["companion_sha256"]
    legacy["outcomes"] = [
        {k: v for k, v in row.items() if k not in FUTURE_FIELDS} for row in legacy["outcomes"]
    ]
    legacy_id = config_hash({"domain": "scenario-result-v1", "result": legacy})
    for companion in (source, strict):
        companion["scenario_result_v1_id"] = legacy_id
    companions(source, strict)
    source_raw, strict_raw = raw(source), raw(strict)
    result["companion_sha256"] = {
        "source_quality": sha256(source_raw).hexdigest(),
        "strict_reference": sha256(strict_raw).hexdigest(),
    }
    envelope["scenario_result_id"] = config_hash({"domain": "scenario-result-v2", "result": result})
    return raw(envelope), source_raw, strict_raw


@pytest.fixture
def evidence(tmp_path):
    # Existing fictional producers only, with one IS and one OOS opportunity.
    paths = _sf260_strict_roundtrip(tmp_path, signals=(251, 253), prices={
        1255: ("100.2", "100.21", "100.1", "100.2"),
        1256: ("101", "101", "100.9", "101"),
        1265: ("100.2", "100.21", "100.1", "100.2"),
        1266: ("101", "101", "100.9", "101"),
    })
    return tuple(p.read_bytes() for p in paths)


def test_real_fictional_producer_identity_and_legacy_unchanged(evidence):
    assert verify_scenario_v2_saved_structure(*evidence) == "COMPLETE"
    verdict, calls = verify(evidence)
    assert calls > 0
    assert verdict.disposition == "FICTIONAL_POPULATION_T1_PROTOTYPE_V1"
    assert verdict.oos_economics == verdict.full_window_r == verdict.custody == "NOT_VERIFIED"
    for blob in evidence:
        tree = decode(blob, maximum_bytes=len(blob), check=lambda: None)
        assert canonical_bytes(tree) + b"\n" == blob
        assert identity(tree) == config_hash(_decode_canonical(blob))


def test_oos_economic_mutation_noninterference_and_raw_authentication(evidence):
    def mutate(envelope):
        outcome = envelope["result"]["outcomes"][-1]
        assert outcome["state"] == "CLOSED"
        outcome["entry_price"] = Decimal("999999")
        outcome["r"] = Decimal("-123456")
        envelope["result"]["trace"][-1]["to_level"] = Decimal("888888")
    altered = rebind(evidence, mutate)
    with pytest.raises(AdapterUnavailable):
        verify(altered, expected=pins(evidence))
    assert verify(altered) == verify(evidence)
    # The legacy economic verifier still rejects this inconsistent OOS evidence.
    from signalforge.research.prospective_saved_verifier import EvidenceBlocked
    with pytest.raises(EvidenceBlocked):
        verify_scenario_v2_saved_structure(*altered)


def test_no_excluded_numeric_construction_even_for_string_and_integer_economics(
    evidence, monkeypatch,
):
    from signalforge.explorer import population_saved_prototype as prototype

    def mutate(envelope):
        outcome = envelope["result"]["outcomes"][-1]
        outcome["entry_price"] = "DO_NOT_INTERPRET"
        outcome["exit_price"] = 987654321
        outcome["r"] = Decimal("1234567890123456789012345678")
    forbidden = {"DO_NOT_INTERPRET", "987654321", "1234567890123456789012345678"}
    constructor = prototype.Decimal
    def guarded(value):
        assert str(value) not in forbidden
        return constructor(value)
    monkeypatch.setattr(prototype, "Decimal", guarded)
    assert verify(rebind(evidence, mutate)) == verify(evidence)


def test_boundary_crossing_is_censored_without_economic_promotion(tmp_path):
    prices = {i: ("100.2", "100.21", "100.1", "100.2") for i in range(1255, 1261)}
    prices[1261] = ("101", "101", "100.9", "101")
    paths = _sf260_strict_roundtrip(tmp_path, signals=(251,), prices=prices)
    blobs = tuple(p.read_bytes() for p in paths)
    verdict, conversions = verify(blobs)
    assert verdict.lifecycle_dispositions == ("BOUNDARY_CENSORED",)
    assert conversions == 0
    altered = rebind(blobs, lambda e: e["result"]["outcomes"][0].update(
        entry_price="UNVERIFIED_BOUNDARY_VALUE", r=Decimal("98765")))
    assert verify(altered) == (verdict, 0)


def test_expiry_and_blocked_causal_dependency(tmp_path):
    paths = _sf260_strict_roundtrip(
        tmp_path, signals=(251,), split_minute=1270,
        prices={i: ("100.02", "100.05", "100.01", "100.02") for i in range(1255, 1260)},
    )
    blobs = tuple(p.read_bytes() for p in paths)
    verdict, _ = verify(blobs)
    assert verdict.lifecycle_dispositions == ("CONTAINED_IS_CANDIDATE",)
    for row in _decode_canonical(blobs[0])["result"]["outcomes"]:
        assert row["state"] == "EXPIRED" and row["entry_bucket"] is None
        assert row["terminal_event_bucket"] == row["valid_until_boundary"]
    def corrupt(envelope):
        # A fabricated blocker must not be rescued by plausible economics.
        envelope["result"]["blocked_decisions"] = [{
            "interval_start": envelope["result"]["outcomes"][0]["signal_interval_end"],
            "interval_end": envelope["result"]["outcomes"][0]["valid_until_boundary"],
            "blocking_opportunity_id": "NONEXISTENT", "blocking_state": "ARMED",
        }]
        envelope["result"]["blocked_actionable_count"] = 1
    with pytest.raises(AdapterUnavailable):
        verify(rebind(blobs, corrupt))


def test_is_blocked_decision_depends_on_crossing_metadata_not_economics(tmp_path):
    prices = {i: ("100.2", "100.21", "100.1", "100.2") for i in range(1255, 1266)}
    prices[1266] = ("101", "101", "100.9", "101")
    paths = _sf260_strict_roundtrip(
        tmp_path, signals=(251, 252), prices=prices, split_minute=1265,
    )
    blobs = tuple(p.read_bytes() for p in paths)
    saved = _decode_canonical(blobs[0])["result"]
    assert len(saved["blocked_decisions"]) == 1
    assert saved["blocked_decisions"][0]["blocking_state"] == "OPEN"
    verdict, calls = verify(blobs)
    assert verdict.lifecycle_dispositions == ("BOUNDARY_CENSORED",) and calls == 0
    altered = rebind(blobs, lambda e: e["result"]["outcomes"][0].update(
        entry_price="OPAQUE_CROSSING_ENTRY", r=Decimal("-999")))
    assert verify(altered) == (verdict, 0)
    with pytest.raises(AdapterUnavailable):
        verify(rebind(blobs, lambda e: e["result"]["blocked_decisions"][0].update(
            blocking_state="ARMED")))


@pytest.mark.parametrize("change", [
    lambda e: e["result"]["outcomes"][0].update(r=Decimal("123")),
    lambda e: e["result"].update(event_count=999),
    lambda e: e["result"].update(attempted_outcome_count=999),
    lambda e: e["result"]["outcomes"][-1].update(
        opportunity_id=e["result"]["outcomes"][0]["opportunity_id"]),
    lambda e: e["result"]["trace"][-1].update(action="UNKNOWN"),
])
def test_authenticated_structural_causal_and_is_economic_faults_deny(evidence, change):
    with pytest.raises(AdapterUnavailable):
        verify(rebind(evidence, change))


@pytest.mark.parametrize("value", [
    Decimal("0"), Decimal("-0"), Decimal("0.00001"), Decimal("-12.3"),
    Decimal("1E+200"), Decimal("12345678901234567890123456789"),
])
def test_opaque_identity_matches_legacy_precision_28(value):
    with localcontext() as ctx:
        ctx.prec = 28
        blob = raw({"r": value})
    tree = decode(blob, maximum_bytes=len(blob), check=lambda: None)
    assert canonical_bytes(tree) + b"\n" == blob
    assert str(value) not in repr(tree)


@pytest.mark.parametrize("blob", [
    b'["map",[["a",["decimal","NaN"]]]]\n',
    b'["map",[["a",["decimal","1.0"]]]]\n',
    b'["map",[["a",["decimal","-0"]]]]\n',
    b'["map",[["a",["decimal","1E2"]]]]\n',
    b'["map",[["a",["decimal","12345678901234567890123456789"]]]]\n',
    b'["map",[["a",["null"]],["a",["null"]]]]\n',
    b'["map",[["b",["null"]],["a",["null"]]]]\n',
    b'["map",[["a",["unknown","x"]]]]\n',
    b'["map",[["a",["int","01"]]]]\n',
    b'["map",[]] \n', b'["map",[]]\nextra',
])
def test_invalid_canonical_bytes_fail_closed(blob):
    with pytest.raises(AdapterUnavailable, match="SF335_EVIDENCE_UNAVAILABLE"):
        decode(blob, maximum_bytes=len(blob), check=lambda: None)


def test_budget_cancellation_and_authentic_manifest_deny(evidence):
    with pytest.raises(AdapterUnavailable):
        decode(evidence[0], maximum_bytes=1, check=lambda: None)
    def denied():
        raise AdapterUnavailable()
    with pytest.raises(AdapterUnavailable):
        verify(evidence, check=denied)
    with pytest.raises(AdapterUnavailable):
        verify(rebind(evidence, lambda e: e["manifest"]["strategy"].update(
            synthetic_fixture_identity=None)))


@pytest.mark.parametrize("companions", [
    lambda s, t: s["windows"]["OOS"]["primary_disposition_counts"].update(VALID=0),
    lambda s, t: s["windows"]["IS"]["primary_disposition_counts"].update(VALID=0),
    lambda s, t: t["strict_coverage_proof"]["windows"]["OOS"].update(known_eligible=999),
])
def test_all_window_source_integrity_faults_deny_before_economics(evidence, companions):
    altered = rebind(evidence, lambda e: None, companions=companions)
    calls = []
    with pytest.raises(AdapterUnavailable):
        verify_fictional_saved_bytes(
            *altered, expected_sha256=pins(altered),
            maximum_component_bytes=max(map(len, altered)), check=lambda: None,
            on_conversion=lambda: calls.append(True),
        )
    assert calls == []


def test_all_window_causal_failure_precedes_economics(evidence):
    altered = rebind(evidence, lambda e: e["result"]["trace"][-1].update(action="INVALIDATION"))
    calls = []
    with pytest.raises(AdapterUnavailable):
        verify_fictional_saved_bytes(
            *altered, expected_sha256=pins(altered),
            maximum_component_bytes=max(map(len, altered)), check=lambda: None,
            on_conversion=lambda: calls.append(True),
        )
    assert calls == []


@pytest.mark.parametrize("audit", [None, "0" * 64])
def test_historical_manifest_without_accepted_audit_denied(evidence, audit):
    from signalforge.explorer.population_cohort import _IntegratedScope, _structural
    from signalforge.research.prospective_saved_verifier import EvidenceBlocked

    altered = rebind(evidence, lambda e: e["manifest"]["strategy"].update(
        synthetic_fixture_identity=None))
    validator = _IntegratedScope(max(map(len, altered)), lambda: None, lambda: None)
    blobs = dict(zip(
        ("scenario-result.json", "source-quality.json", "strict-reference.json"),
        altered, strict=True,
    ))
    with pytest.raises(EvidenceBlocked):
        _structural(blobs, validator, historical_audit_sha256=audit)
