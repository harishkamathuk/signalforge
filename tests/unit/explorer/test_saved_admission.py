"""Four genuine synthetic saved lanes through the SF-335 pinned admission path.

Only the original-only trust anchors and historical window are substituted
in-process. Existing synthetic science actually generates and verifies each
lane. The production reader has no fixture flag, and no original files,
historical permit, or user evidence are accessed.
"""

import hashlib
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from explorer_fixtures import CONTEXT, chunk_fixture, digest, pin, scope

from scripts import sf308_protected_v2_custody as custody
from signalforge.explorer import saved_evidence as admission
from signalforge.explorer.authority import LiveAuthority, scope_commitment
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.scope import LANES, CandleBinding, LocalConfig, SavedSet
from signalforge.explorer.service import ApprovedViewService, build_approved_view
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


def generated_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, oos_variant: bool = False,
    signal_counts: tuple[int, ...] = (251, 256), entry_open: str = "100",
    extra_prices: dict[int, tuple[str, str, str, str]] | None = None,
) -> tuple[ApprovedViewService, Path, SavedSet]:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "research"))
    import test_scenario_execution as scenario

    monkeypatch.setattr(scenario, "START", CONTEXT - timedelta(minutes=1250))
    overrides = {1255: (entry_open, "105", "98", "100"),
                 1280: ("100", "100.05", "99.95", "100") if oos_variant
                 else ("100", "105", "98", "100")}
    overrides.update(extra_prices or {})
    source = scenario._source(overrides=overrides)
    request = scenario._request(source)
    revision, matrix, audit = "e" * 40, "f" * 64, "d" * 64
    base = replace(
        request, oos_start=request.oos_start + timedelta(minutes=20),
        repository_revision=revision, engine_calculation_version="engine-v1",
    )
    runner = scenario._runner(*signal_counts)
    tmp_path.mkdir(mode=0o700, exist_ok=True)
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
    sets, anchors = [], {}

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
        if policy == "BTC_OHLC_PATH_V1" and profile == "REFERENCE_RAW":
            oos = [o for o in result.outcomes if o.signal_interval_end > base.oos_start]
            assert len(oos) == 1 and (oos[0].state != "CLOSED") == oos_variant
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
    # The exact selected chart uses the same invented one-minute OHLC rows as
    # the generated scenario, not a second hand-authored trade presentation.
    context_end = CONTEXT + timedelta(minutes=12)
    chart_rows = {
        int(bar.interval.start.timestamp()): tuple(
            format(price.value, "f") for price in (bar.open, bar.high, bar.low, bar.close)
        )
        for bar in source.dataset.bars if CONTEXT <= bar.interval.start < context_end
    }
    ref, raw, sidecar = chunk_fixture(chart_rows)
    candle_root = tmp_path / "candles"
    candle_root.mkdir(mode=0o700)
    (candle_root / "pass-1").mkdir(mode=0o700)
    for item, data in ((ref["raw"], raw), (ref["sidecar"], sidecar)):
        path = candle_root / item["relative_path"]
        path.write_bytes(data)
        path.chmod(0o600)
    candle_binding = scope().candle_binding.model_dump()
    candle_binding["chunks"] = [ref]
    # Fixture source identity is deliberately non-original. Only the historical
    # trust edge is substituted; the actual pinned reader/parser is used.
    candles = CandleBinding.model_validate(candle_binding).model_copy(update={
        "source_dataset_id": binding.dataset_id,
        "source_content_hash": binding.content_hash,
        "source_diagnostic_id": binding.diagnostic_id,
    })
    control = tmp_path / "control"
    control.mkdir(mode=0o700)
    config_path, scope_path = control / "config.json", control / "scope.json"
    config = LocalConfig.model_validate({
        "schema": "sf335-local-explorer-config-v1", "mode": "AUTHENTIC_IS_SINGLE_DECISION",
        "control_root": str(control), "scope_file": str(scope_path),
        "custody_root": str(root), "candle_source_root": str(candle_root), "web_port": 4174,
    })
    config_raw = config.model_dump_json(by_alias=True).encode()
    config_path.write_bytes(config_raw)
    config_path.chmod(0o600)
    approved = approved.model_copy(update={
        "candle_binding": candles, "config_sha256": hashlib.sha256(config_raw).hexdigest(),
        "owner_uid": os.getuid(),
    })
    raw_scope = approved.model_dump_json(by_alias=True).encode()
    scope_path.write_bytes(raw_scope)
    scope_path.chmod(0o600)
    now = datetime.now(UTC)
    commitment = scope_commitment(raw_scope)
    url = "https://github.com/harishkamathuk/signalforge/issues/335#issuecomment-9999999999"
    # No network: exact synthetic commitment and local controls remain checked.
    from signalforge.explorer import authority
    body = "\n".join((
        "decision: " + authority.DECISION,
        "software_revision: " + approved.software_revision,
        f"implementation_pr: {approved.implementation_pr_number}",
        "approval_slot: " + approved.approval_slot,
        "scope_commitment: " + commitment,
        "scope: ONE_PRIVATE_IS_DECISION", "allow_mixed_saved_authentication: true",
        "allow_full_saved_structure_checks: true",
        "candle_binding: OWNER_RETAINED_ACCEPTED_ORIGINAL_AUDIT",
        "display: OWNER_PRIVATE_LOOPBACK_ONLY",
        "private_scope: OWNER_RETAINED_EXACT_FILES_FIELDS_LIMITS",
    ))

    def get(path: str) -> dict:
        if "/comments/" in path:
            return {"issue_url": authority.API + "/issues/335",
                    "user": {"login": "harishkamathuk"}, "body": body,
                    "created_at": (now - timedelta(minutes=1)).isoformat(),
                    "updated_at": (now - timedelta(minutes=1)).isoformat()}
        return {"merged": True, "merge_commit_sha": approved.software_revision,
                "base": {"ref": "develop", "repo": {"full_name": "harishkamathuk/signalforge"}},
                "merged_at": (now - timedelta(minutes=2)).isoformat()}

    live = LiveAuthority(config, config_path, approved, digest(raw_scope),
                         commitment, url, now, get)
    try:
        return build_approved_view(live), root, sets[0]
    except AdapterUnavailable as exc:
        # Only this synthetic fixture may expose the chained denial reason.
        raise AssertionError("Synthetic admission failed") from exc.__context__


def test_four_lane_custody_and_saved_science(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    service, root, first = generated_service(tmp_path, monkeypatch)
    try:
        payload = service.get_view()
        assert b'"AUTHENTIC_SAVED_IS"' in payload
        assert b'"execution_valid":false' in payload
        assert b'private-' not in payload
        # Re-admission after a consumed-record mutation cannot succeed.
        changed = root / first.records.verification_consumed.relative_path
        changed.write_bytes(b"invalid")
        with pytest.raises(AdapterUnavailable):
            build_approved_view(service._authority)
    finally:
        service.close()


def test_valid_oos_noninterference(tmp_path: Path):
    with pytest.MonkeyPatch.context() as first_patch:
        first, _, _ = generated_service(tmp_path / "first", first_patch)
        before = first.get_view()
        first.close()
    with pytest.MonkeyPatch.context() as second_patch:
        second, _, _ = generated_service(tmp_path / "second", second_patch, oos_variant=True)
        try:
            assert second.get_view() == before
        finally:
            second.close()


def test_inventory_admits_complete_cohort_without_economics(tmp_path, monkeypatch):
    from signalforge.explorer import inspection_scope, inventory_projection
    from signalforge.explorer.inspection_scope import InspectionSelection
    from signalforge.explorer.private_io import ApprovedReader, PinnedFileRef, ReadBudget
    from signalforge.explorer.scope import utc

    service, root, first = generated_service(tmp_path, monkeypatch)
    try:
        approved = service._authority.scope
        for module in (inspection_scope, inventory_projection):
            monkeypatch.setattr(module, "IS_START", utc(approved.is_start))
            monkeypatch.setattr(module, "IS_END", utc(approved.is_end))
        selection = InspectionSelection.from_retained_scope(approved)
        limits = selection.limits

        def reader():
            return ApprovedReader(
                root,
                tuple(PinnedFileRef(ref.relative_path, ref.sha256, ref.size_bytes)
                      for lane in selection.sets for ref in lane.refs()),
                ReadBudget(limits.max_total_read_bytes, limits.max_original_file_count,
                           limits.max_component_bytes),
                membership={
                    name: frozenset(files)
                    for lane in selection.sets
                    for name, files in (
                        (lane.name, {"source-quality.json", "strict-reference.json",
                                     "scenario-result.json", "actionable-decisions.json",
                                     "science-worker-receipt.json"}),
                        (lane.name + ".verified", {"source-replay-attestation.json"}),
                    )
                },
                absent=frozenset({".sf308-protected-active.json",
                                  ".sf308-verifier-active.json",
                                  *(lane.name + ".staging" for lane in selection.sets)}),
                check=lambda: None,
            )

        provenance = {}
        lanes, common = admission.admit_inventory_cohort(
            selection, reader(), provenance=provenance,
        )
        assert selection.selected_decision_end in common
        assert set(provenance) == {lane.name for lane in selection.sets}
        for lane in lanes.values():
            for outcome in lane["outcomes"]:
                assert not {"entry_price", "exit_price", "modeled_stop_price",
                            "modeled_target_price", "r"} & outcome.keys()
        rows = inventory_projection.project_inventory(lanes, common)
        assert len(rows) == len(common) * 4
        assert {row[0] for row in rows} == common
        assert all(row[0] <= approved.is_end for row in rows)
        assert service.get_view()
        (root / first.records.verification_consumed.relative_path).write_bytes(b"invalid")
        with pytest.raises(AdapterUnavailable):
            admission.admit_inventory_cohort(selection, reader(), provenance={})
    finally:
        service.close()
