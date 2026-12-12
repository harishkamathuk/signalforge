"""Bounded authenticated cohort preparation; no operator entry point yet.

Only retained scientific admission supplies the publication identity. Local
deployment readiness and the shared qualification-status bridge are required
before enabling authentic execution.
"""

from collections.abc import Callable
from pathlib import Path

from signalforge.explorer.artifact import digest, encoded
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.create_artifact import validate_retained_qualification
from signalforge.explorer.inspection_scope import InspectionSelection
from signalforge.explorer.inventory_projection import project_inventory
from signalforge.explorer.private_io import ApprovedReader, PinnedFileRef, ReadBudget
from signalforge.explorer.saved_evidence import admit_inventory_cohort
from signalforge.persistence.research_inventory import Projection
from signalforge.persistence.research_provenance import OriginalLane, StudyProvenance


def prepare_inventory(
    selection: InspectionSelection, custody_root: Path, qualification_raw: bytes,
    check: Callable[[], None],
) -> tuple[StudyProvenance, Projection]:
    """Verify retained qualification and exact custody, then project IS categories.

    Caller owns the bounded local execution policy and current qualification
    checks. No candle files, external services or database writes are used.
    """
    try:
        check()
        validate_retained_qualification(selection, qualification_raw)
        limits = selection.limits
        membership: dict[str, frozenset[str]] = {}
        absent = {".sf308-protected-active.json", ".sf308-verifier-active.json"}
        for lane in selection.sets:
            membership[lane.name] = frozenset({
                "source-quality.json", "strict-reference.json", "scenario-result.json",
                "actionable-decisions.json", "science-worker-receipt.json",
            })
            membership[lane.name + ".verified"] = frozenset({"source-replay-attestation.json"})
            absent.add(lane.name + ".staging")
        reader = ApprovedReader(
            custody_root,
            tuple(PinnedFileRef(ref.relative_path, ref.sha256, ref.size_bytes)
                  for lane in selection.sets for ref in lane.refs()),
            ReadBudget(limits.max_total_read_bytes, limits.max_original_file_count,
                       limits.max_component_bytes),
            membership=membership, absent=frozenset(absent), check=check,
        )
        validated: dict[str, object] = {}
        lanes, common = admit_inventory_cohort(selection, reader, provenance=validated)
        rows = project_inventory(lanes, common)
        source = selection.source_binding
        original = []
        config_hash: str | None = None
        for lane in sorted(selection.sets, key=lambda item: (item.policy, item.profile)):
            proof = validated[lane.name]
            if not isinstance(proof, dict) or not isinstance(proof["strategy"], dict):
                raise AdapterUnavailable()
            config = proof["strategy"]["config_hash"]
            if not isinstance(config, str) or (config_hash is not None and config_hash != config):
                raise AdapterUnavailable()
            config_hash = config
            original.append(OriginalLane.model_validate({
                "path": lane.policy, "profile": lane.profile,
                "run_id": proof["scenario_run_id"],
                "result_sha256": lane.components.scenario_result.sha256,
                "oracle_sha256": lane.components.actionable_decisions.sha256,
                "custody_sha256": digest(encoded(lane.records.model_dump())),
            }))
        provenance = StudyProvenance.model_validate({
            "qualification_id": digest(qualification_raw),
            "dataset_id": source.dataset_id, "source_content_hash": source.content_hash,
            "source_diagnostic_id": source.diagnostic_id,
            "original_audit_sha256": source.independent_audit_sha256,
            "matrix_sha256": source.matrix_sha256,
            "strategy_id": "btc_momentum_baseline_v0",
            "strategy_version": "0.1.0-experimental",
            "config_hash": config_hash, "engine_calculation_version": "engine-v1",
            "producer_revision": source.producer_revision,
            "verifier_revision": source.verifier_revision,
            "is_start": selection.is_start, "is_end": selection.is_end,
            "lanes": original,
        })
        check()
        reader.require_absent(".sf308-protected-active.json")
        reader.require_absent(".sf308-verifier-active.json")
        return provenance, rows
    except MemoryError:
        raise
    except Exception:
        raise AdapterUnavailable() from None
