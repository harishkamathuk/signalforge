"""Transactional research inventory; identity metadata is not scientific authority."""

import hashlib
import json
import re
from collections import Counter
from datetime import UTC, timedelta

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable
from signalforge.explorer.inventory_projection import CATEGORIES
from signalforge.explorer.scope import LANES, utc
from signalforge.persistence.research_models import decisions, outcomes, qualifications, studies
from signalforge.persistence.research_provenance import StudyProvenance, parse_provenance

Projection = tuple[tuple[str, str, str, str], ...]


def _validate(rows: Projection) -> set[str]:
    keys: dict[str, set[tuple[str, str]]] = {}
    if tuple(sorted(rows)) != rows:
        raise AdapterUnavailable()
    for key, path, profile, category in rows:
        instant = utc(key)
        lane = (path, profile)
        seen = keys.setdefault(key, set())
        if (not IS_START < instant <= IS_END
                or (instant - IS_START) % timedelta(minutes=5) != timedelta(0)
                or lane not in LANES or lane in seen or category not in CATEGORIES
                or (instant == IS_END and category not in ("BLOCKED", "CENSORED"))):
            raise AdapterUnavailable()
        seen.add(lane)
    if any(seen != LANES for seen in keys.values()):
        raise AdapterUnavailable()
    return set(keys)


def _digest(rows: Projection) -> str:
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def _require_identity(value: str) -> None:
    if not re.fullmatch(r"[0-9a-f]{64}", value):
        raise AdapterUnavailable()


def _load(
    connection: Connection, study_id: str,
) -> tuple[Projection, int, str, str | None]:
    # All reads use one statement snapshot: concurrent invalidation cannot
    # produce a mixture of status and counts from different statements.
    result = connection.execute(
        sa.select(
            studies.c.qualification_id, studies.c.projection_sha256,
            studies.c.decision_count, studies.c.classification,
            studies.c.provenance, studies.c.provenance_sha256,
            decisions.c.decision_end,
            outcomes.c.path, outcomes.c.profile, outcomes.c.category,
        ).select_from(
            studies.join(qualifications).outerjoin(decisions).outerjoin(
                outcomes,
                sa.and_(outcomes.c.study_id == decisions.c.study_id,
                        outcomes.c.decision_end == decisions.c.decision_end),
            )
        ).where(studies.c.study_id == study_id, qualifications.c.valid.is_(True))
    ).all()
    if not result:
        raise AdapterUnavailable()
    first = result[0]
    if first.classification not in ("FICTIONAL", "AUTHENTIC"):
        raise AdapterUnavailable()
    if (first.classification == "AUTHENTIC") != (first.provenance is not None):
        raise AdapterUnavailable()
    if (first.provenance is None) != (first.provenance_sha256 is None):
        raise AdapterUnavailable()
    if first.provenance is not None:
        identity = parse_provenance(first.provenance, first.provenance_sha256)
        if identity.study_id() != study_id or identity.qualification_id != first.qualification_id:
            raise AdapterUnavailable()
    rows: list[tuple[str, str, str, str]] = []
    for row in result:
        if row.decision_end is None:
            if first.decision_count != 0:
                raise AdapterUnavailable()
            continue
        if any(value is None for value in (row.path, row.profile, row.category)):
            raise AdapterUnavailable()
        rows.append((row.decision_end.astimezone(UTC).isoformat(),
                     row.path, row.profile, row.category))
    projection = tuple(sorted(rows))
    if len(_validate(projection)) != first.decision_count:
        raise AdapterUnavailable()
    if _digest(projection) != first.projection_sha256:
        raise AdapterUnavailable()
    return projection, first.decision_count, first.qualification_id, first.provenance


def import_fictional_projection(
    connection: Connection, study_id: str, qualification_id: str, rows: Projection,
) -> bool:
    """Persist an entire fictional study or verify an identical existing import.

    Caller owns transaction/commit. A savepoint rolls back every staged row on
    failure. The IDs are synthetic test pins, not evidence of qualification.
    Returns True for a new import, False for an exact existing import.
    """
    return _publish_projection(connection, study_id, qualification_id, rows, None)


def _publish_projection(
    connection: Connection, study_id: str, qualification_id: str, rows: Projection,
    provenance: StudyProvenance | None,
) -> bool:
    # Internal storage primitive; authentic admission and current qualification
    # checks must be established by the caller, not by a supplied identity.
    if connection.dialect.name != "postgresql" or not connection.in_transaction():
        raise AdapterUnavailable()
    _require_identity(study_id)
    _require_identity(qualification_id)
    keys = _validate(rows)
    raw = provenance.canonical() if provenance is not None else None
    provenance_hash = hashlib.sha256(raw.encode()).hexdigest() if raw is not None else None
    if provenance is not None:
        if provenance_hash is None or raw is None:
            raise AdapterUnavailable()
        checked = parse_provenance(raw, provenance_hash)
        if checked.study_id() != study_id or checked.qualification_id != qualification_id:
            raise AdapterUnavailable()
    with connection.begin_nested():
        connection.execute(insert(qualifications).values(
            qualification_id=qualification_id, valid=True,
        ).on_conflict_do_nothing())
        # Serialise qualification changes and same-qualification publications.
        valid = connection.scalar(sa.select(qualifications.c.valid).where(
            qualifications.c.qualification_id == qualification_id,
        ).with_for_update())
        if valid is not True:
            raise AdapterUnavailable()
        created = connection.scalar(insert(studies).values(
            study_id=study_id, qualification_id=qualification_id,
            projection_sha256=_digest(rows), decision_count=len(keys),
            classification="AUTHENTIC" if provenance is not None else "FICTIONAL",
            provenance=raw, provenance_sha256=provenance_hash,
        ).on_conflict_do_nothing().returning(studies.c.study_id))
        if created is None:
            old, _, qualification, old_provenance = _load(connection, study_id)
            if old != rows or qualification != qualification_id or old_provenance != raw:
                raise AdapterUnavailable()
            return False
        if keys:
            connection.execute(decisions.insert(), [
                {"study_id": study_id, "decision_end": utc(key)} for key in sorted(keys)
            ])
            connection.execute(outcomes.insert(), [
                {"study_id": study_id, "decision_end": utc(key), "path": path,
                 "profile": profile, "category": category}
                for key, path, profile, category in rows
            ])
        _load(connection, study_id)
        return True


def read_inventory(connection: Connection, study_id: str) -> dict[str, object]:
    """Read and reconcile the persisted projection, never original evidence.

    Counts remain independent per scenario. The B1 full projection integrity
    check is intentional; indexed pagination/SQL aggregation is a later API
    increment, not a measured performance claim.
    """
    _require_identity(study_id)
    rows, count, _, provenance = _load(connection, study_id)
    # Until the shared qualification-status boundary is wired, the existing
    # B1 reader must never expose authentic publications.
    if provenance is not None:
        raise AdapterUnavailable()
    return _inventory(rows, count)


def _inventory(rows: Projection, count: int) -> dict[str, object]:
    counts = Counter((path, profile, category) for _, path, profile, category in rows)
    candidates = {key for key, _, _, _ in rows if utc(key) < IS_END}
    candidates.difference_update(
        key for key, _, _, category in rows if category in ("CENSORED", "UNSUPPORTED")
    )
    scenarios = []
    for path, profile in sorted(LANES):
        category_counts = {c.lower(): counts[path, profile, c] for c in CATEGORIES}
        scenarios.append({
            "path": path, "profile": profile, "actionable": count,
            "created": count - category_counts["blocked"],
            "completed_modeled": category_counts["target"] + category_counts["stop"],
            **category_counts,
        })
    return {
        "schema": "sf335-research-inventory-v1", "window": "IS",
        "execution_valid": False, "certainty": "SCENARIO_CONDITIONED",
        "unique_actionable": count,
        "lifecycle_candidates_not_chart_qualified": len(candidates),
        "exact_split_decisions": len({key for key, _, _, _ in rows if utc(key) == IS_END}),
        "scenarios": scenarios,
    }


def invalidate_qualification(connection: Connection, qualification_id: str) -> None:
    """Invalidate every dependent study; no ordinary reactivation operation."""
    _require_identity(qualification_id)
    if not connection.in_transaction():
        raise AdapterUnavailable()
    result = connection.execute(qualifications.update().where(
        qualifications.c.qualification_id == qualification_id,
    ).values(valid=False).returning(qualifications.c.qualification_id))
    if result.scalar_one_or_none() is None:
        raise AdapterUnavailable()
