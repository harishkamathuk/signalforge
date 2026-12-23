"""SF-368 Increment 1 regressions: SF-423 window sweep, SF-427 candle batching, SF-424 subset."""

from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from signalforge.explorer import population
from signalforge.explorer import population_source as ps
from signalforge.explorer.boundary_source import BoundaryBinding, BoundaryProjection
from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable, Candle
from signalforge.explorer.scope import LANES, utc
from signalforge.persistence import research_chart as rc


def _candle(at_dt) -> Candle:
    return Candle(
        bucket_start=at_dt.isoformat(),
        open="100", high="101", low="99", close="100.5", volume=10,
    )


def _parent(index: int, start_dt, minutes: int) -> tuple[ps.Parent, BoundaryProjection]:
    h = "a" * 64
    end_dt = start_dt + timedelta(minutes=minutes)
    binding = BoundaryBinding(
        schema="sf367-boundary-is-source-admission-v1",
        study_identity_sha256=h, qualification_sha256=h, authority_sha256=h,
        evidence_manifest_sha256=h, independent_audit_sha256=h, diagnostic_sha256=h,
        parent_raw_sha256=h, chunk_identity=f"chunk-{index:06d}",
        chunk_start=start_dt, chunk_end=end_dt, size_policy="OBSERVED_RESOURCE_ONLY",
    )
    candles = tuple(_candle(start_dt + timedelta(minutes=i)) for i in range(minutes))
    proj = BoundaryProjection(candles, f"{index:064x}", f"{index + 100:064x}", 1024)
    return ps.Parent(f"pass-1/chunk-{index:06d}.json", binding), proj


def _reference_filter(
    projections: list[BoundaryProjection], windows: tuple[tuple[str, str], ...] | None,
) -> tuple[Candle, ...]:
    out = []
    for proj in projections:
        out.extend(
            c for c in proj.candles
            if windows is None or any(utc(a) <= utc(c.bucket_start) < utc(b) for a, b in windows)
        )
    return tuple(out)


@pytest.mark.parametrize("case", [
    "none", "empty", "unsorted_overlapping_adjacent_inverted", "cross_parent",
])
def test_sf423_prepare_parents_window_sweep_matches_reference_exactly(monkeypatch, case):
    """Exact candle selection, ordering, projection_sha256 and aggregate_sha256 equivalence."""
    p1, proj1 = _parent(1, IS_START, 10)
    p2, proj2 = _parent(2, IS_START + timedelta(minutes=10), 10)
    parents = (p1, p2)
    by_path = {p1.relative_path: proj1, p2.relative_path: proj2}

    monkeypatch.setattr(ps, "admit_boundary_parent", lambda r, path, *a, **k: by_path[path])
    pin = ps.parent_set_pin(parents)

    def t(mins: int) -> str:
        return (IS_START + timedelta(minutes=mins)).isoformat()

    if case == "none":
        windows = None
    elif case == "empty":
        windows = ()
    elif case == "unsorted_overlapping_adjacent_inverted":
        windows = (
            (t(12), t(15)),  # unsorted
            (t(5), t(3)),    # inverted (empty)
            (t(2), t(4)),    # overlaps with (3, 6)
            (t(3), t(6)),    # adjacent to (6, 8)
            (t(6), t(8)),
            (t(2), t(4)),    # duplicate
            (t(14), t(14)),  # zero-width
        )
    else:
        windows = ((t(8), t(13)),)  # spans p1 -> p2 boundary

    actual_candles, actual_proof = ps.prepare_parents(
        object(), parents, expected_bindings_sha256=pin,
        check=lambda: None, allow_volume=True, windows=windows,
    )
    expected_candles = _reference_filter([proj1, proj2], windows)
    assert actual_candles == expected_candles
    if case == "none":
        assert len(actual_candles) == 20
    elif case == "empty":
        assert actual_candles == ()
        assert len(actual_proof["parents"]) == 2
    assert actual_proof["projection_sha256"] == ps.digest(
        ps.encoded([c.model_dump() for c in expected_candles])
    )
    expected_proof = {
        "schema": "sf367-population-parent-set-v1",
        "bindings_sha256": pin,
        "parents": [
            {
                "parent": ps._record(p),
                "is_semantic_sha256": proj.is_semantic_sha256,
                "private_lineage_sha256": proj.private_lineage_sha256,
            }
            for p, proj in ((p1, proj1), (p2, proj2))
        ],
        "projection_sha256": ps.digest(ps.encoded([c.model_dump() for c in expected_candles])),
    }
    expected_aggregate = ps.digest(ps.encoded(expected_proof))
    assert actual_proof["aggregate_sha256"] == expected_aggregate
    assert actual_proof == {**expected_proof, "aggregate_sha256": expected_aggregate}


def test_sf423_prepare_parents_denies_malformed_window_and_non_monotonic_candles(monkeypatch):
    """Fail closed on malformed window timestamps and non-monotonic projected candles."""
    p1, proj1 = _parent(1, IS_START, 5)
    pin = ps.parent_set_pin((p1,))
    monkeypatch.setattr(ps, "admit_boundary_parent", lambda *a, **k: proj1)

    with pytest.raises(ValueError):
        ps.prepare_parents(
            object(), (p1,), expected_bindings_sha256=pin,
            check=lambda: None, allow_volume=True,
            windows=(("not-a-timestamp", (IS_START + timedelta(minutes=2)).isoformat()),),
        )

    # Swap middle candles while keeping endpoints valid to trigger monotonic ordering guard.
    bad_candles = (
        proj1.candles[0], proj1.candles[2], proj1.candles[1], proj1.candles[3], proj1.candles[4],
    )
    bad_proj = BoundaryProjection(bad_candles, proj1.is_semantic_sha256,
                                  proj1.private_lineage_sha256, proj1.observed_resource_bytes)
    monkeypatch.setattr(ps, "admit_boundary_parent", lambda *a, **k: bad_proj)
    with pytest.raises(AdapterUnavailable):
        ps.prepare_parents(
            object(), (p1,), expected_bindings_sha256=pin,
            check=lambda: None, allow_volume=True,
            windows=((IS_START.isoformat(), (IS_START + timedelta(minutes=5)).isoformat()),),
        )


def test_sf423_prepare_parents_linear_utc_call_count(monkeypatch):
    """Deterministic complexity regression: O(W + C) utc() calls, no brittle CI timer."""
    p1, proj1 = _parent(1, IS_START, 2_000)
    pin = ps.parent_set_pin((p1,))
    monkeypatch.setattr(ps, "admit_boundary_parent", lambda *a, **k: proj1)

    windows = tuple(
        (
            (IS_START + timedelta(minutes=i * 70)).isoformat(),
            (IS_START + timedelta(minutes=i * 70 + 20)).isoformat(),
        )
        for i in range(5_000)
    )
    utc_calls = 0
    real_utc = ps.utc

    def counted_utc(value: str):
        nonlocal utc_calls
        utc_calls += 1
        return real_utc(value)

    monkeypatch.setattr(ps, "utc", counted_utc)
    candles, _ = ps.prepare_parents(
        object(), (p1,), expected_bindings_sha256=pin,
        check=lambda: None, allow_volume=True, windows=windows,
    )
    assert len(candles) > 0
    # Pre-fix O(C * W) would invoke utc() ~20,000,000+ times; sweep uses ~2*W + C + 2 ≈ 12,002.
    assert utc_calls < 15_000


class _FakeResult:
    def __init__(self, rows: list[dict[str, Any]]):
        self._rows = rows

    def mappings(self):
        return self

    def all(self):
        return self._rows


class _FakePGConnection:
    """Minimal recording fake PostgreSQL connection for publish_chart SQL round-trip assertions."""

    def __init__(self, study_id: str, qid: str, returned_candles: list[dict[str, Any]] | None):
        self.dialect = SimpleNamespace(name="postgresql")
        self._study_id = study_id
        self._qid = qid
        self._returned_candles = returned_candles
        self.candle_inserts = 0
        self.candle_selects = 0
        self.candle_batch_sizes: list[int] = []
        self.inserted_candles: list[dict[str, Any]] = []
        self.savepoint_aborted = False

    def in_transaction(self) -> bool:
        return True

    def begin_nested(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is not None:
            self.savepoint_aborted = True
        return False

    def scalar(self, stmt):
        sql = str(stmt)
        if "qualifications" in sql:
            return True
        return self._qid

    def execute(self, stmt, params=None):
        sql = str(stmt)
        if sql.startswith("INSERT INTO") and "chart_candles" in sql:
            self.candle_inserts += 1
            batch_count = 0
            for group in getattr(stmt, "_multi_values", ()):
                for row in group:
                    if isinstance(row, dict):
                        batch_count += 1
                        self.inserted_candles.append(
                            {k.name if hasattr(k, "name") else k: v for k, v in row.items()}
                        )
            self.candle_batch_sizes.append(batch_count)
            return _FakeResult([])
        if sql.startswith("SELECT") and "chart_candles" in sql:
            self.candle_selects += 1
            rows = (
                self._returned_candles
                if self._returned_candles is not None
                else list(self.inserted_candles)
            )
            return _FakeResult(rows)
        return _FakeResult([])


def _fake_projection(study_id: str, count: int) -> dict[str, Any]:
    start = IS_START + timedelta(minutes=5)
    candles = [
        {
            "bucket_start": (start + timedelta(minutes=i)).isoformat(),
            "open": "100", "high": "101", "low": "99", "close": "100.5", "volume": 10,
        }
        for i in range(count)
    ]
    return {
        "study_id": study_id,
        "classification": "FICTIONAL",
        "source_key": "b" * 64,
        "decision_end": (start + timedelta(minutes=5)).isoformat(),
        "context_start": candles[0]["bucket_start"],
        "context_end": (start + timedelta(minutes=count)).isoformat(),
        "candle_count": count,
        "units": {"price_unit": "USD", "price_basis": "RAW", "volume_unit": "CONTRACT_COUNT"},
        "decision": {"signal_interval_end": (start + timedelta(minutes=5)).isoformat()},
        "binding": {"schema": "sf367-population-chart-fixture-v1"},
        "candles": candles,
        "lanes": [
            {"path": p, "profile": f, "category": "EXPIRED", "lane": {}}
            for p, f in sorted(LANES)
        ],
    }


@pytest.mark.parametrize("count", [6, 120])
def test_sf427_publish_chart_batches_candles_into_two_sql_statements(monkeypatch, count):
    """Deterministic SQL count: 1 multi-row INSERT + 1 range SELECT regardless of C in [6..120]."""
    study_id, qid = "a" * 64, "c" * 64
    proj = _fake_projection(study_id, count)
    rows = tuple((proj["decision_end"], p, f, "EXPIRED") for p, f in sorted(LANES))
    expected_rows = [rc._candle_row(proj, c) for c in proj["candles"]]
    conn = _FakePGConnection(study_id, qid, returned_candles=expected_rows)

    monkeypatch.setattr(rc, "_load", lambda c, sid: (rows, None, qid, None))
    read_calls = iter([
        {"status": "UNAVAILABLE", "reason_code": "NOT_PERSISTED"},
        {"status": "AVAILABLE", "view": {}},
    ])
    monkeypatch.setattr(rc, "read_chart", lambda *a, **k: next(read_calls))

    assert rc.publish_chart(conn, study_id, proj) is True
    assert conn.candle_inserts == 1
    assert conn.candle_selects == 1
    assert conn.inserted_candles == expected_rows


@pytest.mark.parametrize("tamper", ["value_mismatch", "missing_row"])
def test_sf427_publish_chart_fails_closed_on_candle_conflict_or_missing_row(monkeypatch, tamper):
    """Conflicting existing candle or missing row in range SELECT raises AdapterUnavailable."""
    study_id, qid = "a" * 64, "c" * 64
    proj = _fake_projection(study_id, 6)
    rows = tuple((proj["decision_end"], p, f, "EXPIRED") for p, f in sorted(LANES))
    expected_rows = [rc._candle_row(proj, c) for c in proj["candles"]]
    if tamper == "value_mismatch":
        tampered = [dict(r) for r in expected_rows]
        tampered[2]["close_text"] = "999"
    else:
        tampered = expected_rows[:-1]
    conn = _FakePGConnection(study_id, qid, returned_candles=tampered)

    monkeypatch.setattr(rc, "_load", lambda c, sid: (rows, None, qid, None))
    monkeypatch.setattr(
        rc, "read_chart",
        lambda *a, **k: {"status": "UNAVAILABLE", "reason_code": "NOT_PERSISTED"},
    )
    with pytest.raises(AdapterUnavailable):
        rc.publish_chart(conn, study_id, proj)
    assert conn.savepoint_aborted is True


@pytest.mark.parametrize("tamper_second_batch", [False, True])
def test_sf427_publish_chart_multi_batch_over_500_candles_and_savepoint_rollback(
    monkeypatch, tamper_second_batch,
):
    """REV-01: >500 candles splits into 500+5 batches and aborts savepoint on batch-2 conflict."""
    study_id, qid = "a" * 64, "c" * 64
    proj = _fake_projection(study_id, 505)
    rows = tuple((proj["decision_end"], p, f, "EXPIRED") for p, f in sorted(LANES))
    expected_rows = [rc._candle_row(proj, c) for c in proj["candles"]]
    returned = [dict(r) for r in expected_rows]
    if tamper_second_batch:
        returned[502]["close_text"] = "999"
    conn = _FakePGConnection(study_id, qid, returned_candles=returned)

    monkeypatch.setattr(rc, "_load", lambda c, sid: (rows, None, qid, None))
    read_calls = iter([
        {"status": "UNAVAILABLE", "reason_code": "NOT_PERSISTED"},
        {"status": "AVAILABLE", "view": {}},
    ])
    monkeypatch.setattr(rc, "read_chart", lambda *a, **k: next(read_calls))

    if tamper_second_batch:
        with pytest.raises(AdapterUnavailable):
            rc.publish_chart(conn, study_id, proj)
        assert conn.candle_inserts == 2
        assert conn.candle_batch_sizes == [500, 5]
        assert conn.candle_selects == 1
        assert conn.savepoint_aborted is True
    else:
        assert rc.publish_chart(conn, study_id, proj) is True
        assert conn.candle_inserts == 2
        assert conn.candle_batch_sizes == [500, 5]
        assert conn.candle_selects == 1
        assert conn.inserted_candles == expected_rows
        assert conn.savepoint_aborted is False


def test_sf424_index_rows_by_decision_preserves_mapping_and_denies_duplicates():
    """Rows-by-decision index matches exact mapping and fails closed on duplicate lane keys."""
    s1 = (IS_START + timedelta(minutes=5)).isoformat()
    s2 = (IS_START + timedelta(minutes=10)).isoformat()
    rows = tuple(
        (stamp, p, f, "EXPIRED" if stamp == s1 else "BLOCKED")
        for stamp in (s1, s2) for p, f in sorted(LANES)
    )
    indexed = population._index_rows_by_decision(rows)
    assert set(indexed) == {s1, s2}
    assert indexed[s1] == {(p, f): "EXPIRED" for p, f in sorted(LANES)}
    assert indexed[s2] == {(p, f): "BLOCKED" for p, f in sorted(LANES)}

    dup_rows = rows + (rows[0],)
    with pytest.raises(AdapterUnavailable):
        population._index_rows_by_decision(dup_rows)


def test_sf424_register_population_no_consecutive_duplicate_guard(monkeypatch, tmp_path):
    """Verify _guard runs once per decision (not 2x back-to-back) while gates remain live."""
    from contextlib import nullcontext

    h = "a" * 64
    stamps = [(IS_START + timedelta(minutes=5 * (i + 1))).isoformat() for i in range(3)]
    rows = tuple((s, p, f, "UNSUPPORTED") for s in stamps for p, f in sorted(LANES))
    causes = {s: {(p, f): ("CREATED", f"o-{i}") for p, f in sorted(LANES)}
              for i, s in enumerate(stamps)}
    pins = SimpleNamespace(
        classification="AUTHENTIC", study_id=h, qualification_id=h,
        inventory_sha256=h, parent_bindings_sha256=h, anchor_case="x",
    )
    cohort = SimpleNamespace(
        pins=pins, rows=rows, causes=causes, lanes={}, clear=lambda: None,
    )
    parent_proof = {"schema": "sf367-population-parent-set-v1", "bindings_sha256": h}
    parent_proof["aggregate_sha256"] = population.digest(population.encoded(parent_proof))

    counts = {"guard": 0, "bulk": 0, "resource": 0}

    def fake_guard(*a, **k):
        counts["guard"] += 1
        return rows

    def fake_bulk():
        counts["bulk"] += 1

    def register_check():
        counts["resource"] += 1

    monkeypatch.setattr(population, "publication_lock", lambda root: nullcontext())
    monkeypatch.setattr(population, "_guard", fake_guard)
    monkeypatch.setattr(population, "_check_parent_projection", lambda *a, **k: None)
    monkeypatch.setattr(population, "population_pins_payload", lambda p: {"stub": h})
    monkeypatch.setattr(population, "registered_population", lambda *a, **k: (None, None))
    monkeypatch.setattr(population, "_load", lambda *a, **k: (rows, None, h, b"{}"))
    monkeypatch.setattr(
        population.StudyProvenance, "model_validate_json", lambda raw: object(),
    )
    class _NoopAnchorLookup:
        def __init__(self, *a: object, **k: object) -> None:
            pass

        def lookup(self, _key: str) -> None:
            return None

    monkeypatch.setattr(population, "AnchorLookup", _NoopAnchorLookup)
    monkeypatch.setattr(population, "_write_entries_index", lambda *a, **k: None)
    monkeypatch.setattr(
        population, "read_chart",
        lambda *a, **k: {"status": "UNAVAILABLE", "reason_code": "UNSUPPORTED"},
    )
    monkeypatch.setattr(population, "_register", lambda *a, **k: h)

    store = SimpleNamespace(root=tmp_path)
    population.register_population(
        object(), store, cohort, SimpleNamespace(), (), parent_proof,
        revision="b" * 40, check=register_check, authentic_bulk_gate=fake_bulk,
    )
    # Entry (1) + 3 decisions (3) + pre-manifest (1) = 5 total _guard calls (not 10!).
    assert counts["guard"] == 5
    # Entry (1) + 3 decisions (3) + pre-manifest (1) = 5 live bulk gate calls.
    assert counts["bulk"] == 5
    # Entry (1) + 3 decisions (3) + pre-manifest (1) = 5 resource checks.
    assert counts["resource"] == 5


def test_sf424_prepare_population_actual_callback_wiring_deduplicates_guard(monkeypatch, tmp_path):
    """REV-02: exercise actual _prepare_population -> register_population callback wiring."""
    from contextlib import contextmanager, nullcontext

    from signalforge.explorer import boundary_source, runtime_identity, service
    from signalforge.research import delta_historical_dataset_acquisition as acq

    h = "a" * 64
    chunks = [c for c in acq.build_sf088_chunk_plan() if c.start < IS_END]
    c0 = chunks[0]
    parent = ps.Parent(
        f"pass-1/chunk-{c0.index:06d}.json",
        BoundaryBinding(
            schema="sf367-boundary-is-source-admission-v1",
            study_identity_sha256=h, qualification_sha256=h, authority_sha256=h,
            evidence_manifest_sha256=h, independent_audit_sha256=h, diagnostic_sha256=h,
            parent_raw_sha256=h, chunk_identity=c0.identity,
            chunk_start=c0.start, chunk_end=c0.end, size_policy="OBSERVED_RESOURCE_ONLY",
        ),
    )
    parents = (parent,)
    parent_pin = ps.parent_set_pin(parents)
    stamps = [(IS_START + timedelta(minutes=5 * (i + 1))).isoformat() for i in range(3)]
    rows = tuple((s, p, f, "UNSUPPORTED") for s in stamps for p, f in sorted(LANES))
    causes = {s: {(p, f): ("CREATED", f"o-{i}") for p, f in sorted(LANES)}
              for i, s in enumerate(stamps)}
    pins = SimpleNamespace(
        classification="AUTHENTIC", study_id=h, qualification_id=h,
        inventory_sha256=h, parent_bindings_sha256=parent_pin, anchor_case="x",
    )
    cohort = SimpleNamespace(pins=pins, rows=rows, causes=causes, lanes={}, clear=lambda: None)
    parent_proof = {"schema": "sf367-population-parent-set-v1", "bindings_sha256": parent_pin}
    parent_proof["aggregate_sha256"] = population.digest(population.encoded(parent_proof))

    counts = {"guard": 0, "bulk": 0, "resource": 0, "caller_check": 0}
    in_register = False
    reg_counts = {"guard": 0, "bulk": 0, "resource": 0, "caller_check": 0}

    def fake_guard(*a, **k):
        counts["guard"] += 1
        if in_register:
            reg_counts["guard"] += 1
        return rows

    def fake_bulk():
        counts["bulk"] += 1
        if in_register:
            reg_counts["bulk"] += 1

    def fake_resource():
        counts["resource"] += 1
        if in_register:
            reg_counts["resource"] += 1

    def fake_caller_check():
        counts["caller_check"] += 1
        if in_register:
            reg_counts["caller_check"] += 1

    @contextmanager
    def fake_trusted_resources(meter):
        yield fake_resource

    real_register_pop = population.register_population

    def tracked_register_pop(*args, **kwargs):
        nonlocal in_register
        in_register = True
        try:
            return real_register_pop(*args, **kwargs)
        finally:
            in_register = False

    class FakeEngine:
        def connect(self):
            return nullcontext(object())

    store_root = tmp_path / "store"
    custody_root = tmp_path / "custody"
    source_root = tmp_path / "source"
    diag_path = tmp_path / "diag" / "d.json"
    evid_path = tmp_path / "evid" / "e.json"
    for d in (store_root, custody_root, source_root, diag_path.parent, evid_path.parent):
        d.mkdir(parents=True, exist_ok=True)

    scope = SimpleNamespace(
        limits=SimpleNamespace(max_component_bytes=1024, accepted_raw_modes=(0o600,)),
        disclosure=SimpleNamespace(allow_context_volume=True),
        candle_binding=SimpleNamespace(volume_unit="CONTRACT_COUNT"),
    )

    monkeypatch.setattr(boundary_source, "trusted_local_resources", fake_trusted_resources)
    monkeypatch.setattr(runtime_identity, "require_disjoint", lambda *a, **k: None)
    monkeypatch.setattr(population, "publication_lock", lambda root: nullcontext())
    monkeypatch.setattr(population, "_guard", fake_guard)
    monkeypatch.setattr(population, "registered_population", lambda *a, **k: (None, None))
    monkeypatch.setattr(population, "_load", lambda *a, **k: (rows, None, h, b"{}"))
    monkeypatch.setattr(population.StudyProvenance, "model_validate_json", lambda raw: object())
    monkeypatch.setattr(population, "_verify_original_parent_manifest", lambda *a, **k: None)
    monkeypatch.setattr(service, "_saved_cohort_reader", lambda *a, **k: object())
    monkeypatch.setattr(
        "signalforge.explorer.population_cohort.prepare_cohort", lambda *a, **k: cohort,
    )
    monkeypatch.setattr(population, "required_windows", lambda *a, **k: ())
    monkeypatch.setattr(population, "_require_original_parent_coverage", lambda *a, **k: None)
    monkeypatch.setattr(
        "signalforge.explorer.population_source.prepare_parents",
        lambda *a, **k: ((), parent_proof),
    )
    monkeypatch.setattr(population, "_check_parent_projection", lambda *a, **k: None)
    monkeypatch.setattr(population, "population_pins_payload", lambda p: {"stub": h})
    class _NoopAnchorLookup:
        def __init__(self, *a: object, **k: object) -> None:
            pass

        def lookup(self, _key: str) -> None:
            return None

    monkeypatch.setattr(population, "AnchorLookup", _NoopAnchorLookup)
    monkeypatch.setattr(population, "_write_entries_index", lambda *a, **k: None)
    monkeypatch.setattr(
        population, "read_chart",
        lambda *a, **k: {"status": "UNAVAILABLE", "reason_code": "UNSUPPORTED"},
    )
    monkeypatch.setattr(population, "_register", lambda *a, **k: h)
    monkeypatch.setattr(population, "register_population", tracked_register_pop)

    population._prepare_population(
        FakeEngine(), SimpleNamespace(root=store_root), scope, pins,
        custody_root, source_root, parents,
        revision="b" * 40, check=fake_caller_check, authentic_bulk_gate=fake_bulk,
        diagnostic_report=diag_path, evidence_report=evid_path,
    )
    # Inside register_population (3 decisions): 1 entry + 3 decisions + 1 pre-manifest = 5 each.
    # Pre-fix check=guard caused 10 _guard and 10 bulk calls inside register_population.
    assert reg_counts["guard"] == 5
    assert reg_counts["bulk"] == 5
    assert reg_counts["resource"] == 5
    assert reg_counts["caller_check"] == 5


class _CountingRows(tuple):
    """Tuple subclass counting full iterations to prove O(1) scans of rows."""

    def __new__(cls, items):
        obj = super().__new__(cls, items)
        obj.iterations = 0
        obj.yields = 0
        return obj

    def __iter__(self):
        self.iterations += 1
        for item in super().__iter__():
            self.yields += 1
            yield item


def test_sf424_row_index_deterministic_scan_count(monkeypatch):
    """REV-04: required_windows scans cohort.rows once (O(R)), not once per decision (O(D*R))."""
    stamps = [(IS_START + timedelta(minutes=5 * (i + 1))).isoformat() for i in range(25)]
    raw_rows = tuple((s, p, f, "UNSUPPORTED") for s in stamps for p, f in sorted(LANES))
    counting_rows = _CountingRows(raw_rows)
    causes = {s: {(p, f): ("CREATED", f"o-{i}") for p, f in sorted(LANES)}
              for i, s in enumerate(stamps)}
    cohort = SimpleNamespace(rows=counting_rows, causes=causes, lanes={})
    assert population.required_windows(cohort, SimpleNamespace()) == ()
    # Pre-fix scanned all 100 rows 25 times (2,500 yields); indexed version scans once (100 yields).
    assert counting_rows.iterations == 1
    assert counting_rows.yields == len(raw_rows)
