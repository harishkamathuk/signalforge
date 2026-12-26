"""Transactional research inventory; identity metadata is not scientific authority."""

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, timedelta
from itertools import pairwise

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable
from signalforge.explorer.inventory_projection import CATEGORIES
from signalforge.explorer.scope import LANES, utc
from signalforge.persistence.research_models import decisions, outcomes, qualifications, studies
from signalforge.persistence.research_provenance import StudyProvenance, parse_provenance

Projection = tuple[tuple[str, str, str, str], ...]


@dataclass(frozen=True)
class VerifiedStudyHeader:
    """Verified single-study metadata returned by PostgreSQL canonical verification."""

    study_id: str
    qualification_id: str
    projection_sha256: str
    decision_count: int
    classification: str
    provenance: str | None
    provenance_sha256: str | None
    identity: StudyProvenance | None


_VERIFY_PROJECTION_SQL = sa.text("""
SELECT
    s.qualification_id,
    s.projection_sha256,
    s.decision_count,
    s.classification,
    s.provenance,
    s.provenance_sha256,
    (SELECT count(*) FROM research_decisions d WHERE d.study_id = s.study_id)
        AS actual_decisions,
    (SELECT count(*) FROM research_outcomes o WHERE o.study_id = s.study_id)
        AS actual_outcomes,
    (SELECT count(*) FROM research_decisions d
     WHERE d.study_id = s.study_id
       AND (SELECT count(*) FROM research_outcomes o
            WHERE o.study_id = d.study_id
              AND o.decision_end = d.decision_end) != 4)
        AS orphan_decisions,
    (SELECT count(*) FROM research_outcomes o
     WHERE o.study_id = s.study_id
       AND NOT (
           o.decision_end > :is_start
           AND o.decision_end <= :is_end
           AND date_trunc('minute', o.decision_end AT TIME ZONE 'UTC')
               = (o.decision_end AT TIME ZONE 'UTC')
           AND (EXTRACT(EPOCH FROM (o.decision_end - :is_start))::bigint % 300) = 0
           AND (o.path, o.profile) IN (
               ('BTC_OHLC_PATH_V1', 'ADVERSE_RAW'),
               ('BTC_OHLC_PATH_V1', 'REFERENCE_RAW'),
               ('BTC_OLHC_PATH_V1', 'ADVERSE_RAW'),
               ('BTC_OLHC_PATH_V1', 'REFERENCE_RAW')
           )
           AND o.category IN (
               'TARGET', 'STOP', 'EXPIRED', 'BLOCKED', 'CENSORED', 'UNSUPPORTED'
           )
           AND (o.decision_end < :is_end OR o.category IN ('BLOCKED', 'CENSORED'))
       ))
        AS invalid_outcomes,
    (SELECT encode(sha256(convert_to(
        '[' || coalesce(string_agg(
            '["' || to_char(o.decision_end AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS+00:00')
            || '","' || o.path || '","' || o.profile || '","' || o.category || '"]',
            ',' ORDER BY
                to_char(o.decision_end AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS+00:00')
                    COLLATE "C",
                o.path COLLATE "C",
                o.profile COLLATE "C",
                o.category COLLATE "C"
        ), '') || ']',
        'UTF8'
    )), 'hex') FROM research_outcomes o WHERE o.study_id = s.study_id)
        AS computed_projection_sha256
FROM research_studies s
JOIN research_qualifications q ON q.qualification_id = s.qualification_id
WHERE s.study_id = :study_id
  AND q.valid IS TRUE
""")

_INVENTORY_COUNTS_SQL = sa.text("""
SELECT o.path, o.profile, o.category, count(*) AS cnt
FROM research_outcomes o
WHERE o.study_id = :study_id
GROUP BY o.path, o.profile, o.category
""")

_INVENTORY_DECISION_SUMMARY_SQL = sa.text("""
SELECT
    count(*) FILTER (
        WHERE d.decision_end < :is_end
          AND NOT EXISTS (
              SELECT 1 FROM research_outcomes o
              WHERE o.study_id = d.study_id
                AND o.decision_end = d.decision_end
                AND o.category IN ('CENSORED', 'UNSUPPORTED')
          )
    ) AS lifecycle_candidates,
    count(*) FILTER (WHERE d.decision_end = :is_end) AS exact_split
FROM research_decisions d
WHERE d.study_id = :study_id
""")

_DECISION_LANES_SQL = sa.text("""
SELECT o.path, o.profile, o.category
FROM research_outcomes o
WHERE o.study_id = :study_id
  AND o.decision_end = :decision_end
ORDER BY o.path COLLATE "C", o.profile COLLATE "C"
""")


def _validate(rows: Projection) -> set[str]:
    if any(a > b for a, b in pairwise(rows)):
        raise AdapterUnavailable()
    keys: dict[str, set[tuple[str, str]]] = {}
    is_end_key: dict[str, bool] = {}
    for key, path, profile, category in rows:
        seen = keys.get(key)
        if seen is None:
            instant = utc(key)
            if (not IS_START < instant <= IS_END
                    or (instant - IS_START) % timedelta(minutes=5) != timedelta(0)):
                raise AdapterUnavailable()
            seen = set()
            keys[key] = seen
            is_end_key[key] = instant == IS_END
        lane = (path, profile)
        if (lane not in LANES or lane in seen or category not in CATEGORIES
                or (is_end_key[key] and category not in ("BLOCKED", "CENSORED"))):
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


def _verify_projection_sql(connection: Connection, study_id: str) -> VerifiedStudyHeader:
    """Verify live DB qualification, provenance, _validate invariants and projection_sha256."""
    if getattr(getattr(connection, "dialect", None), "name", None) != "postgresql":
        raise AdapterUnavailable()
    row = connection.execute(
        _VERIFY_PROJECTION_SQL,
        {"study_id": study_id, "is_start": IS_START, "is_end": IS_END},
    ).one_or_none()
    if row is None:
        raise AdapterUnavailable()
    if row.classification not in ("FICTIONAL", "AUTHENTIC"):
        raise AdapterUnavailable()
    if (row.classification == "AUTHENTIC") != (row.provenance is not None):
        raise AdapterUnavailable()
    if (row.provenance is None) != (row.provenance_sha256 is None):
        raise AdapterUnavailable()
    identity: StudyProvenance | None = None
    if row.provenance is not None:
        identity = parse_provenance(row.provenance, row.provenance_sha256)
        if identity.study_id() != study_id or identity.qualification_id != row.qualification_id:
            raise AdapterUnavailable()
    if (
        row.actual_decisions != row.decision_count
        or row.actual_outcomes != row.decision_count * 4
        or row.orphan_decisions != 0
        or row.invalid_outcomes != 0
        or row.computed_projection_sha256 != row.projection_sha256
    ):
        raise AdapterUnavailable()
    return VerifiedStudyHeader(
        study_id=study_id,
        qualification_id=row.qualification_id,
        projection_sha256=row.projection_sha256,
        decision_count=row.decision_count,
        classification=row.classification,
        provenance=row.provenance,
        provenance_sha256=row.provenance_sha256,
        identity=identity,
    )


def _inventory_sql(connection: Connection, study_id: str, count: int) -> dict[str, object]:
    """Compute exact _inventory(rows, count) summary from SQL within the verified snapshot."""
    counts: Counter[tuple[str, str, str]] = Counter()
    for row in connection.execute(_INVENTORY_COUNTS_SQL, {"study_id": study_id}):
        counts[str(row.path), str(row.profile), str(row.category)] = int(row.cnt)
    summary = connection.execute(
        _INVENTORY_DECISION_SUMMARY_SQL, {"study_id": study_id, "is_end": IS_END},
    ).one()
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
        "lifecycle_candidates_not_chart_qualified": int(summary.lifecycle_candidates),
        "exact_split_decisions": int(summary.exact_split),
        "scenarios": scenarios,
    }


def _decision_lanes_sql(
    connection: Connection, study_id: str, key: str,
) -> list[dict[str, str]]:
    """Fetch the exact four canonical lanes for one decision within the verified snapshot."""
    try:
        instant = utc(key)
    except ValueError:
        raise AdapterUnavailable() from None
    if instant.isoformat() != key:
        raise AdapterUnavailable()
    rows = connection.execute(
        _DECISION_LANES_SQL, {"study_id": study_id, "decision_end": instant},
    ).all()
    if len(rows) != 4:
        raise AdapterUnavailable()
    return [
        {
            "path": str(row.path),
            "profile": str(row.profile),
            "category": str(row.category),
            "membership": "BLOCKED" if str(row.category) == "BLOCKED" else "CREATED",
        }
        for row in rows
    ]


def _load(
    connection: Connection, study_id: str,
) -> tuple[Projection, int, str, str | None]:
    # Single-statement snapshot: PK filter binds every outcome row to the exact
    # same studies row; deterministic row_number() projects singleton header
    # fields (including ~2KB provenance) on row 1 only, including empty studies.
    order_cols = (
        decisions.c.decision_end.asc().nulls_first(),
        outcomes.c.path.collate("C").asc().nulls_first(),
        outcomes.c.profile.collate("C").asc().nulls_first(),
        outcomes.c.category.collate("C").asc().nulls_first(),
    )
    rn = sa.func.row_number().over(order_by=order_cols)
    result = connection.execute(
        sa.select(
            sa.case((rn == 1, studies.c.qualification_id)).label("qualification_id"),
            sa.case((rn == 1, studies.c.projection_sha256)).label("projection_sha256"),
            sa.case((rn == 1, studies.c.decision_count)).label("decision_count"),
            sa.case((rn == 1, studies.c.classification)).label("classification"),
            sa.case((rn == 1, studies.c.provenance)).label("provenance"),
            sa.case((rn == 1, studies.c.provenance_sha256)).label("provenance_sha256"),
            decisions.c.decision_end,
            outcomes.c.path, outcomes.c.profile, outcomes.c.category,
        ).select_from(
            studies.join(qualifications).outerjoin(decisions).outerjoin(
                outcomes,
                sa.and_(outcomes.c.study_id == decisions.c.study_id,
                        outcomes.c.decision_end == decisions.c.decision_end),
            )
        ).where(studies.c.study_id == study_id, qualifications.c.valid.is_(True))
        .order_by(*order_cols)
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
