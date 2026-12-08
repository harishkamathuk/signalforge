"""SF-308 owner COR: four-lane fictional entry-point test with genuine strict UNKNOWN.

No original BTCUSD source, protected authority, historical permits or private
results are accessed. Only the owner authority/checkout and output locations
are substituted at the isolated host trust edge; actual saved-byte science,
custody, independent attestations, cohort and output code remain exercised.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from test_scenario_execution import _request, _runner, _source

from scripts import sf308_is_private_disclosure as disclosure
from scripts import sf308_protected_v2_custody as custody
from signalforge.research.historical_execution import (
    HistoricalBarExecutionRunner,
    HistoricalExecutionAssumptionProfile,
)
from signalforge.research.prospective_saved_verifier import verify_v2_structure
from signalforge.research.scenario_execution import ScenarioAssumptionSet
from signalforge.research.scenario_report_evidence import write_source_quality_evidence
from signalforge.research.scenario_reportability import _decode_canonical
from signalforge.research.sf308_historical_identity import POLICIES, PROFILES
from signalforge.research.sf308_protected_v2_authority import (
    VerificationDenied,
    canonical_bytes,
)
from signalforge.research.sf308_science_v2 import (
    actionable_decision_oracle,
    verify_fictional_science_sources,
)
from signalforge.research.strict_reference_producer import produce_strict_reference_evidence


def _write(path: Path, raw: bytes) -> None:
    path.write_bytes(raw)
    path.chmod(0o600)


def test_four_lane_genuine_strict_ambiguity_enters_fictional_disclosure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """V1 WITHHELD, but authenticated conditional v2 admission reaches report."""
    source = _source(overrides={1255: ("100", "105", "98", "100")})
    original_request = _request(source)
    base = replace(
        original_request,
        oos_start=original_request.oos_start + timedelta(minutes=5),
    )
    runner = _runner(251)
    root = tmp_path / "fictional-preserved-root"
    root.mkdir(mode=0o700)
    private = tmp_path / "fictional-owner-only"
    private.mkdir(mode=0o700)
    final = private / "sf308-is-disclosure"
    revision = "b" * 40
    matrix = "c" * 64
    monkeypatch.setattr(disclosure, "SAVED_SOURCE_KIND", custody.FICTIONAL_KIND)
    monkeypatch.setattr(
        disclosure, "FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH",
        source.dataset.content_hash,
    )
    monkeypatch.setattr(disclosure, "IS_START", base.is_start)
    monkeypatch.setattr(disclosure, "IS_END", base.oos_start)
    monkeypatch.setattr(disclosure, "OOS_END", base.measured_end)
    monkeypatch.setattr(disclosure, "evidence_path", lambda: root)
    monkeypatch.setattr(disclosure, "report_path", lambda: final)
    monkeypatch.setattr(disclosure.guard, "_checkout", lambda: revision)

    authority: dict[str, object] = {
        "matrix_sha256": matrix,
        "disclosure_revision": revision,
        "fresh_release_decision": (
            "https://github.com/harishkamathuk/signalforge/"
            "issues/308#issuecomment-9999999999"
        ),
        "fresh_release_body_sha256": "a" * 64,
        "review_accept_url": disclosure.REVIEW_ACCEPT,
        "review_evidence_sha256": disclosure.REVIEW_ACCEPT_BODY_SHA256,
        "set_identities": {},
    }
    strict_unknown: list[bool] = []
    for policy in POLICIES:
        for profile in PROFILES:
            name = f"science-{policy.lower()}-{profile.lower()}"
            set_dir = root / name
            set_dir.mkdir(mode=0o700)
            selected = replace(
                base,
                assumptions=(
                    ScenarioAssumptionSet.btc_ohlc_path_v1()
                    if policy == POLICIES[0]
                    else ScenarioAssumptionSet.btc_olhc_path_v1()
                ),
                profile=(
                    HistoricalExecutionAssumptionProfile.reference_raw()
                    if profile == PROFILES[0]
                    else HistoricalExecutionAssumptionProfile.adverse_raw()
                ),
            )
            result = runner.run_verified(selected)
            assert result.failure is None and result.replay_verified
            quality = set_dir / "source-quality.json"
            strict = set_dir / "strict-reference.json"
            saved = set_dir / "scenario-result.json"
            oracle = set_dir / "actionable-decisions.json"
            write_source_quality_evidence(selected, result, quality)
            produce_strict_reference_evidence(
                selected, result, strict,
                runner=HistoricalBarExecutionRunner(registry=runner._registry),
            )
            result.write_reportable_new(
                saved, source_companion=quality, strict_companion=strict,
            )
            _write(
                oracle,
                actionable_decision_oracle(selected, registry=runner._registry),
            )
            for path in (quality, strict, saved):
                path.chmod(0o600)
            strict_doc = _decode_canonical(strict.read_bytes())
            proof = strict_doc["strict_coverage_proof"]
            unknown = (
                proof["strict_terminated_early"] is True
                and proof["windows"]["IS"]["eligibility_indeterminate"] > 0
            )
            assert proof["stop"]["reasons"] == ["entry_vs_invalidation"]
            strict_unknown.append(unknown)
            blobs = {key: (set_dir / key).read_bytes() for key in custody.FILES}
            # The independent fictional source-bound verifier must actually
            # replay these saved modeled events before issuing an attestation.
            verify_fictional_science_sources(
                selected,
                saved_result=blobs["scenario-result.json"],
                source_quality=blobs["source-quality.json"],
                strict_reference=blobs["strict-reference.json"],
                oracle=blobs["actionable-decisions.json"],
                registry=runner._registry,
            )
            assert verify_v2_structure(
                blobs["scenario-result.json"],
                blobs["source-quality.json"],
                blobs["strict-reference.json"], science_scope="IS",
            ) == "WITHHELD"
            worker = canonical_bytes(custody.worker_receipt(
                revision=disclosure.APPROVED_HISTORICAL_REVISION,
                policy=policy, profile=profile,
                source_kind=custody.FICTIONAL_KIND,
                nonce="worker-nonce-" + name,
                scope="worker-scope-" + name,
                source_identity=source.dataset.content_hash,
                matrix_sha256=matrix, blobs=blobs,
            ))
            _write(set_dir / custody.RECEIPT, worker)
            # The production reader requires a consumed execution identity
            # even for fictional mode; never weaken that custody check.
            execution = hashlib.sha256(worker).hexdigest()
            _write(root / ("execution-consumed-" + execution + ".json"),
                   canonical_bytes({
                       "schema": "sf308-protected-permit-consumption-v1",
                       "kind": "execution",
                       "permit_sha256": execution,
                       "verifier_nonce": "scenario-" + name,
                   }))
            ack = canonical_bytes(custody.parent_ack(
                name=name, worker=worker,
                revision=disclosure.APPROVED_HISTORICAL_REVISION,
                nonce="worker-nonce-" + name,
                scope="worker-scope-" + name,
            ))
            _write(root / (name + ".complete.json"), ack)
            permit = hashlib.sha256(("verifier-permit-" + name).encode()).hexdigest()
            v_nonce = "verifier-nonce-" + name
            att = canonical_bytes(custody.verifier_attestation(
                permit_sha256=permit,
                revision=disclosure.APPROVED_HISTORICAL_REVISION,
                source_identity=source.dataset.content_hash,
                matrix_sha256=matrix,
                policy=policy, profile=profile,
                worker_bytes=worker, ack_bytes=ack, blobs=blobs,
            ))
            verified = root / (name + ".verified")
            verified.mkdir(mode=0o700)
            _write(verified / custody.ATTESTATION, att)
            verifier_ack = canonical_bytes({
                "schema": "sf308-verifier-parent-ack-v1",
                "name": name,
                "scope_confirmed_inactive": True,
                "verifier_revision": disclosure.APPROVED_HISTORICAL_REVISION,
                "attestation_sha256": hashlib.sha256(att).hexdigest(),
                "permit_sha256": permit,
                "scope": "verifier-scope-" + name,
                "nonce": v_nonce,
            })
            _write(root / (name + ".verify-complete.json"), verifier_ack)
            _write(root / ("verify-consumed-" + permit + ".json"), canonical_bytes({
                "schema": "sf308-protected-permit-consumption-v1",
                "kind": "verify", "permit_sha256": permit,
                "verifier_nonce": v_nonce,
            }))
            authority["set_identities"][name] = {
                "worker_receipt_sha256": hashlib.sha256(worker).hexdigest(),
                "parent_ack_sha256": hashlib.sha256(ack).hexdigest(),
                "source_replay_attestation_sha256": hashlib.sha256(att).hexdigest(),
                "verifier_parent_ack_sha256": hashlib.sha256(verifier_ack).hexdigest(),
            }

    assert all(strict_unknown), "all four lanes must genuinely retain strict UNKNOWN"
    # This test substitutes a fictional T2 authority at the host boundary; the
    # strict companion, source quality, canonical evidence, receipts, attestations,
    # decision oracles, real cohort calculation and private commit are not mocked.
    monkeypatch.setattr(disclosure, "_authority", lambda _rev: authority)
    assert disclosure.main() == 0
    assert json.loads(capsys.readouterr().out) == {
        "status": "PRIVATE_IS_RELEASE_RECORDED",
        "oos": "SEALED", "execution_valid": False,
    }
    report = json.loads((final / "report.json").read_bytes())
    assert report["schema"] == disclosure.REPORT_SCHEMA
    assert report["science_admission_contract"] == disclosure.ADMISSION_CONTRACT
    assert report["strict_reference"]["scope"] == "IS_ONLY"
    assert report["strict_reference"]["execution_eligibility_proven"] is False
    assert set(report["strict_reference"]["status_by_scenario"]) == set(disclosure.NAMES)
    assert all(v == "ELIGIBILITY_INDETERMINATE"
               for v in report["strict_reference"]["status_by_scenario"].values())
    assert report["provenance"]["original_saved_schema"] == disclosure.ORIGINAL_REPORT_SCHEMA
    assert (report["provenance"]["original_saved_report_contract"]
            == disclosure.ORIGINAL_REPORT_CONTRACT)
    assert (report["provenance"]["original_historical_admission"]
            == disclosure.ORIGINAL_ADMISSION_IDENTITY)
    assert report["provenance"]["new_scientific_admission"] == disclosure.ADMISSION_CONTRACT
    assert set(report["scenario_sets"]) == set(disclosure.NAMES)
    assert report["execution_valid"] is False
    assert report["oos"] == "SEALED"
    assert report["classification"] in ("INCONCLUSIVE", "POSITIVE", "NEGATIVE")
    assert len(report["scenario_sets"]) == 4
    assert all(row["created_a"] + row["blocked_b"] == row["actionable_d"]
               for row in report["scenario_sets"].values())
    assert list(root.iterdir())  # immutable fixture artifacts still present
    assert (final / "receipt.json").is_file()
    raw = (final / "report.json").read_bytes()
    receipt = json.loads((final / "receipt.json").read_bytes())
    assert receipt["schema"] == disclosure.RECEIPT_SCHEMA
    assert receipt["science_admission_contract"] == disclosure.ADMISSION_CONTRACT
    assert receipt["report_bytes"] == len(raw)
    assert receipt["report_sha256"] == hashlib.sha256(raw).hexdigest()
    assert receipt["fresh_release_body_sha256"] == "a" * 64
    # A second attempt is disallowed, including for a fictional owner.
    with pytest.raises(VerificationDenied):
        disclosure._private_release()
