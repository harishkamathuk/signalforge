"""Bounded authenticated cohort preparation and owner-local publication."""

import os
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from signalforge.explorer.artifact import (
    ArtifactStore,
    QualificationStatus,
    Registration,
    digest,
    encoded,
    metadata,
    read_private,
)
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.create_artifact import validate_retained_qualification
from signalforge.explorer.inspection_scope import InspectionSelection
from signalforge.explorer.inventory_projection import project_inventory
from signalforge.explorer.private_io import ApprovedReader, PinnedFileRef, ReadBudget
from signalforge.explorer.saved_evidence import admit_inventory_cohort
from signalforge.persistence.research_inventory import (
    Projection,
    _inventory,
    _load,
    _publish_projection,
)
from signalforge.persistence.research_models import qualifications, studies
from signalforge.persistence.research_provenance import OriginalLane, StudyProvenance


def prepare_inventory(
    selection: InspectionSelection, custody_root: Path, qualification_raw: bytes,
    check: Callable[[], None], *, authority_sha256: str,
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
        original: list[OriginalLane] = []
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
            "status_authority_sha256": authority_sha256,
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


def authority_identity(store: ArtifactStore, case: str) -> str:
    """Bind the canonical directory instance, location and immutable registration.

    Copies and replacement directories are distinct authorities even when their
    bytes match. The trusted owner must not restore status files in place without
    the SF-369 recovery procedure.
    """
    key = store._key(case)
    root = store.root
    stat = root.stat()
    registration = read_private(root / "registrations" / (key + ".json"), 4096)
    return digest(encoded({
        "domain": "sf365-status-authority-v1",
        "root": str(root), "device": stat.st_dev, "inode": stat.st_ino,
        "case": key, "registration": digest(registration),
    }))


def require_current_qualification(store: ArtifactStore, case: str, qid: str) -> None:
    """Use the existing private qualification authority, not original evidence.

    Require the explicitly registered case and deny missing, revoked, invalid
    or superseded registrations. The trusted owner retains the canonical store.
    """
    try:
        key = store._key(case)
        registration = Registration.model_validate(metadata(read_private(
            store.root / "registrations" / (key + ".json"), 4096,
        )))
        if registration.qualification_sha256 != qid:
            raise AdapterUnavailable()
        store.load(case)
        status = QualificationStatus.model_validate(metadata(read_private(
            store.root / "qualifications" / (qid + ".json"), 4096,
        )))
        if (status.qualification_sha256 != qid or status.state != "VALID"
                or os.path.lexists(store.root / "projection.revoked")):
            raise AdapterUnavailable()
    except Exception:
        raise AdapterUnavailable() from None


def publish_inventory(
    connection: Connection, selection: InspectionSelection, custody_root: Path,
    qualification_raw: bytes, store: ArtifactStore, case: str,
    check: Callable[[], None],
) -> tuple[str, bool]:
    """Authenticate and stage a complete inventory; caller owns final commit."""
    qid = digest(qualification_raw)

    def guard() -> None:
        check()
        require_current_qualification(store, case, qid)

    guard()
    authority = authority_identity(store, case)
    provenance, rows = prepare_inventory(
        selection, custody_root, qualification_raw, guard, authority_sha256=authority,
    )
    sid = provenance.study_id()
    with connection.begin_nested():
        guard()
        created = _publish_projection(connection, sid, qid, rows, provenance)
        guard()
    return sid, created


T = TypeVar("T")


def read_admitted_projection(
    connection: Connection, study_id: str, store: ArtifactStore, case: str,
    render: Callable[[Projection, int, StudyProvenance], T],
) -> T:
    """Render from one validated snapshot bracketed by canonical authority checks."""
    rows, count, qid, provenance = _load(connection, study_id)
    if provenance is None:
        raise AdapterUnavailable()
    identity = StudyProvenance.model_validate_json(provenance)
    if identity.status_authority_sha256 != authority_identity(store, case):
        raise AdapterUnavailable()
    require_current_qualification(store, case, qid)
    result = render(rows, count, identity)
    require_current_qualification(store, case, qid)
    if identity.status_authority_sha256 != authority_identity(store, case):
        raise AdapterUnavailable()
    return result


def read_admitted_inventory(
    connection: Connection, study_id: str, store: ArtifactStore, case: str,
) -> dict[str, object]:
    """Read PostgreSQL plus small private status records, never original custody."""
    return read_admitted_projection(
        connection, study_id, store, case, lambda rows, count, _: _inventory(rows, count),
    )


def reconcile_inventory(
    connection: Connection, store: ArtifactStore, case: str,
) -> str:
    """Find the unique committed authentic study for this registration, no originals."""
    key = store._key(case)
    reg = Registration.model_validate(metadata(read_private(
        store.root / "registrations" / (key + ".json"), 4096,
    )))
    ids: list[object] = list(connection.scalars(sa.select(studies.c.study_id).where(
        studies.c.qualification_id == reg.qualification_sha256,
        studies.c.classification == "AUTHENTIC",
    )).all())
    if len(ids) != 1:
        raise AdapterUnavailable()
    sid = ids[0]
    if not isinstance(sid, str):
        raise AdapterUnavailable()
    read_admitted_inventory(connection, sid, store, case)
    return sid


def invalidate_admitted_qualification(
    connection: Connection, store: ArtifactStore, case: str,
) -> None:
    """Durably deny via existing file authority first, then latch PostgreSQL.

    Caller commits the database transaction. An interruption leaves the
    canonical file denial effective; repeat reconciliation is safe.
    """
    key = store._key(case)
    reg = Registration.model_validate(metadata(read_private(
        store.root / "registrations" / (key + ".json"), 4096,
    )))
    qid = reg.qualification_sha256
    rows: list[object] = list(connection.execute(sa.select(studies.c.provenance).where(
        studies.c.qualification_id == qid, studies.c.classification == "AUTHENTIC",
    )).scalars().all())
    if not rows or any(
        not isinstance(raw, str) or StudyProvenance.model_validate_json(raw).status_authority_sha256
        != authority_identity(store, case) for raw in rows
    ):
        raise AdapterUnavailable()
    store.set_status(case, permission="ACTIVE", qualification="INVALID")
    connection.execute(qualifications.update().where(
        qualifications.c.qualification_id == qid,
    ).values(valid=False))
