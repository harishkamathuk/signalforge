"""Four genuine synthetic saved lanes through the SF-335 pinned admission path.

Only the original-only trust anchors and historical window are substituted
in-process. Existing synthetic science actually generates and verifies each
lane. The production reader has no fixture flag, and no original files,
historical permit, or user evidence are accessed.
"""

from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from explorer_fixtures import digest, pin, scope

from scripts import sf308_protected_v2_custody as custody
from signalforge.explorer import saved_evidence as admission
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.private_io import ApprovedReader, PinnedFileRef, ReadBudget
from signalforge.explorer.scope import LANES, SavedSet
from signalforge.research.historical_execution import (
    HistoricalBarExecutionRunner,
    HistoricalExecutionAssumptionProfile,
)
from signalforge.research.prospective_saved_verifier import verify_scenario_v2_saved_structure
from signalforge.research.scenario_execution import ScenarioAssumptionSet
from signalforge.research.scenario_report_evidence import write_source_quality_evidence
from signalforge.research.sf308_protected_v2_authority import canonical_bytes
from signalforge.research.sf308_science_v2 import (
    actionable_decision_oracle,
    verify_fictional_science_sources,
)
from signalforge.research.strict_reference_producer import produce_strict_reference_evidence


def test_four_lane_custody_and_saved_science(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "research"))
    from test_scenario_execution import _request, _runner, _source

    source = _source(overrides={1255: ("100", "105", "98", "100")})
    request = _request(source)
    revision, matrix, audit = "e" * 40, "f" * 64, "d" * 64
    base = replace(
        request, oos_start=request.oos_start + timedelta(minutes=5),
        repository_revision=revision, engine_calculation_version="engine-v1",
    )
    runner = _runner(251)
    root = tmp_path / "invented"
    root.mkdir(mode=0o700)
    binding = scope().source_binding.model_copy(update={
        "dataset_id": str(source.dataset.dataset_id),
        "content_hash": source.dataset.content_hash,
        "diagnostic_id": source.source_diagnostic_id,
    })
    lineage = {
        "source_generation": "generation-0001",
        "independent_audit_sha256": audit,
        "source_diagnostic_id": source.source_diagnostic_id,
        "dataset_content_hash": source.dataset.content_hash,
        "five_minute_close_sha256": "2" * 64,
    }
    sets, anchors, membership = [], {}, {}
    absent = {".sf308-protected-active.json", ".sf308-verifier-active.json"}

    def write(role: str, relative: str, data: bytes):
        path = root / relative
        path.write_bytes(data)
        path.chmod(0o600)
        return pin(role, relative, data)

    for policy, profile in sorted(LANES):
        name = f"science-{policy.lower()}-{profile.lower()}"
        directory = root / name
        directory.mkdir(mode=0o700)
        (root / (name + ".verified")).mkdir(mode=0o700)
        selected = replace(
            base,
            assumptions=(ScenarioAssumptionSet.btc_ohlc_path_v1()
                         if policy == "BTC_OHLC_PATH_V1"
                         else ScenarioAssumptionSet.btc_olhc_path_v1()),
            profile=(HistoricalExecutionAssumptionProfile.reference_raw()
                     if profile == "REFERENCE_RAW"
                     else HistoricalExecutionAssumptionProfile.adverse_raw()),
        )
        result = runner.run_verified(selected)
        assert result.failure is None and result.replay_verified
        quality = directory / "source-quality.json"
        strict = directory / "strict-reference.json"
        saved = directory / "scenario-result.json"
        write_source_quality_evidence(selected, result, quality)
        produce_strict_reference_evidence(
            selected, result, strict,
            runner=HistoricalBarExecutionRunner(registry=runner._registry),
        )
        result.write_reportable_new(saved, source_companion=quality, strict_companion=strict)
        write("actionable_decisions", name + "/actionable-decisions.json",
              actionable_decision_oracle(selected, registry=runner._registry))
        for path in (quality, strict, saved):
            path.chmod(0o600)
        blobs = {key: (directory / key).read_bytes() for key in custody.FILES}
        verify_fictional_science_sources(
            selected, saved_result=blobs["scenario-result.json"],
            source_quality=blobs["source-quality.json"],
            strict_reference=blobs["strict-reference.json"],
            oracle=blobs["actionable-decisions.json"], registry=runner._registry,
        )
        components = {key.removesuffix(".json").replace("-", "_"):
                      pin(key.removesuffix(".json").replace("-", "_"),
                          name + "/" + key, data) for key, data in blobs.items()}
        execution = digest(("execution-" + name).encode())
        verification = digest(("verification-" + name).encode())
        worker = canonical_bytes(custody.worker_receipt(
            revision=revision, policy=policy, profile=profile,
            source_kind=custody.SOURCE_KIND,
            nonce="worker-" + name, scope="worker-scope-" + name,
            source_identity=source.dataset.content_hash, matrix_sha256=matrix, blobs=blobs,
            source_lineage=lineage, execution_grant_sha256=execution,
        ))
        ack = canonical_bytes(custody.parent_ack(
            name=name, worker=worker, revision=revision,
            nonce="worker-" + name, scope="worker-scope-" + name,
        ))
        att = canonical_bytes(custody.verifier_attestation(
            permit_sha256=verification, revision=revision, policy=policy, profile=profile,
            source_identity=source.dataset.content_hash, matrix_sha256=matrix,
            worker_bytes=worker, ack_bytes=ack, blobs=blobs,
        ))
        v_nonce = "verifier-" + name
        parent = canonical_bytes({
            "schema": "sf308-verifier-parent-ack-v1", "name": name,
            "scope_confirmed_inactive": True, "verifier_revision": revision,
            "attestation_sha256": digest(att), "permit_sha256": verification,
            "scope": "verifier-scope-" + name, "nonce": v_nonce,
        })
        def consumed(kind: str, permit: str, nonce: str) -> bytes:
            return canonical_bytes({
                "schema": "sf308-protected-permit-consumption-v1", "kind": kind,
                "permit_sha256": permit, "verifier_nonce": nonce,
            })
        records = {
            "worker_receipt": write("worker_receipt", name + "/" + custody.RECEIPT, worker),
            "producer_ack": write("producer_ack", name + ".complete.json", ack),
            "source_replay_attestation": write(
                "source_replay_attestation", name + ".verified/" + custody.ATTESTATION, att,
            ),
            "verifier_ack": write("verifier_ack", name + ".verify-complete.json", parent),
            "execution_consumed": write(
                "execution_consumed", "execution-consumed-" + execution + ".json",
                consumed("execution", execution, "scenario-" + name),
            ),
            "verification_consumed": write(
                "verification_consumed", "verify-consumed-" + verification + ".json",
                consumed("verify", verification, v_nonce),
            ),
        }
        anchors[name] = {
            "worker_receipt_sha256": digest(worker), "parent_ack_sha256": digest(ack),
            "source_replay_attestation_sha256": digest(att),
            "verifier_parent_ack_sha256": digest(parent),
        }
        sets.append(SavedSet.model_validate({
            "policy": policy, "profile": profile, "name": name,
            "components": components, "records": records,
        }))
        membership[name] = frozenset((*custody.FILES, custody.RECEIPT))
        membership[name + ".verified"] = frozenset({custody.ATTESTATION})
        absent.add(name + ".staging")

    # Trust-edge substitution only in this test. The T1 verifier is exercised
    # in its genuine synthetic mode, not mocked to return success.
    for key, value in {
        "FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH": source.dataset.content_hash,
        "FROZEN_PROVISIONAL_REPORT_SHA256": source.source_diagnostic_id,
        "FROZEN_ORIGINAL_AUDIT_SHA256": audit,
        "FROZEN_FIVE_MINUTE_CLOSE_SHA256": lineage["five_minute_close_sha256"],
        "ACCEPTED_MATRIX_SHA256": matrix, "APPROVED_HISTORICAL_REVISION": revision,
        "ACCEPTED_ORIGINAL_SET_IDENTITIES": anchors,
        "IS_START": base.is_start, "IS_END": base.oos_start, "OOS_END": base.measured_end,
        "_EXPECTED_FIXTURE_IDENTITY": base.synthetic_fixture_identity,
    }.items():
        monkeypatch.setattr(admission, key, value)

    def verify_fixture(result, quality, strict, *, historical_audit_sha256):
        assert historical_audit_sha256 == audit
        return verify_scenario_v2_saved_structure(result, quality, strict)

    monkeypatch.setattr(admission, "verify_scenario_v2_saved_structure", verify_fixture)
    decision = (base.is_start + timedelta(minutes=5)).isoformat()
    # model_copy substitutes fixture-specific source/date types only here;
    # external original scopes remain subject to full schema validation.
    approved = scope().model_copy(update={
        "source_binding": binding, "sets": sets, "is_start": base.is_start.isoformat(),
        "is_end": base.oos_start.isoformat(), "selected_decision_end": decision,
    })
    refs = tuple(PinnedFileRef(ref.relative_path, ref.sha256, ref.size_bytes)
                 for lane in sets for ref in lane.refs())
    def reader():
        return ApprovedReader(
            root, refs, ReadBudget(64 * 1024**2, 40, 16 * 1024**2),
            membership=membership, absent=frozenset(absent),
        )
    cohorts, causes = admission.admit_saved_lanes(approved, reader())
    assert set(cohorts) == set(causes) == LANES
    assert all(membership == "CREATED" for membership, _ in causes.values())
    changed = root / sets[0].records.verification_consumed.relative_path
    changed.write_bytes(b"invalid")
    with pytest.raises(AdapterUnavailable):
        admission.admit_saved_lanes(approved, reader())
