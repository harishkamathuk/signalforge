"""One additional SF367 decision under the retained study and frozen source proof."""

import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.engine import Connection

from signalforge.explorer.artifact import ArtifactStore, Receipt, digest, encoded, read_private
from signalforge.explorer.boundary_private_io import ApprovedObservedReader, ObservedSizeRef
from signalforge.explorer.boundary_source import (
    BoundaryBinding,
    admit_boundary_parent,
    trusted_local_resources,
)
from signalforge.explorer.chart_import import (
    admitted_chart,
    current_qualification,
    registered_projection,
    registered_receipt,
    representative_case,
    verify_boundary_lineage,
    verify_representative_selection,
)
from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable, AuthenticView
from signalforge.explorer.create_artifact import QUALIFICATION, retained_selection
from signalforge.explorer.inspection_scope import BoundaryLineage, RepresentativeSelection
from signalforge.explorer.private_io import ReadBudget, TrustedLocalReadMeter
from signalforge.explorer.projection import project_approved_decision
from signalforge.explorer.runtime_identity import require_disjoint
from signalforge.explorer.saved_evidence import check_anchors
from signalforge.explorer.scope import strict_json, utc
from signalforge.explorer.service import read_saved_cohort
from signalforge.persistence.research_chart import WITHHELD_R, chart_categories, read_chart
from signalforge.persistence.research_inventory import _load
from signalforge.persistence.research_provenance import StudyProvenance
from signalforge.research.delta_historical_dataset_acquisition import (
    SF088_ACQUISITION_VERSION,
    SF088_END,
    SF088_START,
    SF088_SYMBOL,
    _sha256_json,
    _verify_evidence_source_url,
    build_sf088_chunk_plan,
)

AUTHORITY = "APPROVE_SF367_REPRESENTATIVE_CHART_INTEGRATION_V1"


def _metadata(path: Path, budget: ReadBudget | TrustedLocalReadMeter, *, original: bool = False,
              modes: frozenset[int] = frozenset({0o600})) -> dict[str, Any]:
    """Read only bounded metadata, charging its bytes to the common budget.

    Retained control reports are not original source payloads. The sidecar
    consumes one original file slot. No metadata claims historical byte size.
    """
    if isinstance(budget, TrustedLocalReadMeter):
        raw = read_private(path, 4 * 1024**2, modes=modes)
        budget.debit(len(raw))
    else:
        maximum = min(4 * 1024**2, budget.max_component_bytes, budget.remaining_bytes - 1)
        raw = read_private(path, maximum, modes=modes)
        if original:
            budget.debit(len(raw))
        else:
            budget.remaining_bytes -= len(raw)
        budget.remaining_bytes -= 1
    value = strict_json(raw)
    if not isinstance(value, dict):
        raise AdapterUnavailable()
    return value


def manifest_pin(
    diagnostic: dict[str, Any], manifest: dict[str, Any], identity: StudyProvenance,
    index: int,
) -> tuple[str, str, str]:
    """Follow the frozen diagnostic hash to the accepted manifest and exact raw pin.

    These reports contain metadata, not raw candles. Do not recompute historical
    diagnostics, consume anomaly details, or trust a candidate-sidecar digest.
    """
    plan = build_sf088_chunk_plan()
    if not 0 <= index < len(plan):
        raise AdapterUnavailable()
    diagnostic_sha = _sha256_json({k: v for k, v in diagnostic.items() if k != "report_sha256"})
    manifest_sha = _sha256_json({k: v for k, v in manifest.items() if k != "report_sha256"})
    if (diagnostic_sha != identity.source_diagnostic_id
            or diagnostic.get("report_sha256") != diagnostic_sha
            or diagnostic.get("independent_audit_sha256") != identity.original_audit_sha256
            or diagnostic.get("independent_audit_status") != "PASS_WITH_UNQUALIFIED_METADATA"
            or diagnostic.get("source_generation") != "generation-0001"
            or diagnostic.get("evidence_report_sha256") != manifest_sha
            or manifest.get("report_sha256") != manifest_sha
            or manifest.get("generation_namespace") != "generation-0001"
            or manifest.get("mode") != "EVIDENCE_ONLY"
            or manifest.get("source_product_id") != 27
            or manifest.get("source_symbol") != SF088_SYMBOL
            or manifest.get("acquisition_version") != SF088_ACQUISITION_VERSION
            or manifest.get("frozen_start") != SF088_START.isoformat()
            or manifest.get("frozen_end") != SF088_END.isoformat()
            or manifest.get("chunk_identities") != [c.identity for c in plan]
            or manifest.get("chunk_count_per_pass") != len(plan)):
        raise AdapterUnavailable()
    raw, semantic = manifest["first_pass_raw_sha256"], manifest["first_pass_semantic_sha256"]
    if not isinstance(raw, list) or not isinstance(semantic, list):
        raise AdapterUnavailable()
    if len(raw) != len(plan) or len(semantic) != len(plan):
        raise AdapterUnavailable()
    return manifest_sha, raw[index], semantic[index]


def create_representative(
    connection: Connection, store: ArtifactStore, case: str, *,
    config: Path, qualification: Path, diagnostic_report: Path, evidence_report: Path,
    decision: str, context_start: str, context_end: str, revision: str,
) -> None:
    """Used only by the existing LOCAL chart command under its publication lock."""
    sid, old_key, _ = admitted_chart(connection, store, case)
    rows, _, qid, raw = _load(connection, sid)
    if raw is None or decision == old_key:
        raise AdapterUnavailable()
    identity = StudyProvenance.model_validate_json(raw)
    original, custody, root, qualification_raw = retained_selection(config, qualification)
    check_anchors(original)
    _, anchor_receipt, _ = registered_receipt(store, case)
    if (digest(qualification_raw) != qid
            or anchor_receipt.provenance["selection"] != original.model_dump(by_alias=True)):
        raise AdapterUnavailable()
    if read_chart(connection, sid, decision, rows, "AUTHENTIC", None) != {
        "status": "UNAVAILABLE", "reason_code": "NOT_PERSISTED",
    }:
        raise AdapterUnavailable()
    for path in (custody, root, config.parent, qualification.parent,
                 diagnostic_report.parent, evidence_report.parent):
        require_disjoint(store.root, (path,))
    slot = representative_case(store, case)
    store.require_available(slot, qid)
    begin, end = utc(context_start), utc(context_end)
    plan = build_sf088_chunk_plan()
    candidates = [c for c in plan if (
        c.start < IS_START or c.end > IS_END
    ) and max(c.start, IS_START) <= begin < end <= min(c.end, IS_END)]
    if len(candidates) != 1:
        raise AdapterUnavailable()
    chunk = candidates[0]
    if root.resolve(strict=True) != root or root.name != "generation-0001":
        raise AdapterUnavailable()
    root_stat = root.stat()
    limits = original.limits
    budget = TrustedLocalReadMeter()

    def progress(stage: str) -> None:
        # Only the owner's interactive LOCAL TTY receives measured input counts.
        if sys.stderr.isatty():
            print(
                f"SF367_LOCAL_{stage} reads={budget.reads} bytes={budget.bytes_read}"
                f" parent_copy_bytes={budget.parent_copy_bytes}"
                f" parent_copy_sha_bytes={budget.parent_hash_bytes}"
                f" verified_snapshot_sha_bytes={budget.verified_snapshot_bytes}"
                f" completed_structure_bytes={budget.completed_structural_bytes}",
                file=sys.stderr, flush=True,
            )

    def guard() -> None:
        resource_check()
        current_qualification(connection, sid, qid)
        registered_projection(store, case, identity)
        current = root.stat()
        if (current.st_dev, current.st_ino) != (root_stat.st_dev, root_stat.st_ino):
            raise AdapterUnavailable()

    with trusted_local_resources(budget, on_exit=lambda: progress("FINISHED")) as resource_check:
        guard()
        manifest_sha, parent_sha, semantic_sha = manifest_pin(
            _metadata(diagnostic_report, budget), _metadata(evidence_report, budget),
            identity, chunk.index,
        )
        selection = RepresentativeSelection.model_validate({
            **original.model_dump(by_alias=True),
            "schema": "sf367-representative-selection-v1",
            "selected_decision_end": decision, "context_start": context_start,
            "context_end": context_end, "parent_index": chunk.index,
            "manifest_sha256": manifest_sha, "parent_raw_sha256": parent_sha,
            "size_policy": "OBSERVED_RESOURCE_ONLY",
        })
        verify_representative_selection(original, selection)
        stem = f"pass-1/chunk-{chunk.index:06d}"
        modes = frozenset(limits.accepted_raw_modes)
        sidecar = _metadata(root / (stem + ".meta.json"), budget, original=True, modes=modes)
        expected = {
            "acquisition_version": SF088_ACQUISITION_VERSION,
            "canonical_start": chunk.start.isoformat(), "canonical_end": chunk.end.isoformat(),
            "provider_start": chunk.provider_start, "provider_end": chunk.provider_end,
            "chunk_identity": chunk.identity, "raw_sha256": parent_sha,
            "semantic_sha256": semantic_sha, "row_count": chunk.expected_minutes,
            "duplicate_count": 0, "missing_count": 0,
        }
        if any(sidecar.get(k) != v for k, v in expected.items()):
            raise AdapterUnavailable()
        _verify_evidence_source_url(
            sidecar["request_url"], path="/v2/history/candles",
            params={"resolution": "1m", "symbol": SF088_SYMBOL,
                    "start": chunk.provider_start, "end": chunk.provider_end},
        )
        progress("SOURCE_METADATA")
        provenance: dict[str, object] = {}
        lanes, causes = read_saved_cohort(selection, custody, budget, resource_check, provenance)
        originals = {(v.path, v.profile): v for v in identity.lanes}
        old_proofs = anchor_receipt.provenance["validated_identities"]
        for lane in selection.sets:
            proof = provenance[lane.name]
            if not isinstance(proof, dict) or not isinstance(old_proofs, dict):
                raise AdapterUnavailable()
            prior = old_proofs[lane.name]
            if (not isinstance(prior, dict)
                    or any(proof.get(k) != v for k, v in prior.items())
                    or proof.get("scenario_run_id") != originals[lane.policy, lane.profile].run_id):
                raise AdapterUnavailable()
        progress("SAVED_EVIDENCE")
        binding = BoundaryBinding(
            schema="sf367-boundary-is-source-admission-v1",
            study_identity_sha256=digest(identity.canonical().encode()),
            qualification_sha256=qid, authority_sha256=identity.status_authority_sha256,
            evidence_manifest_sha256=manifest_sha,
            independent_audit_sha256=identity.original_audit_sha256,
            diagnostic_sha256=identity.source_diagnostic_id, parent_raw_sha256=parent_sha,
            chunk_identity=chunk.identity, chunk_start=chunk.start, chunk_end=chunk.end,
            size_policy="OBSERVED_RESOURCE_ONLY",
        )
        guard()
        reader = ApprovedObservedReader(
            root, (ObservedSizeRef(stem + ".json", parent_sha),), budget,
            accepted_modes=modes, check=resource_check,
        )
        projected = admit_boundary_parent(
            reader, stem + ".json", binding, authority_check=guard,
            resource_check=resource_check,
            allow_volume=(selection.disclosure.allow_context_volume
                          and selection.candle_binding.volume_unit == "CONTRACT_COUNT"),
        )
        progress("SOURCE_PROJECTED")
        guard()
        candles = [c for c in projected.candles if begin <= utc(c.bucket_start) < end]
        if len(candles) != (end - begin) // timedelta(minutes=1):
            raise AdapterUnavailable()
        view = project_approved_decision(lanes, causes, candles, selection)
        payload = view.model_dump(by_alias=True)
        for paths in payload["lanes"].values():
            for lane in paths.values():
                if lane["membership"] == "CREATED":
                    lane["r"] = WITHHELD_R
        view = AuthenticView.model_validate(payload)
        if (len(view.wire_bytes()) > limits.max_view_bytes
                or chart_categories(payload) != {
                    (path, profile): category for stamp, path, profile, category in rows
                    if stamp == decision
                }):
            raise AdapterUnavailable()
        lineage = BoundaryLineage.model_validate({
            "projector": "sf367-selective-json-v1", "chunk_identity": chunk.identity,
            "intersection_start": max(chunk.start, IS_START).isoformat(),
            "intersection_end": min(chunk.end, IS_END).isoformat(),
            "is_semantic_sha256": projected.is_semantic_sha256,
            "private_lineage_sha256": projected.private_lineage_sha256,
            "observed_resource_bytes": projected.observed_resource_bytes, "complete": True,
        })
        verify_boundary_lineage(selection, identity, lineage)
        receipt = Receipt.model_validate({
            "schema": "sf367-representative-publication-v1",
            "authority": AUTHORITY, "qualification_reference": QUALIFICATION,
            "payload_sha256": digest(view.wire_bytes()), "qualification_sha256": qid,
            "selection_sha256": digest(encoded(selection.model_dump(by_alias=True))),
            "creator_revision": revision,
            "provenance": {
                "selection": selection.model_dump(by_alias=True),
                "validated_identities": provenance,
                "anchor_authority_sha256": identity.status_authority_sha256,
                "boundary": lineage.model_dump(),
            },
        })
        guard()
        store.publish(slot, view, receipt)
        guard()
