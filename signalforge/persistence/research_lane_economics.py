"""SF-514 (D-ECON-1-R1) additive decision-level lane economics overlay.

Preserves immutable research_charts / research_chart_lanes rows and chart_sha256,
enforces eligibility-before-access on canonical lifecycle metadata, binds every
persisted R record to study/qualification/decision/lane/opportunity/result_sha256
via a domain-separated digest, and preserves exact finite str(Decimal) source text.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable
from signalforge.explorer.scope import LANES, LaneKey, utc
from signalforge.persistence.research_models import (
    chart_lane_economics,
    chart_lanes,
    charts,
    outcomes,
    qualifications,
    studies,
)
from signalforge.persistence.research_provenance import parse_provenance

OVERLAY_DOMAIN = "sf514-chart-lane-economics-v1"
SOURCE_SCHEMA = "scenario-result-v2"
SOURCE_FIELD = "r"
NO_ELIGIBLE_CANDIDATE = "NO_ELIGIBLE_CANDIDATE"

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_FINITE_DECIMAL_RE = re.compile(r"^[+-]?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?$")
_CLOSED_CATEGORIES = frozenset({"TARGET", "STOP"})
_MIXED_OTHER_CATEGORIES = frozenset({"BLOCKED", "EXPIRED"})


def _canonical_json(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _require_hex64(value: object, name: str) -> str:
    if type(value) is not str or not _HEX64_RE.fullmatch(value):
        raise ValueError(f"{name} must be a 64-char lowercase hex SHA-256")
    return value


def _require_non_empty_str(value: object, name: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _require_exact_finite_decimal_text(value: object, name: str) -> str:
    """Validate exact str(Decimal) source text without normalizing or rounding (REV-ECON-R1-04)."""
    if isinstance(value, bool) or isinstance(value, float):
        raise ValueError(f"{name} must be an exact finite decimal string or Decimal, not float")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"{name} must be finite")
        text = str(value)
    elif type(value) is str:
        text = value
    else:
        raise ValueError(f"{name} must be an exact finite decimal string or Decimal")
    if not _FINITE_DECIMAL_RE.fullmatch(text):
        raise ValueError(f"{name} is not a valid finite decimal string: {text!r}")
    try:
        parsed = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"{name} is not a valid decimal") from exc
    if not parsed.is_finite():
        raise ValueError(f"{name} must be finite")
    return text


def compute_overlay_sha256(
    *,
    study_id: str,
    qualification_id: str,
    classification: str,
    decision_end: str,
    path: str,
    profile: str,
    source_schema: str,
    source_field: str,
    opportunity_id: str,
    result_sha256: str,
    r_status: str,
    r_reason_code: str | None,
    r_text: str | None,
) -> str:
    """Compute domain-separated SHA-256 over full identity, state, and exact value."""
    return _sha256(
        _canonical_json(
            {
                "domain": OVERLAY_DOMAIN,
                "study_id": study_id,
                "qualification_id": qualification_id,
                "classification": classification,
                "decision_end": decision_end,
                "path": path,
                "profile": profile,
                "source_schema": source_schema,
                "source_field": source_field,
                "opportunity_id": opportunity_id,
                "result_sha256": result_sha256,
                "r_status": r_status,
                "r_reason_code": r_reason_code,
                "r_text": r_text,
            }
        )
    )


@dataclass(frozen=True, slots=True)
class ValidatedLaneEconomicsOverlay:
    """One verified CREATED lane economics overlay row bound to source provenance."""

    study_id: str
    qualification_id: str
    classification: str
    decision_end: str
    path: str
    profile: str
    source_schema: str
    source_field: str
    opportunity_id: str
    result_sha256: str
    r_status: str
    r_reason_code: str | None
    r_text: str | None
    overlay_sha256: str

    def wire_value(self) -> dict[str, str]:
        if self.r_status == "SAVED":
            assert self.r_text is not None
            return {"status": "SAVED", "value": self.r_text}
        assert self.r_reason_code is not None
        return {"status": self.r_status, "reason_code": self.r_reason_code}


def extract_lane_economics_overlay(
    outcome: Mapping[str, Any],
    *,
    study_id: str,
    qualification_id: str,
    classification: str,
    decision_end: str,
    path: str,
    profile: str,
    result_sha256: str,
    source_schema: str = SOURCE_SCHEMA,
) -> ValidatedLaneEconomicsOverlay:
    """Extract lane R strictly via eligibility-before-access (REV-ECON-R1-01).

    Never accesses ``outcome["r"]`` (or any OOS outcome value/sign/reason) when
    the outcome is boundary-censored, EXPIRED, or otherwise ineligible.
    """
    _require_hex64(study_id, "study_id")
    _require_hex64(qualification_id, "qualification_id")
    if classification not in ("FICTIONAL", "AUTHENTIC"):
        raise ValueError("classification must be FICTIONAL or AUTHENTIC")
    if (path, profile) not in LANES:
        raise ValueError(f"Unsupported canonical lane: {(path, profile)!r}")
    _require_hex64(result_sha256, "result_sha256")
    if source_schema != SOURCE_SCHEMA:
        raise ValueError(f"Unsupported source_schema: {source_schema!r}")

    end_dt = utc(decision_end)
    if not (IS_START < end_dt <= IS_END) or (end_dt - IS_START) % timedelta(minutes=5):
        raise ValueError("decision_end outside canonical IS 5m grid")
    canonical_end = end_dt.isoformat()
    start_dt = end_dt - timedelta(minutes=5)

    # Read permitted lifecycle metadata ONLY before touching economic field 'r'.
    opportunity_id = _require_non_empty_str(outcome.get("opportunity_id"), "opportunity_id")
    sig_start = utc(_require_non_empty_str(outcome.get("signal_interval_start"), "sig_start"))
    sig_end = utc(_require_non_empty_str(outcome.get("signal_interval_end"), "sig_end"))
    if sig_start != start_dt or sig_end != end_dt:
        raise ValueError("Outcome signal interval does not match decision_end")

    terminal_dt = utc(
        _require_non_empty_str(outcome.get("terminal_event_bucket"), "terminal_event_bucket")
    )
    if terminal_dt < end_dt:
        raise ValueError("terminal_event_bucket precedes decision_end")

    state = outcome.get("state")
    reason = outcome.get("reason")
    entry_raw = outcome.get("entry_bucket")
    exit_raw = outcome.get("exit_bucket")

    r_status: str
    r_reason_code: str | None
    r_text: str | None

    # Canonical SF-308 IS cutoff containment (sf308_is_economic_report.py:55-72):
    # Any outcome whose terminal event is at or beyond IS_END — except exact-split
    # VALIDITY_WINDOW_END expiry — is boundary-censored. Never read outcome["r"].
    is_exact_split_expiry = (
        terminal_dt == IS_END and state == "EXPIRED" and reason == "VALIDITY_WINDOW_END"
    )
    if terminal_dt >= IS_END and not is_exact_split_expiry:
        r_status = "WITHHELD"
        r_reason_code = "BOUNDARY_CENSORED"
        r_text = None
    elif state == "EXPIRED" and reason in ("PRE_ENTRY_INVALIDATION", "VALIDITY_WINDOW_END"):
        if entry_raw is not None or exit_raw is not None:
            raise ValueError("EXPIRED outcome must not carry entry_bucket or exit_bucket")
        r_status = "NOT_APPLICABLE"
        r_reason_code = "NO_FILL"
        r_text = None
    elif state == "CLOSED" and reason in ("STOP", "TARGET"):
        if entry_raw is None or exit_raw is None:
            raise ValueError("CLOSED outcome requires entry_bucket and exit_bucket")
        entry_dt = utc(_require_non_empty_str(entry_raw, "entry_bucket"))
        exit_dt = utc(_require_non_empty_str(exit_raw, "exit_bucket"))
        if not (end_dt <= entry_dt <= exit_dt == terminal_dt):
            raise ValueError("CLOSED outcome bucket chronology invalid")
        if entry_dt >= IS_END or exit_dt >= IS_END:
            # Cross-window closed is boundary-censored; never read outcome["r"].
            r_status = "WITHHELD"
            r_reason_code = "BOUNDARY_CENSORED"
            r_text = None
        else:
            # Eligible wholly IS-contained CLOSED STOP/TARGET outcome: NOW access 'r'.
            raw_r = outcome.get(SOURCE_FIELD)
            if raw_r is None:
                r_status = "UNAVAILABLE"
                r_reason_code = "NOT_RECORDED"
                r_text = None
            else:
                r_status = "SAVED"
                r_reason_code = None
                r_text = _require_exact_finite_decimal_text(raw_r, "outcome.r")
    else:
        raise ValueError(f"Unsupported or invalid outcome lifecycle state/reason: {state!r}")

    digest = compute_overlay_sha256(
        study_id=study_id,
        qualification_id=qualification_id,
        classification=classification,
        decision_end=canonical_end,
        path=path,
        profile=profile,
        source_schema=source_schema,
        source_field=SOURCE_FIELD,
        opportunity_id=opportunity_id,
        result_sha256=result_sha256,
        r_status=r_status,
        r_reason_code=r_reason_code,
        r_text=r_text,
    )
    return ValidatedLaneEconomicsOverlay(
        study_id=study_id,
        qualification_id=qualification_id,
        classification=classification,
        decision_end=canonical_end,
        path=path,
        profile=profile,
        source_schema=source_schema,
        source_field=SOURCE_FIELD,
        opportunity_id=opportunity_id,
        result_sha256=result_sha256,
        r_status=r_status,
        r_reason_code=r_reason_code,
        r_text=r_text,
        overlay_sha256=digest,
    )


@dataclass(frozen=True, slots=True)
class RepresentativeCandidateSelection:
    """Deterministic metadata-only candidate selection (REV-ECON-R1-05)."""

    earliest_four_closed: str
    earliest_mixed_closed: str


def select_representative_candidates(
    connection: Connection,
    study_id: str,
) -> RepresentativeCandidateSelection:
    """Select deterministic representative decisions strictly from non-economic metadata.

    Queries only ``research_outcomes`` (categorical outcomes) joined with
    ``research_charts`` (ensuring a supported chart already exists; REV-ECON-R1-06).
    Never inspects R, prices, or win/loss direction. Returns ``NO_ELIGIBLE_CANDIDATE``
    truthfully when no candidate satisfies a category.
    """
    _require_hex64(study_id, "study_id")
    rows = connection.execute(
        sa.select(
            outcomes.c.decision_end,
            outcomes.c.path,
            outcomes.c.profile,
            outcomes.c.category,
        )
        .select_from(
            outcomes.join(
                charts,
                sa.and_(
                    outcomes.c.study_id == charts.c.study_id,
                    outcomes.c.decision_end == charts.c.decision_end,
                ),
            )
        )
        .where(
            outcomes.c.study_id == study_id,
            outcomes.c.decision_end < IS_END,
        )
        .order_by(outcomes.c.decision_end, outcomes.c.path, outcomes.c.profile)
    ).all()

    by_decision: dict[str, dict[LaneKey, str]] = {}
    for row in rows:
        key = row.decision_end.isoformat()
        by_decision.setdefault(key, {})[(row.path, row.profile)] = row.category

    earliest_four_closed = NO_ELIGIBLE_CANDIDATE
    earliest_mixed_closed = NO_ELIGIBLE_CANDIDATE
    for decision_end in sorted(by_decision):
        lane_cats = by_decision[decision_end]
        if set(lane_cats.keys()) != LANES:
            continue
        cats = set(lane_cats.values())
        if earliest_four_closed == NO_ELIGIBLE_CANDIDATE and cats <= _CLOSED_CATEGORIES:
            earliest_four_closed = decision_end
        if (
            earliest_mixed_closed == NO_ELIGIBLE_CANDIDATE
            and bool(cats & _CLOSED_CATEGORIES)
            and bool(cats & _MIXED_OTHER_CATEGORIES)
        ):
            earliest_mixed_closed = decision_end
        if (
            earliest_four_closed != NO_ELIGIBLE_CANDIDATE
            and earliest_mixed_closed != NO_ELIGIBLE_CANDIDATE
        ):
            break

    return RepresentativeCandidateSelection(
        earliest_four_closed=earliest_four_closed,
        earliest_mixed_closed=earliest_mixed_closed,
    )


def publish_decision_lane_economics(
    connection: Connection,
    study_id: str,
    decision_end: str,
    overlays: tuple[ValidatedLaneEconomicsOverlay, ...],
) -> bool:
    """Atomically publish lane economics overlays for one charted decision (REV-ECON-R1-03).

    Returns True when newly inserted, False on exact idempotent retry, and raises
    ValueError / AdapterUnavailable fail-closed on any identity, qualification,
    provenance, chart-existence, or payload conflict.
    """
    if connection.dialect.name != "postgresql" or not connection.in_transaction():
        raise AdapterUnavailable()
    _require_hex64(study_id, "study_id")
    end_dt = utc(decision_end)
    canonical_end = end_dt.isoformat()
    if not overlays:
        raise ValueError("overlays must not be empty")

    with connection.begin_nested():
        study_row = connection.execute(
            sa.select(
                studies.c.qualification_id,
                studies.c.classification,
                studies.c.provenance,
                studies.c.provenance_sha256,
            ).where(studies.c.study_id == study_id)
        ).one_or_none()
        if study_row is None:
            raise ValueError("Target research study does not exist")
        if (
            connection.scalar(
                sa.select(qualifications.c.valid)
                .where(qualifications.c.qualification_id == study_row.qualification_id)
                .with_for_update()
            )
            is not True
        ):
            raise ValueError("Target research study qualification is not valid")

        # Require an existing immutable chart row (REV-ECON-R1-06: never fabricate charts).
        chart_exists = connection.scalar(
            sa.select(sa.exists(
                sa.select(1)
                .select_from(charts)
                .where(
                    charts.c.study_id == study_id,
                    charts.c.decision_end == end_dt,
                )
            ))
        )
        if not chart_exists:
            raise ValueError("Cannot attach lane economics without an existing chart projection")

        # Load existing chart_lanes to verify CREATED membership (BLOCKED has no R field).
        chart_lane_rows = {
            (row.path, row.profile): row.category
            for row in connection.execute(
                sa.select(
                    chart_lanes.c.path,
                    chart_lanes.c.profile,
                    chart_lanes.c.category,
                ).where(
                    chart_lanes.c.study_id == study_id,
                    chart_lanes.c.decision_end == end_dt,
                )
            )
        }
        created_lanes = {
            pair for pair, cat in chart_lane_rows.items() if cat != "BLOCKED"
        }

        authentic_pins: dict[LaneKey, str] | None = None
        if study_row.classification == "AUTHENTIC":
            if study_row.provenance is None or study_row.provenance_sha256 is None:
                raise ValueError("Authentic study missing canonical provenance")
            prov = parse_provenance(study_row.provenance, study_row.provenance_sha256)
            authentic_pins = {(lane.path, lane.profile): lane.result_sha256 for lane in prov.lanes}

        seen: set[LaneKey] = set()
        expected_digests: dict[LaneKey, str] = {}
        for item in overlays:
            pair = (item.path, item.profile)
            if pair in seen:
                raise ValueError(f"Duplicate lane in overlays: {pair!r}")
            seen.add(pair)
            if (
                item.study_id != study_id
                or item.qualification_id != study_row.qualification_id
                or item.classification != study_row.classification
                or item.decision_end != canonical_end
                or item.source_schema != SOURCE_SCHEMA
                or item.source_field != SOURCE_FIELD
            ):
                raise ValueError("Overlay identity does not match destination study/decision")
            if pair not in created_lanes:
                raise ValueError(f"Lane {pair!r} is BLOCKED or absent in research_chart_lanes")
            lane_cat = chart_lane_rows[pair]
            if lane_cat == "EXPIRED" and (
                item.r_status != "NOT_APPLICABLE" or item.r_reason_code != "NO_FILL"
            ):
                raise ValueError(f"EXPIRED lane {pair!r} must use NOT_APPLICABLE/NO_FILL")
            if lane_cat in _CLOSED_CATEGORIES and item.r_status == "NOT_APPLICABLE":
                raise ValueError(f"CLOSED lane {pair!r} cannot use NOT_APPLICABLE")
            if authentic_pins is not None and item.result_sha256 != authentic_pins[pair]:
                raise ValueError(f"Authentic result_sha256 mismatch for lane {pair!r}")
            recomputed = compute_overlay_sha256(
                study_id=item.study_id,
                qualification_id=item.qualification_id,
                classification=item.classification,
                decision_end=item.decision_end,
                path=item.path,
                profile=item.profile,
                source_schema=item.source_schema,
                source_field=item.source_field,
                opportunity_id=item.opportunity_id,
                result_sha256=item.result_sha256,
                r_status=item.r_status,
                r_reason_code=item.r_reason_code,
                r_text=item.r_text,
            )
            if recomputed != item.overlay_sha256:
                raise ValueError("Overlay digest mismatch before persistence")
            expected_digests[pair] = recomputed

        if seen != created_lanes:
            raise ValueError(
                "Overlay must cover every CREATED lane of the decision atomically"
            )

        existing = {
            (row.path, row.profile): row.overlay_sha256
            for row in connection.execute(
                sa.select(
                    chart_lane_economics.c.path,
                    chart_lane_economics.c.profile,
                    chart_lane_economics.c.overlay_sha256,
                ).where(
                    chart_lane_economics.c.study_id == study_id,
                    chart_lane_economics.c.decision_end == end_dt,
                )
            )
        }
        if existing:
            if existing == expected_digests:
                return False
            raise ValueError("Conflicting lane economics overlay already persisted for decision")

        connection.execute(
            sa.insert(chart_lane_economics),
            [
                {
                    "study_id": item.study_id,
                    "decision_end": end_dt,
                    "path": item.path,
                    "profile": item.profile,
                    "qualification_id": item.qualification_id,
                    "classification": item.classification,
                    "source_schema": item.source_schema,
                    "source_field": item.source_field,
                    "opportunity_id": item.opportunity_id,
                    "result_sha256": item.result_sha256,
                    "r_status": item.r_status,
                    "r_reason_code": item.r_reason_code,
                    "r_text": item.r_text,
                    "overlay_sha256": item.overlay_sha256,
                }
                for item in overlays
            ],
        )
        return True


def read_decision_lane_economics(
    connection: Connection,
    study_id: str,
    decision_end: str,
    *,
    expected_qid: str,
    expected_classification: str,
    expected_created_lanes: set[LaneKey],
) -> tuple[dict[LaneKey, dict[str, str]], tuple[tuple[str, str, str], ...]]:
    """Read and cryptographically verify lane economics overlays inside a read-only snapshot."""
    end_dt = utc(decision_end)
    canonical_end = end_dt.isoformat()
    rows = list(
        connection.execute(
            sa.select(chart_lane_economics)
            .where(
                chart_lane_economics.c.study_id == study_id,
                chart_lane_economics.c.decision_end == end_dt,
            )
            .order_by(chart_lane_economics.c.path, chart_lane_economics.c.profile)
        )
    )
    if not rows:
        return {}, ()

    wire_by_lane: dict[LaneKey, dict[str, str]] = {}
    digests: list[tuple[str, str, str]] = []
    for row in rows:
        pair = (row.path, row.profile)
        if (
            pair not in expected_created_lanes
            or row.qualification_id != expected_qid
            or row.classification != expected_classification
            or row.source_schema != SOURCE_SCHEMA
            or row.source_field != SOURCE_FIELD
        ):
            raise AdapterUnavailable()
        if row.r_status == "SAVED":
            if row.r_reason_code is not None or row.r_text is None:
                raise AdapterUnavailable()
            try:
                _require_exact_finite_decimal_text(row.r_text, "r_text")
            except ValueError:
                raise AdapterUnavailable() from None
        else:
            if row.r_text is not None or row.r_reason_code is None:
                raise AdapterUnavailable()

        recomputed = compute_overlay_sha256(
            study_id=row.study_id,
            qualification_id=row.qualification_id,
            classification=row.classification,
            decision_end=canonical_end,
            path=row.path,
            profile=row.profile,
            source_schema=row.source_schema,
            source_field=row.source_field,
            opportunity_id=row.opportunity_id,
            result_sha256=row.result_sha256,
            r_status=row.r_status,
            r_reason_code=row.r_reason_code,
            r_text=row.r_text,
        )
        if recomputed != row.overlay_sha256:
            raise AdapterUnavailable()

        if row.r_status == "SAVED":
            if not isinstance(row.r_text, str):
                raise AdapterUnavailable()
            wire_by_lane[pair] = {"status": "SAVED", "value": row.r_text}
        else:
            if not isinstance(row.r_reason_code, str):
                raise AdapterUnavailable()
            wire_by_lane[pair] = {"status": row.r_status, "reason_code": row.r_reason_code}
        digests.append((row.path, row.profile, recomputed))

    if set(wire_by_lane.keys()) != expected_created_lanes:
        raise AdapterUnavailable()
    return wire_by_lane, tuple(digests)


@dataclass(frozen=True, slots=True)
class BatchPublishResult:
    """Deterministic summary for reusable single- or multi-decision overlay ingestion."""

    inserted_decisions: tuple[str, ...]
    idempotent_decisions: tuple[str, ...]


def publish_study_lane_economics_batch(
    connection: Connection,
    study_id: str,
    decisions_overlays: Mapping[str, tuple[ValidatedLaneEconomicsOverlay, ...]],
) -> BatchPublishResult:
    """Reusable multi-decision publisher sharing identical eligibility & integrity contracts.

    Publishes each decision atomically in canonical chronological order inside the
    caller-owned transaction. Any failure rolls back the entire nested batch
    savepoint so no partial or unqualified batch publication survives.
    """
    if not decisions_overlays:
        raise ValueError("decisions_overlays must not be empty")
    inserted: list[str] = []
    idempotent: list[str] = []
    with connection.begin_nested():
        for decision_end in sorted(decisions_overlays):
            created = publish_decision_lane_economics(
                connection, study_id, decision_end, decisions_overlays[decision_end]
            )
            if created:
                inserted.append(decision_end)
            else:
                idempotent.append(decision_end)
    return BatchPublishResult(
        inserted_decisions=tuple(inserted),
        idempotent_decisions=tuple(idempotent),
    )
