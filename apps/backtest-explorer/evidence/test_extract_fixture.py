"""Fictional extraction tests: no market source, runner, filesystem or replay."""

import json
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256

import pytest
from extract_fixture import FictionalPacket, extract_fictional_window
from project_fixture import IS_END, FixtureWithheld, project_fictional_decision
from synthetic_fixture import CASE_DECISIONS, canonical, fixture_documents

from scripts import sf308_protected_v2_custody as custody
from signalforge.config.identity import config_hash
from signalforge.research.scenario_execution import ScenarioExecutionManifest
from signalforge.research.scenario_reportability import _decode_canonical, _identity
from signalforge.research.sf308_science_v2 import ORACLE_SCHEMA


def _json(value):
    return (json.dumps(value, sort_keys=True) + "\n").encode()


def _pins(packet):
    return tuple(sha256(raw).hexdigest() for raw in (
        packet.worker, packet.ack, packet.attestation, packet.verifier_ack,
    ))


def fixture_window(case="F1"):
    """Build clearly fictional custody-shaped packets and independent candles."""
    saved, oracle = fixture_documents(case)
    oracle_doc = _decode_canonical(oracle)
    oracle_doc.pop("oracle_id")
    source = "a" * 64
    oracle_doc["source_content_hash"] = source
    oracle_doc["oracle_id"] = config_hash({"domain": ORACLE_SCHEMA, "evidence": oracle_doc})
    oracle = canonical(oracle_doc)
    packets = {}
    for index, (lane, raw) in enumerate(saved.items()):
        envelope = _decode_canonical(raw)
        envelope["manifest"]["source"]["content_hash"] = source
        envelope["result"]["scenario_run_id"] = (
            ScenarioExecutionManifest(envelope["manifest"]).run_id
        )
        envelope["scenario_result_id"] = _identity({
            "domain": "scenario-result-v2", "result": envelope["result"],
        })
        docs = {"scenario-result.json": canonical(envelope), "actionable-decisions.json": oracle,
                "source-quality.json": b"fictional-companion-not-scientifically-qualified\n",
                "strict-reference.json": b"fictional-companion-not-scientifically-qualified\n"}
        path, profile = lane
        name = f"science-{path.lower()}-{profile.lower()}"
        worker = _json(custody.worker_receipt(
            revision="fictional-atlas-fixture", policy=path, profile=profile,
            source_kind=custody.FICTIONAL_KIND, nonce=f"fixture-{index}",
            scope=f"fixture-{index}", source_identity=source, matrix_sha256="b" * 64,
            blobs=docs,
        ))
        ack = _json(custody.parent_ack(
            name=name, worker=worker, revision="fictional-atlas-fixture",
            nonce=f"fixture-{index}", scope=f"fixture-{index}",
        ))
        permit = str(index) * 64
        att = _json(custody.verifier_attestation(
            permit_sha256=permit, revision="fictional-atlas-fixture", source_identity=source,
            matrix_sha256="b" * 64, policy=path, profile=profile,
            worker_bytes=worker, ack_bytes=ack, blobs=docs,
        ))
        verify_ack = _json({"schema": "sf308-verifier-parent-ack-v1", "name": name,
                           "scope_confirmed_inactive": True,
                           "verifier_revision": "fictional-atlas-fixture",
                           "permit_sha256": permit, "attestation_sha256": sha256(att).hexdigest()})
        packets[lane] = FictionalPacket(docs, worker, ack, att, verify_ack)
    decision = CASE_DECISIONS[case]
    start = decision - timedelta(minutes=5)
    end = decision + timedelta(minutes=21)
    candles = {"schema": "signalforge-explorer-fictional-candles-v1",
               "source_dataset_id": oracle_doc["source_dataset_id"], "source_content_hash": source,
               "price_basis": "ILLUSTRATIVE", "volume_unit": "FICTIONAL_UNITS",
               "bars": [{"bucket_start": (start + timedelta(minutes=i)).isoformat(),
                         "open": "100", "high": "102", "low": "99", "close": "101",
                         "volume": 1, "quality": "VALID"} for i in range(26)]}
    return packets, {lane: _pins(p) for lane, p in packets.items()}, decision, candles, start, end


def _extract(packets, pins, decision, candles, start, end):
    return extract_fictional_window(packets, pins, decision, canonical(candles),
                                    context_start=start, context_end=end)


@pytest.mark.parametrize("case", CASE_DECISIONS)
def test_extracts_exact_four_lanes_and_separate_candles_without_mutation(case):
    packets, pins, decision, candles, start, end = fixture_window(case)
    before = repr(packets)
    actual = _extract(packets, pins, decision, candles, start, end)
    saved = {lane: p.documents["scenario-result.json"] for lane, p in packets.items()}
    oracle = next(iter(packets.values())).documents["actionable-decisions.json"]
    assert actual["decision"] == project_fictional_decision(saved, oracle, decision)
    assert len(actual["candles"]["bars"]) == 26
    assert actual == _extract(packets, pins, decision, candles, start, end)
    assert repr(packets) == before
    output = json.dumps(actual)
    for forbidden in ("receipt", "sha256", "source_content_hash", "source_dataset_id",
                      "opportunity_id", "fixture-earlier", "attestation", "companion"):
        assert forbidden not in output


def test_extraction_has_no_reader_or_replay(monkeypatch):
    import builtins

    from signalforge.research.scenario_execution import ScenarioResearchRunner

    inputs = fixture_window()

    def forbidden(*_args, **_kwargs):
        raise AssertionError("Reader or runner invoked")

    monkeypatch.setattr(builtins, "open", forbidden)
    monkeypatch.setattr(ScenarioResearchRunner, "run_verified", forbidden)
    assert _extract(*inputs)["decision"]["case_id"] == "F1"


def test_historical_kind_is_denied_before_scenario_decoding(monkeypatch):
    import extract_fixture

    packets, pins, decision, candles, start, end = fixture_window()
    lane = next(iter(packets))
    packet = packets[lane]
    worker = json.loads(packet.worker)
    worker["source_kind"] = custody.SOURCE_KIND
    packets[lane] = replace(packet, worker=_json(worker))
    pins[lane] = _pins(packets[lane])

    def forbidden(_raw):
        raise AssertionError("Scenario or candle decoding invoked")

    monkeypatch.setattr(extract_fixture, "_decode", forbidden)
    with pytest.raises(FixtureWithheld, match="^EXPLORER_EXTRACTION_WITHHELD$"):
        _extract(packets, pins, decision, candles, start, end)


@pytest.mark.parametrize("defect", [
    "missing_lane", "swapped_lane", "receipt_pin", "document", "companion", "ack", "attestation",
    "verifier_ack", "historical", "candle_source", "volume_unit", "negative_volume",
    "fractional_volume", "duplicate", "missing", "ohlc", "quality", "oos", "extra_text",
    "window_too_short", "wrong_decision",
])
def test_denies_whole_extraction_with_fixed_error(defect):
    packets, pins, decision, candles, start, end = fixture_window()
    lane = next(iter(packets))
    packet = packets[lane]
    if defect == "missing_lane":
        del packets[lane]
    elif defect == "swapped_lane":
        packets[lane] = list(packets.values())[1]
    elif defect == "receipt_pin":
        pins[lane] = ("0" * 64,) * 4
    elif defect == "document":
        packet.documents["scenario-result.json"] = b"private-path-sensitive-input"
    elif defect == "companion":
        packet.documents["strict-reference.json"] = b"private-path-sensitive-input"
    elif defect in ("ack", "attestation", "verifier_ack"):
        packets[lane] = replace(packet, **{defect: b"{}"})
        pins[lane] = _pins(packets[lane])  # Even a repinned malformed record fails.
    elif defect == "historical":
        worker = json.loads(packet.worker)
        worker["source_kind"] = custody.SOURCE_KIND
        packets[lane] = replace(packet, worker=_json(worker))
        pins[lane] = _pins(packets[lane])
    elif defect == "candle_source":
        candles["source_content_hash"] = "c" * 64
    elif defect == "volume_unit":
        candles["volume_unit"] = "BTC"
    elif defect in ("negative_volume", "fractional_volume"):
        candles["bars"][0]["volume"] = -1 if defect == "negative_volume" else 1.5
    elif defect == "duplicate":
        candles["bars"][1] = candles["bars"][0]
    elif defect == "missing":
        del candles["bars"][2]
    elif defect == "ohlc":
        candles["bars"][0]["low"] = "999"
    elif defect == "quality":
        candles["bars"][0]["quality"] = "MISSING"
    elif defect == "oos":
        candles["bars"][-1]["bucket_start"] = IS_END.isoformat()
    elif defect == "extra_text":
        candles["bars"][0]["text"] = "private-path-sensitive-input"
    elif defect == "window_too_short":
        end = start + timedelta(minutes=6)
        candles["bars"] = candles["bars"][:6]
    elif defect == "wrong_decision":
        decision += timedelta(minutes=5)
    with pytest.raises(FixtureWithheld, match="^EXPLORER_EXTRACTION_WITHHELD$"):
        _extract(packets, pins, decision, candles, start, end)
