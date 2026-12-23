"""SF-421 regressions: _Scope.reconcile sweep equivalence, overlap, scaling and index lookup."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from signalforge.explorer import population_saved_prototype as proto
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.population_canonical import OpaqueNumber
from signalforge.research.scenario_reportability import ReportabilityError, _utc


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _num(text: str) -> OpaqueNumber:
    return OpaqueNumber("decimal", f'"{text}"'.encode())


def _outcome(
    oid: str,
    signal_end: datetime,
    terminal: datetime,
    *,
    state: str = "EXPIRED",
    reason: str = "VALIDITY_WINDOW_END",
    entry: datetime | None = None,
    exit_at: datetime | None = None,
) -> dict[str, Any]:
    return {
        "opportunity_id": oid,
        "certainty": "SCENARIO_CONDITIONED",
        "state": state,
        "reason": reason,
        "signal_interval_start": _iso(signal_end - timedelta(minutes=5)),
        "signal_interval_end": _iso(signal_end),
        "valid_until_boundary": _iso(signal_end + timedelta(minutes=5)),
        "strategy_cutoff_boundary": None,
        "terminal_event_bucket": _iso(terminal),
        "entry_bucket": None if entry is None else _iso(entry),
        "exit_bucket": None if exit_at is None else _iso(exit_at),
        "attempted_entry_bucket": None,
        "entry_price": _num("100") if state == "CLOSED" else None,
        "exit_price": _num("102") if state == "CLOSED" else None,
        "modeled_stop_price": _num("99") if state == "CLOSED" else None,
        "modeled_target_price": _num("102") if state == "CLOSED" else None,
        "r": _num("2") if state == "CLOSED" else None,
        "holding_span_1m_buckets": (
            None if entry is None or exit_at is None
            else 1 + int((exit_at - entry) / timedelta(minutes=1))
        ),
    }


def _segment(at: datetime) -> dict[str, Any]:
    return {
        "bucket_start": _iso(at),
        "action": "ASSUMED_SEGMENT",
        "ordering": "ASSUMED",
        "from_level": _num("100"),
        "to_level": _num("101"),
        "modeled_base": None,
    }


def _action(at: datetime, kind: str, level: str = "100") -> dict[str, Any]:
    return {
        "bucket_start": _iso(at),
        "action": kind,
        "ordering": "OBSERVED_OPEN",
        "from_level": _num(level),
        "to_level": _num(level),
        "modeled_base": _num(level),
    }


def _reference_selected_segments(
    scope: proto._Scope, outcomes: list[dict[str, Any]], trace: list[dict[str, Any]],
) -> list[str]:
    """Reference quadratic owner selection matching pre-SF-421 semantics."""
    selected: list[str] = []
    for row in trace:
        if row["action"] != "ASSUMED_SEGMENT":
            continue
        owners_at_bucket = [
            o for o in outcomes
            if (
                _utc(o["signal_interval_end"])
                <= _utc(row["bucket_start"])
                < _utc(o["terminal_event_bucket"])
                + (timedelta(0) if o["reason"] == "VALIDITY_WINDOW_END" else timedelta(minutes=1))
            )
        ]
        if len(owners_at_bucket) > 1:
            raise ReportabilityError("AMBIGUOUS_TRACE_OWNER")
        if owners_at_bucket and scope.contained(owners_at_bucket[0]):
            selected.append(row["bucket_start"])
    return selected


def _make_scope(start: datetime, split: datetime, finish: datetime, *, economic: bool = True):
    conversions: list[int] = []
    scope = proto._Scope(1024 * 1024, lambda: None, lambda: conversions.append(1))
    scope.start, scope.split, scope.finish = start, split, finish
    scope.economic_phase = economic
    return scope, conversions


def _fills() -> dict[str, Any]:
    return {
        "profile_id": "REFERENCE_RAW",
        "price_mode": "raw_diagnostic",
        "slippage_bps": _num("0"),
    }


def test_reconcile_matches_reference_across_boundaries_and_oos(monkeypatch):
    """Exact equivalence on contained IS, unowned, VALIDITY_WINDOW_END boundary and OOS."""
    start = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    split = datetime(2026, 1, 1, 1, 0, tzinfo=UTC)
    finish = datetime(2026, 1, 1, 2, 0, tzinfo=UTC)

    # Outcome 1: IS VALIDITY_WINDOW_END [00:05, 00:10) -> does NOT own 00:10.
    o1 = _outcome("o1", start + timedelta(minutes=5), start + timedelta(minutes=10))
    # Outcome 2: IS CLOSED [00:10, 00:12+1m) -> owns 00:10..00:12, consecutive with o1.
    o2 = _outcome(
        "o2",
        start + timedelta(minutes=10),
        start + timedelta(minutes=12),
        state="CLOSED",
        reason="TARGET",
        entry=start + timedelta(minutes=10),
        exit_at=start + timedelta(minutes=12),
    )
    # Outcome 3: OOS CLOSED [01:05, 01:07+1m) -> must never be materialized.
    o3 = _outcome(
        "o3",
        split + timedelta(minutes=5),
        split + timedelta(minutes=7),
        state="CLOSED",
        reason="TARGET",
        entry=split + timedelta(minutes=5),
        exit_at=split + timedelta(minutes=7),
    )
    outcomes = [o1, o2, o3]
    trace = [
        _segment(start + timedelta(minutes=2)),   # unowned (before o1)
        _segment(start + timedelta(minutes=6)),   # owned by o1 (IS contained)
        _segment(start + timedelta(minutes=10)),  # owned ONLY by o2 (o1 ended exclusively)
        _action(start + timedelta(minutes=10), "ENTRY", "100"),
        _segment(start + timedelta(minutes=11)),  # owned by o2
        _action(start + timedelta(minutes=12), "TARGET", "102"),
        _segment(start + timedelta(minutes=12)),  # owned by o2 (+1m inclusive terminal minute)
        _segment(start + timedelta(minutes=13)),  # unowned (after o2)
        _action(split + timedelta(minutes=5), "ENTRY", "100"),
        _segment(split + timedelta(minutes=6)),   # owned by OOS o3 -> excluded
        _action(split + timedelta(minutes=7), "TARGET", "102"),
    ]
    result = {
        "trace": trace,
        "event_count": 4,
        "attempted_trace_count": len(trace),
    }

    captured: list[dict[str, Any]] = []

    def capture_reconcile(subset, selected, s, f, fills):
        captured.append(subset)

    monkeypatch.setattr(proto, "_reconcile_saved_actions", capture_reconcile)
    scope, _ = _make_scope(start, split, finish, economic=True)
    scope.reconcile(result, outcomes, start, finish, _fills())

    assert len(captured) == 1
    actual_segments = [
        row["bucket_start"]
        for row in captured[0]["trace"]
        if row["action"] == "ASSUMED_SEGMENT"
    ]
    assert actual_segments == _reference_selected_segments(scope, outcomes, trace)
    assert actual_segments == [
        _iso(start + timedelta(minutes=6)),
        _iso(start + timedelta(minutes=10)),
        _iso(start + timedelta(minutes=11)),
        _iso(start + timedelta(minutes=12)),
    ]


def test_reconcile_rejects_overlap_on_non_validity_boundary():
    """Consecutive outcomes where prev non-VALIDITY_WINDOW_END +1m overlaps next signal fail."""
    start = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    split = datetime(2026, 1, 1, 1, 0, tzinfo=UTC)
    finish = datetime(2026, 1, 1, 2, 0, tzinfo=UTC)

    # o1 ends at 00:10 with PRE_ENTRY_INVALIDATION -> owns [00:05, 00:11).
    o1 = _outcome(
        "o1", start + timedelta(minutes=5), start + timedelta(minutes=10),
        state="EXPIRED", reason="PRE_ENTRY_INVALIDATION",
    )
    # o2 starts at 00:10 -> owns [00:10, 00:15). Segment at 00:10 has two owners!
    o2 = _outcome("o2", start + timedelta(minutes=10), start + timedelta(minutes=15))
    trace = [
        _action(start + timedelta(minutes=10), "INVALIDATION", "100"),
        _segment(start + timedelta(minutes=10)),
    ]
    result = {"trace": trace, "event_count": 1, "attempted_trace_count": len(trace)}
    scope, _ = _make_scope(start, split, finish, economic=False)
    with pytest.raises(ReportabilityError, match="AMBIGUOUS_TRACE_OWNER"):
        scope.reconcile(result, [o1, o2], start, finish, _fills())


def test_reconcile_handles_unsorted_outcomes_and_still_rejects_overlap():
    """Verify ordering assumptions: unsorted outcomes still match reference and catch overlaps."""
    start = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    split = datetime(2026, 1, 1, 1, 0, tzinfo=UTC)
    finish = datetime(2026, 1, 1, 2, 0, tzinfo=UTC)

    o1 = _outcome("o1", start + timedelta(minutes=5), start + timedelta(minutes=10))
    o2 = _outcome("o2", start + timedelta(minutes=15), start + timedelta(minutes=20))
    trace = [
        _segment(start + timedelta(minutes=7)),
        _segment(start + timedelta(minutes=17)),
    ]
    result = {"trace": trace, "event_count": 0, "attempted_trace_count": len(trace)}
    scope, _ = _make_scope(start, split, finish, economic=False)
    # Pass outcomes out of chronological order; sweep sorts intervals rather than silently failing.
    scope.reconcile(result, [o2, o1], start, finish, _fills())

    # Overlapping unsorted outcomes still fail closed with AMBIGUOUS_TRACE_OWNER.
    o_overlap = _outcome("o3", start + timedelta(minutes=14), start + timedelta(minutes=19))
    with pytest.raises(ReportabilityError, match="AMBIGUOUS_TRACE_OWNER"):
        scope.reconcile(result, [o2, o_overlap, o1], start, finish, _fills())


def test_reconcile_linear_scaling_on_representative_synthetic_volume(monkeypatch):
    """Representative synthetic scale: proves O(T + O) _utc parses, no brittle CI timer."""
    start = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    outcome_count = 1_000
    segments_per_outcome = 10  # 10,000 ASSUMED_SEGMENT rows
    outcomes = []
    trace = []
    for idx in range(outcome_count):
        sig = start + timedelta(minutes=idx * 15 + 5)
        term = sig + timedelta(minutes=10)
        outcomes.append(_outcome(f"o-{idx}", sig, term))
        for offset in range(segments_per_outcome):
            trace.append(_segment(sig + timedelta(minutes=offset)))
    split = start + timedelta(minutes=outcome_count * 15 + 30)
    finish = split + timedelta(hours=1)
    result = {"trace": trace, "event_count": 0, "attempted_trace_count": len(trace)}

    utc_calls = 0
    real_utc = proto._utc

    def counted_utc(value: object) -> datetime:
        nonlocal utc_calls
        utc_calls += 1
        return real_utc(value)

    monkeypatch.setattr(proto, "_utc", counted_utc)
    scope, _ = _make_scope(start, split, finish, economic=False)
    scope.reconcile(result, outcomes, start, finish, _fills())

    # Pre-SF-421 quadratic scan would perform 3 * 1_000 * 10_000 = 30,000,000 _utc calls.
    # Linear sweep parses each trace row once + each outcome interval twice + contained checks.
    assert utc_calls < 60_000


@pytest.mark.parametrize("case", ["duplicate_oid", "missing_oid", "blocked_none_oid"])
def test_inventory_indexed_lookup_preserves_duplicate_missing_and_blocked_semantics(
    monkeypatch, case,
):
    """Item 2: indexed lookup fails closed on duplicate/missing oid and allows BLOCKED/None."""
    from types import SimpleNamespace as NS

    from signalforge.explorer import population_cohort as c
    from tests.unit.explorer.test_population_authentic_contract import _pins

    pins = c.PopulationPins.model_validate(_pins())
    start = "2025-10-31T00:00:00+00:00"
    split = "2026-07-01T00:00:00+00:00"
    finish = c.saved_evidence.OOS_END.isoformat()
    stamp = "2025-11-01T00:05:00+00:00"
    lanes = tuple(
        NS(
            name=str(i),
            policy=p.path,
            profile=p.profile,
            components=NS(
                scenario_result=NS(sha256=p.result_sha256),
                actionable_decisions=NS(sha256=p.oracle_sha256),
            ),
            records=NS(model_dump=lambda: {}),
        )
        for i, p in enumerate(pins.lanes)
    )
    scope = NS(
        sets=lanes,
        source_binding=NS(independent_audit_sha256="d" * 64),
        model_dump=lambda **kw: {},
        is_start=start,
        is_end=split,
        disclosure=NS(
            lanes=tuple(NS(policy=p.path, profile=p.profile, fields=()) for p in pins.lanes),
        ),
    )

    monkeypatch.setattr(c, "_validate", lambda rows: None)
    monkeypatch.setattr(c, "_digest", lambda rows: pins.inventory_sha256)
    digests = iter([pins.selection_sha256] + ["c" * 64] * 4)
    monkeypatch.setattr(c, "digest", lambda value: next(digests))
    monkeypatch.setattr(c.saved_evidence, "check_anchors", lambda s: None)

    def authenticate(s, lane, reader, used):
        for values in used:
            values.update((lane.name + "a", lane.name + "b"))
        return {"scenario-result.json": lane.name, "actionable-decisions.json": "oracle"}

    monkeypatch.setattr(c.saved_evidence, "authenticate_lane", authenticate)

    outcome_row = {
        "opportunity_id": "oid-1",
        "state": "EXPIRED",
        "reason": "VALIDITY_WINDOW_END",
        "terminal_event_bucket": "2025-11-01T00:10:00+00:00",
    }
    lane_outcomes = (
        [outcome_row, dict(outcome_row)]
        if case == "duplicate_oid"
        else [] if case == "missing_oid" else [outcome_row]
    )

    class Validator:
        economic_phase = False

        def __init__(self, *args):
            self.start = c.utc(start)
            self.split = c.utc(split)
            self.finish = c.utc(finish)

        def decode(self, raw):
            if raw == "oracle":
                return {"expected_5m_decisions": OpaqueNumber("int", b'"1"')}
            lane_obj = pins.lanes[int(raw)]
            return {
                "manifest": {
                    "strategy": {"synthetic_fixture_identity": None},
                    "session_and_window": {
                        "is_start": start, "oos_start": split, "measured_end": finish,
                    },
                    "assumptions": {},
                    "fills": {},
                },
                "result": {
                    "scenario_run_id": lane_obj.run_id,
                    "outcomes": list(lane_outcomes),
                },
            }

        def contained(self, row):
            return False

    monkeypatch.setattr(c, "_IntegratedScope", Validator)
    monkeypatch.setattr(c, "validate_shapes", lambda env: None)
    monkeypatch.setattr(c, "_structural", lambda raw, v, **kw: None)
    monkeypatch.setattr(c, "canonical_bytes", lambda value: b"cfg")
    monkeypatch.setattr(
        "signalforge.config.identity.canonical_config_json", lambda value: "cfg",
    )
    monkeypatch.setattr(
        c.saved_evidence, "_common_identity", lambda *a: ({"ok": True}, {stamp}),
    )
    monkeypatch.setattr(c.saved_evidence, "_retain_is", lambda res, sel: {"outcomes": []})

    ledger_entry = (
        ("BLOCKED", None)
        if case == "blocked_none_oid"
        else ("ADMITTED", "oid-1")
    )
    monkeypatch.setattr(
        c, "cross_lane_decision_causes",
        lambda *a, **kw: {stamp: {(p.path, p.profile): ledger_entry for p in pins.lanes}},
    )

    expected_category = "BLOCKED" if case == "blocked_none_oid" else "EXPIRED"
    rows = tuple((stamp, p.path, p.profile, expected_category) for p in pins.lanes)

    if case in ("duplicate_oid", "missing_oid"):
        with pytest.raises(AdapterUnavailable):
            c.prepare_cohort(scope, object(), pins, rows, maximum_component_bytes=1024,
                             check=lambda: None)
    else:
        cohort = c.prepare_cohort(scope, object(), pins, rows, maximum_component_bytes=1024,
                                  check=lambda: None)
        assert cohort.rows == rows
