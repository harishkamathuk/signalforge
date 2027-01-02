"""SF-514 (D-ECON-1-R1) additive decision-level lane economics overlay.

Preserves immutable research_charts / research_chart_lanes rows and chart_sha256,
enforces bounded representative disclosure authority (disabling FULL_ELIGIBLE_IS
under SF-514) before economic payload retrieval at both publication and readback,
mandates verified scenario-result-v2 source-byte extraction for authentic
publication, performs opaque field-level JSON decoding so non-target and
post-cutoff OOS outcome fields are never materialized before eligibility
(consistent with ``signalforge.explorer.saved_evidence._retain_is``), and
preserves exact finite str(Decimal) source text within the shared 2048-char
admitted representation ceiling.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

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
UNCHARTED_EARLIEST_CANDIDATE = "UNCHARTED_EARLIEST_CANDIDATE"
MAX_R_TEXT_LENGTH = 2048

DisclosureScopeKind = Literal["REPRESENTATIVE_SELECTION"]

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
    """Validate exact finite str(Decimal) source text within shared 2048-char ceiling."""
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
    if len(text) > MAX_R_TEXT_LENGTH:
        raise ValueError(f"{name} exceeds admitted length limit ({MAX_R_TEXT_LENGTH})")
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
class LaneEconomicsDisclosureAuthority:
    """Bounded SF-514 disclosure authority tied to study, qualification, and selection.

    Under SF-514 (``D-ECON-1-R1``), ONLY ``REPRESENTATIVE_SELECTION`` is executable.
    Full eligible IS scaling remains disabled pending separate owner authority.
    """

    authority_id: str
    study_id: str
    qualification_id: str
    scope_kind: DisclosureScopeKind = "REPRESENTATIVE_SELECTION"
    allowed_decisions: frozenset[str] = frozenset()
    active: bool = True
    is_active_check: Callable[[], bool] | None = None

    def __post_init__(self) -> None:
        _require_non_empty_str(self.authority_id, "authority_id")
        _require_hex64(self.study_id, "study_id")
        _require_hex64(self.qualification_id, "qualification_id")
        if self.scope_kind != "REPRESENTATIVE_SELECTION":
            raise ValueError(
                "Only REPRESENTATIVE_SELECTION disclosure scope is authorised under SF-514"
            )
        if not self.allowed_decisions:
            raise ValueError(
                "REPRESENTATIVE_SELECTION authority requires non-empty allowed_decisions"
            )
        for key in self.allowed_decisions:
            end_dt = utc(key)
            if key != end_dt.isoformat() or not (IS_START < end_dt <= IS_END):
                raise ValueError(f"Invalid allowed decision key: {key!r}")

    def is_currently_active(self) -> bool:
        if not self.active:
            return False
        if self.is_active_check is not None:
            return bool(self.is_active_check())
        return True

    def permits_decision(self, decision_end: str) -> bool:
        return decision_end in self.allowed_decisions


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
    """Extract lane R strictly via eligibility-before-access (REV-ECON-R1-01, REV03).

    Reads only ``opportunity_id``, ``signal_interval_start``, ``signal_interval_end``,
    and ``terminal_event_bucket`` before deciding IS cutoff containment. When
    ``terminal_event_bucket > IS_END``, emits ``WITHHELD / BOUNDARY_CENSORED``
    immediately without accessing ``state``, ``reason``, ``entry_bucket``,
    ``exit_bucket``, or ``r``. Never accesses ``outcome["r"]`` for any
    boundary-censored or ``EXPIRED`` outcome.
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

    # Phase 1: Read ONLY decision-identity and cutoff-classification metadata.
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

    r_status: str
    r_reason_code: str | None
    r_text: str | None

    # Phase 2: Strictly enforce IS cutoff BEFORE reading any post-cutoff outcome fields.
    if terminal_dt > IS_END:
        r_status = "WITHHELD"
        r_reason_code = "BOUNDARY_CENSORED"
        r_text = None
    elif terminal_dt == IS_END:
        state = outcome.get("state")
        if state == "EXPIRED":
            reason = outcome.get("reason")
            if reason == "VALIDITY_WINDOW_END":
                entry_raw = outcome.get("entry_bucket")
                exit_raw = outcome.get("exit_bucket")
                if entry_raw is not None or exit_raw is not None:
                    raise ValueError("EXPIRED outcome must not carry entry_bucket or exit_bucket")
                r_status = "NOT_APPLICABLE"
                r_reason_code = "NO_FILL"
                r_text = None
            else:
                r_status = "WITHHELD"
                r_reason_code = "BOUNDARY_CENSORED"
                r_text = None
        else:
            r_status = "WITHHELD"
            r_reason_code = "BOUNDARY_CENSORED"
            r_text = None
    else:
        # Phase 3: Strictly IS-contained (terminal_dt < IS_END). Now read lifecycle fields.
        state = outcome.get("state")
        reason = outcome.get("reason")
        entry_raw = outcome.get("entry_bucket")
        exit_raw = outcome.get("exit_bucket")
        if state == "EXPIRED" and reason in ("PRE_ENTRY_INVALIDATION", "VALIDITY_WINDOW_END"):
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
                r_status = "WITHHELD"
                r_reason_code = "BOUNDARY_CENSORED"
                r_text = None
            else:
                # Phase 4: Eligible wholly IS-contained CLOSED STOP/TARGET: NOW read 'r'.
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


# ---------------------------------------------------------------------------
# Opaque field-level JSON scanner (REV03)
# Never calls json.loads() on the full scenario-result-v2 document or on any
# non-target / post-cutoff OOS outcome's protected fields.
# ---------------------------------------------------------------------------

_WS = frozenset(" \t\r\n")


def _skip_ws(text: str, pos: int) -> int:
    n = len(text)
    while pos < n and text[pos] in _WS:
        pos += 1
    return pos


def _scan_json_string_end(text: str, pos: int) -> int:
    """Return index immediately after closing quote of JSON string starting at pos."""
    if pos >= len(text) or text[pos] != '"':
        raise ValueError("Expected JSON string")
    pos += 1
    n = len(text)
    while pos < n:
        ch = text[pos]
        if ch == "\\":
            pos += 2
            continue
        if ch == '"':
            return pos + 1
        pos += 1
    raise ValueError("Unterminated JSON string")


def _scan_json_value_end(text: str, pos: int) -> int:
    """Opaque scan over any JSON value without decoding or materializing it."""
    pos = _skip_ws(text, pos)
    n = len(text)
    if pos >= n:
        raise ValueError("Unexpected end of JSON value")
    ch = text[pos]
    if ch == '"':
        return _scan_json_string_end(text, pos)
    if ch in "{[":
        close = "}" if ch == "{" else "]"
        depth = 0
        while pos < n:
            c = text[pos]
            if c == '"':
                pos = _scan_json_string_end(text, pos)
                continue
            if c == ch:
                depth += 1
            elif c == close:
                depth -= 1
                if depth == 0:
                    return pos + 1
            pos += 1
        raise ValueError("Unterminated JSON container")
    while pos < n and text[pos] not in ",}] \t\r\n":
        pos += 1
    return pos


def _index_canonical_map_fields(text: str, start: int, end: int) -> dict[str, tuple[int, int]]:
    """Index key -> (val_start, val_end) slices of a canonical type-tagged map node.

    Expects the repository's canonical JSON map encoding produced by
    ``signalforge.config.identity.canonical_config_json`` and verified by
    ``signalforge.research.scenario_reportability._decode_canonical``:
    ``["map", [[key, tagged_value], ...]]`` with strictly ascending unique
    string keys. Never decodes ``tagged_value`` slices.
    """
    outer = list(_iter_raw_array_element_spans(text, start, end))
    if len(outer) != 2:
        raise ValueError("Expected canonical type-tagged map node ['map', [...]]")
    tag_s, tag_e = outer[0]
    if json.loads(text[tag_s:tag_e]) != "map":
        raise ValueError("Expected canonical type-tagged map node ['map', [...]]")
    entries_s, entries_e = outer[1]
    fields: dict[str, tuple[int, int]] = {}
    previous: str | None = None
    for entry_s, entry_e in _iter_raw_array_element_spans(text, entries_s, entries_e):
        pair = list(_iter_raw_array_element_spans(text, entry_s, entry_e))
        if len(pair) != 2:
            raise ValueError("Invalid canonical map entry: expected [key, tagged_value]")
        k_s, k_e = pair[0]
        key = json.loads(text[k_s:k_e])
        if type(key) is not str:
            raise ValueError("Canonical map key must be a string")
        if previous is not None and key <= previous:
            raise ValueError(f"Duplicate or unsorted canonical map key: {key!r}")
        previous = key
        fields[key] = pair[1]
    return fields


def _iter_canonical_list_element_spans(
    text: str, start: int, end: int
) -> Iterator[tuple[int, int]]:
    """Yield raw (elem_start, elem_end) spans from a canonical ``['list', [...]]`` node."""
    outer = list(_iter_raw_array_element_spans(text, start, end))
    if len(outer) != 2:
        raise ValueError("Expected canonical type-tagged list node ['list', [...]]")
    tag_s, tag_e = outer[0]
    if json.loads(text[tag_s:tag_e]) != "list":
        raise ValueError("Expected canonical type-tagged list node ['list', [...]]")
    items_s, items_e = outer[1]
    yield from _iter_raw_array_element_spans(text, items_s, items_e)


def _decode_canonical_scalar(raw_slice: str, *, require_decimal_or_null: bool = False) -> Any:
    """Decode one leaf canonical type-tagged scalar node, preserving exact decimal text."""
    node = json.loads(raw_slice)
    if not isinstance(node, list) or len(node) not in (1, 2) or type(node[0]) is not str:
        raise ValueError("Invalid canonical scalar node")
    kind = node[0]
    if kind == "null":
        if len(node) != 1:
            raise ValueError("Invalid canonical null node")
        return None
    if len(node) != 2:
        raise ValueError("Invalid canonical scalar arity")
    value = node[1]
    if require_decimal_or_null:
        if kind != "decimal" or type(value) is not str:
            raise ValueError("Canonical economic field must be tagged 'decimal' or 'null'")
        return _require_exact_finite_decimal_text(value, "canonical.decimal")
    if kind == "str" and type(value) is str:
        return value
    if kind == "bool" and type(value) is bool:
        return value
    if kind == "int" and type(value) is str:
        return int(value)
    if kind == "decimal" and type(value) is str:
        return _require_exact_finite_decimal_text(value, "canonical.decimal")
    raise ValueError(f"Unsupported or malformed canonical scalar tag: {kind!r}")


def _iter_raw_array_element_spans(text: str, start: int, end: int) -> Iterator[tuple[int, int]]:
    """Yield raw (elem_start, elem_end) spans for each element of a JSON array."""
    pos = _skip_ws(text, start)
    if pos >= end or text[pos] != "[":
        raise ValueError("Expected JSON array")
    pos = _skip_ws(text, pos + 1)
    if pos < end and text[pos] == "]":
        return
    while pos < end:
        elem_start = pos
        elem_end = _scan_json_value_end(text, elem_start)
        yield (elem_start, elem_end)
        pos = _skip_ws(text, elem_end)
        if pos < end and text[pos] == ",":
            pos = _skip_ws(text, pos + 1)
            continue
        if pos < end and text[pos] == "]":
            return
        raise ValueError("Expected ',' or ']' in JSON array")
    raise ValueError("Unterminated JSON array")


class _OpaqueCanonicalMapView(Mapping[str, Any]):
    """Lazy opaque Mapping over one canonical type-tagged ``['map', [...]]`` span.

    Only decodes a field's raw canonical slice when that exact key is requested,
    guaranteeing protected post-cutoff or economic fields are never decoded or
    materialized when eligibility fails.
    """

    def __init__(self, text: str, spans: dict[str, tuple[int, int]]) -> None:
        self._text = text
        self._spans = spans
        self._decoded: dict[str, Any] = {}
        self.decoded_keys: list[str] = []

    def __getitem__(self, key: str) -> Any:
        if key not in self._spans:
            raise KeyError(key)
        if key not in self._decoded:
            self.decoded_keys.append(key)
            s, e = self._spans[key]
            self._decoded[key] = _decode_canonical_scalar(
                self._text[s:e],
                require_decimal_or_null=(key == SOURCE_FIELD),
            )
        return self._decoded[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._spans)

    def __len__(self) -> int:
        return len(self._spans)


def extract_lane_economics_from_source_bytes(
    raw_bytes: bytes,
    *,
    expected_result_sha256: str,
    study_id: str,
    qualification_id: str,
    classification: str,
    decision_end: str,
    path: str,
    profile: str,
) -> tuple[ValidatedLaneEconomicsOverlay, tuple[str, ...]]:
    """Verify canonical type-tagged scenario-result-v2 bytes and extract one bound lane overlay.

    Computes SHA-256 over ``raw_bytes`` against ``expected_result_sha256`` (the
    original pinned ``scenario-result.json`` digest without repackaging),
    navigates the repository's canonical type-tagged JSON producer envelope
    (``["map", [["manifest", ...], ["result", ["map", [["outcomes", ["list", ...]],
    ["schema_version", ["str", "scenario-result-v2"]], ...]]], ...]]``;
    ``signalforge/config/identity.py`` and ``scenario_reportability.py:33-105``)
    via an opaque field-level scanner on authenticated canonical source bytes so
    non-target outcomes and post-cutoff OOS fields are NEVER JSON-decoded into
    Python objects, locates the unique matching outcome for ``decision_end``,
    and returns ``(ValidatedLaneEconomicsOverlay, decoded_keys_for_target)``.
    """
    _require_hex64(expected_result_sha256, "expected_result_sha256")
    actual_sha = _sha256(raw_bytes)
    if actual_sha != expected_result_sha256:
        raise ValueError("Source scenario-result-v2 bytes SHA-256 mismatch")

    end_dt = utc(decision_end)
    if not (IS_START < end_dt <= IS_END) or (end_dt - IS_START) % timedelta(minutes=5):
        raise ValueError("decision_end outside canonical IS 5m grid")
    start_dt = end_dt - timedelta(minutes=5)

    text = raw_bytes.decode("utf-8")
    root_start = _skip_ws(text, 0)
    root_end = _scan_json_value_end(text, root_start)
    if _skip_ws(text, root_end) != len(text):
        raise ValueError("Unexpected trailing data after canonical scenario-result-v2 envelope")
    root_fields = _index_canonical_map_fields(text, root_start, root_end)
    if "manifest" not in root_fields or "result" not in root_fields:
        raise ValueError(
            "Source artifact is not a canonical scenario-result-v2 envelope (manifest/result)"
        )
    r_start, r_end = root_fields["result"]
    result_fields = _index_canonical_map_fields(text, r_start, r_end)
    if "schema_version" not in result_fields or "outcomes" not in result_fields:
        raise ValueError(
            "Source artifact result missing canonical schema_version or outcomes"
        )
    sv_start, sv_end = result_fields["schema_version"]
    if _decode_canonical_scalar(text[sv_start:sv_end]) != SOURCE_SCHEMA:
        raise ValueError("Source artifact result.schema_version is not scenario-result-v2")

    o_start, o_end = result_fields["outcomes"]
    matched_spans: dict[str, tuple[int, int]] | None = None
    for elem_start, elem_end in _iter_canonical_list_element_spans(text, o_start, o_end):
        entry_spans = _index_canonical_map_fields(text, elem_start, elem_end)
        if "signal_interval_start" not in entry_spans or "signal_interval_end" not in entry_spans:
            continue
        ss, se = entry_spans["signal_interval_start"]
        es, ee = entry_spans["signal_interval_end"]
        sig_start_raw = _decode_canonical_scalar(text[ss:se])
        sig_end_raw = _decode_canonical_scalar(text[es:ee])
        if not isinstance(sig_start_raw, str) or not isinstance(sig_end_raw, str):
            continue
        if utc(sig_start_raw) == start_dt and utc(sig_end_raw) == end_dt:
            if matched_spans is not None:
                raise ValueError("Ambiguous duplicate outcomes for decision_end in source artifact")
            matched_spans = entry_spans

    if matched_spans is None:
        raise ValueError("Target decision_end outcome not found in verified source artifact")

    opaque_view = _OpaqueCanonicalMapView(text, matched_spans)
    overlay = extract_lane_economics_overlay(
        opaque_view,
        study_id=study_id,
        qualification_id=qualification_id,
        classification=classification,
        decision_end=decision_end,
        path=path,
        profile=profile,
        result_sha256=actual_sha,
        source_schema=SOURCE_SCHEMA,
    )
    return overlay, tuple(opaque_view.decoded_keys)


@dataclass(frozen=True, slots=True)
class RepresentativeCandidateSelection:
    """Deterministic metadata-only candidate selection (REV-ECON-R1-05, REV01).

    Never silently substitutes a later charted decision when an earlier
    chronological matching decision exists without a persisted chart; in that
    case the slot explicitly reports ``UNCHARTED_EARLIEST_CANDIDATE``.
    """

    earliest_four_closed: str
    earliest_mixed_closed: str

    def selected_decisions(self) -> frozenset[str]:
        return frozenset(
            val
            for val in (self.earliest_four_closed, self.earliest_mixed_closed)
            if val not in (NO_ELIGIBLE_CANDIDATE, UNCHARTED_EARLIEST_CANDIDATE)
        )


def select_representative_candidates(
    connection: Connection,
    study_id: str,
) -> RepresentativeCandidateSelection:
    """Select deterministic representative decisions via bounded SQL metadata queries.

    Uses two ``GROUP BY ... HAVING ... ORDER BY decision_end ASC LIMIT 1``
    queries (returning at most 2 rows total regardless of study cardinality)
    over ``research_outcomes`` with an ``EXISTS`` chart check on
    ``research_charts``. If the earliest chronological matching decision lacks
    a persisted chart, returns ``UNCHARTED_EARLIEST_CANDIDATE`` rather than
    silently substituting a later decision.
    """
    _require_hex64(study_id, "study_id")
    has_chart_expr = sa.exists(
        sa.select(1)
        .select_from(charts)
        .where(
            charts.c.study_id == outcomes.c.study_id,
            charts.c.decision_end == outcomes.c.decision_end,
        )
    ).label("has_chart")
    closed_count = sa.func.count().filter(outcomes.c.category.in_(tuple(_CLOSED_CATEGORIES)))
    mixed_other_count = sa.func.count().filter(
        outcomes.c.category.in_(tuple(_MIXED_OTHER_CATEGORIES))
    )

    four_closed_row = connection.execute(
        sa.select(outcomes.c.decision_end, has_chart_expr)
        .where(
            outcomes.c.study_id == study_id,
            outcomes.c.decision_end < IS_END,
        )
        .group_by(outcomes.c.study_id, outcomes.c.decision_end)
        .having(sa.func.count() == len(LANES), closed_count == len(LANES))
        .order_by(outcomes.c.decision_end.asc())
        .limit(1)
    ).one_or_none()

    mixed_closed_row = connection.execute(
        sa.select(outcomes.c.decision_end, has_chart_expr)
        .where(
            outcomes.c.study_id == study_id,
            outcomes.c.decision_end < IS_END,
        )
        .group_by(outcomes.c.study_id, outcomes.c.decision_end)
        .having(sa.func.count() == len(LANES), closed_count >= 1, mixed_other_count >= 1)
        .order_by(outcomes.c.decision_end.asc())
        .limit(1)
    ).one_or_none()

    def _slot(row: Any) -> str:
        if row is None:
            return NO_ELIGIBLE_CANDIDATE
        return row.decision_end.isoformat() if row.has_chart else UNCHARTED_EARLIEST_CANDIDATE

    return RepresentativeCandidateSelection(
        earliest_four_closed=_slot(four_closed_row),
        earliest_mixed_closed=_slot(mixed_closed_row),
    )


def _validate_lane_lifecycle(
    pair: LaneKey, lane_cat: str, r_status: str, r_reason: str | None
) -> None:
    if lane_cat == "EXPIRED":
        if r_status != "NOT_APPLICABLE" or r_reason != "NO_FILL":
            raise ValueError(f"EXPIRED lane {pair!r} must use NOT_APPLICABLE/NO_FILL")
    elif lane_cat in _CLOSED_CATEGORIES:
        if r_status == "NOT_APPLICABLE":
            raise ValueError(f"CLOSED lane {pair!r} cannot use NOT_APPLICABLE")
    elif lane_cat == "CENSORED":
        if r_status != "WITHHELD" or r_reason != "BOUNDARY_CENSORED":
            raise ValueError(f"CENSORED lane {pair!r} must use WITHHELD/BOUNDARY_CENSORED")
    else:
        raise ValueError(f"Unsupported CREATED lane category {lane_cat!r} for {pair!r}")


def publish_decision_lane_economics(
    connection: Connection,
    study_id: str,
    decision_end: str,
    overlays: tuple[ValidatedLaneEconomicsOverlay, ...],
    *,
    authority: LaneEconomicsDisclosureAuthority,
    lane_source_bytes: Mapping[LaneKey, bytes] | None = None,
) -> bool:
    """Atomically publish lane economics overlays for one authorised charted decision.

    Enforces active REPRESENTATIVE_SELECTION disclosure authority against live
    ``select_representative_candidates()`` (REV01), mandates verified
    ``scenario-result-v2`` source bytes for ``AUTHENTIC`` studies (rejecting
    self-consistent fabricated overlays; REV02), verifies full-row payload on
    idempotent retry (REV04), and writes inside a nested savepoint.
    """
    if connection.dialect.name != "postgresql" or not connection.in_transaction():
        raise AdapterUnavailable()
    _require_hex64(study_id, "study_id")
    end_dt = utc(decision_end)
    canonical_end = end_dt.isoformat()
    if not overlays:
        raise ValueError("overlays must not be empty")
    if authority.scope_kind != "REPRESENTATIVE_SELECTION":
        raise ValueError("Only REPRESENTATIVE_SELECTION scope is authorised under SF-514")
    if not authority.is_currently_active():
        raise ValueError("Disclosure authority is not active")
    if authority.study_id != study_id:
        raise ValueError("Disclosure authority study_id mismatch")
    if not authority.permits_decision(canonical_end):
        raise ValueError("Decision outside authorised representative disclosure scope")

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
        if authority.qualification_id != study_row.qualification_id:
            raise ValueError("Disclosure authority qualification_id mismatch")
        if (
            connection.scalar(
                sa.select(qualifications.c.valid)
                .where(qualifications.c.qualification_id == study_row.qualification_id)
                .with_for_update()
            )
            is not True
        ):
            raise ValueError("Target research study qualification is not valid")

        # REV01: Enforce predeclared representative selection unconditionally under SF-514.
        selection = select_representative_candidates(connection, study_id)
        eligible = selection.selected_decisions()
        if not authority.allowed_decisions.issubset(eligible):
            raise ValueError(
                "Disclosure authority allowed_decisions exceeds predeclared selection"
            )
        if canonical_end not in eligible:
            raise ValueError("Decision is not an eligible predeclared representative candidate")

        chart_exists = connection.scalar(
            sa.select(
                sa.exists(
                    sa.select(1)
                    .select_from(charts)
                    .where(
                        charts.c.study_id == study_id,
                        charts.c.decision_end == end_dt,
                    )
                )
            )
        )
        if not chart_exists:
            raise ValueError("Cannot attach lane economics without an existing chart projection")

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
        created_lanes = {pair for pair, cat in chart_lane_rows.items() if cat != "BLOCKED"}

        authentic_pins: dict[LaneKey, str] | None = None
        if study_row.classification == "AUTHENTIC":
            if study_row.provenance is None or study_row.provenance_sha256 is None:
                raise ValueError("Authentic study missing canonical provenance")
            if lane_source_bytes is None:
                raise ValueError(
                    "Authentic publication requires verified scenario-result-v2 source bytes"
                )
            prov = parse_provenance(study_row.provenance, study_row.provenance_sha256)
            authentic_pins = {(lane.path, lane.profile): lane.result_sha256 for lane in prov.lanes}

        seen: set[LaneKey] = set()
        expected_by_lane: dict[LaneKey, ValidatedLaneEconomicsOverlay] = {}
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
            _validate_lane_lifecycle(pair, chart_lane_rows[pair], item.r_status, item.r_reason_code)
            if item.r_status == "SAVED":
                _require_exact_finite_decimal_text(item.r_text, "r_text")
            if authentic_pins is not None:
                if item.result_sha256 != authentic_pins[pair]:
                    raise ValueError(f"Authentic result_sha256 mismatch for lane {pair!r}")
                assert lane_source_bytes is not None
                if pair not in lane_source_bytes:
                    raise ValueError(
                        f"Missing verified scenario-result-v2 source bytes for lane {pair!r}"
                    )
                # REV02: Re-extract directly from verified source bytes; reject fabricated overlays.
                verified_from_source, _ = extract_lane_economics_from_source_bytes(
                    lane_source_bytes[pair],
                    expected_result_sha256=authentic_pins[pair],
                    study_id=study_id,
                    qualification_id=study_row.qualification_id,
                    classification="AUTHENTIC",
                    decision_end=canonical_end,
                    path=item.path,
                    profile=item.profile,
                )
                if item != verified_from_source:
                    raise ValueError(
                        f"Authentic overlay for lane {pair!r} does not match verified source bytes"
                    )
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
            expected_by_lane[pair] = item

        if seen != created_lanes:
            raise ValueError("Overlay must cover every CREATED lane of the decision atomically")

        existing_rows = list(
            connection.execute(
                sa.select(chart_lane_economics)
                .where(
                    chart_lane_economics.c.study_id == study_id,
                    chart_lane_economics.c.decision_end == end_dt,
                )
                .order_by(chart_lane_economics.c.path, chart_lane_economics.c.profile)
            )
        )
        if existing_rows:
            if len(existing_rows) != len(expected_by_lane):
                raise ValueError(
                    "Conflicting lane economics overlay already persisted for decision"
                )
            for row in existing_rows:
                pair = (row.path, row.profile)
                expected_item = expected_by_lane.get(pair)
                if expected_item is None:
                    raise ValueError(
                        "Conflicting lane economics overlay already persisted for decision"
                    )
                row_recomputed = compute_overlay_sha256(
                    study_id=row.study_id,
                    qualification_id=row.qualification_id,
                    classification=row.classification,
                    decision_end=row.decision_end.isoformat(),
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
                if (
                    row_recomputed != row.overlay_sha256
                    or row.qualification_id != expected_item.qualification_id
                    or row.classification != expected_item.classification
                    or row.source_schema != expected_item.source_schema
                    or row.source_field != expected_item.source_field
                    or row.opportunity_id != expected_item.opportunity_id
                    or row.result_sha256 != expected_item.result_sha256
                    or row.r_status != expected_item.r_status
                    or row.r_reason_code != expected_item.r_reason_code
                    or row.r_text != expected_item.r_text
                    or row.overlay_sha256 != expected_item.overlay_sha256
                ):
                    raise ValueError(
                        "Existing lane economics row integrity or payload mismatch on retry"
                    )
            return False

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
    expected_lane_categories: Mapping[LaneKey, str],
    expected_authentic_pins: Mapping[LaneKey, str] | None = None,
    authority: LaneEconomicsDisclosureAuthority | None = None,
) -> tuple[dict[LaneKey, dict[str, str]], tuple[tuple[str, str, str], ...]]:
    """Read and cryptographically verify lane economics overlays inside a read-only snapshot.

    Establishes metadata-only row existence and full disclosure admission
    (active REPRESENTATIVE_SELECTION authority verified against live
    ``select_representative_candidates()``) BEFORE retrieving any economic
    payload columns (REV01/REV05).
    """
    end_dt = utc(decision_end)
    canonical_end = end_dt.isoformat()
    expected_created_lanes = set(expected_lane_categories.keys())

    # Phase 1 (REV05): Metadata-only existence check — never selects r_text or economic columns.
    has_rows = connection.scalar(
        sa.select(
            sa.exists(
                sa.select(1)
                .select_from(chart_lane_economics)
                .where(
                    chart_lane_economics.c.study_id == study_id,
                    chart_lane_economics.c.decision_end == end_dt,
                )
            )
        )
    )
    if not has_rows:
        return {}, ()

    # Phase 2 (REV01 & REV05): Establish disclosure admission BEFORE economic payload retrieval.
    if (
        authority is None
        or authority.scope_kind != "REPRESENTATIVE_SELECTION"
        or not authority.is_currently_active()
        or authority.study_id != study_id
        or authority.qualification_id != expected_qid
        or not authority.permits_decision(canonical_end)
    ):
        raise AdapterUnavailable()

    eligible = select_representative_candidates(connection, study_id).selected_decisions()
    if not authority.allowed_decisions.issubset(eligible) or canonical_end not in eligible:
        raise AdapterUnavailable()

    if expected_classification == "AUTHENTIC" and expected_authentic_pins is None:
        raise AdapterUnavailable()

    # Phase 3: Disclosure admitted — now retrieve and cryptographically verify economic payload.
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
        raise AdapterUnavailable()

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
        if expected_authentic_pins is not None:
            if row.result_sha256 != expected_authentic_pins.get(pair):
                raise AdapterUnavailable()
        try:
            _validate_lane_lifecycle(
                pair, expected_lane_categories[pair], row.r_status, row.r_reason_code
            )
        except ValueError:
            raise AdapterUnavailable() from None
        if row.r_status == "SAVED":
            if row.r_reason_code is not None or not isinstance(row.r_text, str):
                raise AdapterUnavailable()
            try:
                _require_exact_finite_decimal_text(row.r_text, "r_text")
            except ValueError:
                raise AdapterUnavailable() from None
        else:
            if row.r_text is not None or not isinstance(row.r_reason_code, str):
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
            assert isinstance(row.r_text, str)
            wire_by_lane[pair] = {"status": "SAVED", "value": row.r_text}
        else:
            assert isinstance(row.r_reason_code, str)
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
    *,
    authority: LaneEconomicsDisclosureAuthority,
    lane_source_bytes: Mapping[LaneKey, bytes] | None = None,
) -> BatchPublishResult:
    """Reusable multi-decision publisher sharing identical authority & integrity contracts.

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
                connection,
                study_id,
                decision_end,
                decisions_overlays[decision_end],
                authority=authority,
                lane_source_bytes=lane_source_bytes,
            )
            if created:
                inserted.append(decision_end)
            else:
                idempotent.append(decision_end)
    return BatchPublishResult(
        inserted_decisions=tuple(inserted),
        idempotent_decisions=tuple(idempotent),
    )
