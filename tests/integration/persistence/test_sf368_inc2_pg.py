"""Live PostgreSQL integration tests for SF-368 Option C Increment 2.

Verifies against real PostgreSQL:
- Exact byte-for-byte agreement between _rows_sql_sha256 and PostgreSQL's
  _LIVE_DB_GUARD_SQL aggregation.
- Same-cardinality in-place mutation of an unrelated research_outcomes row
  during publish_population (after earlier durable writes) fails closed
  immediately before the next decision is published.
- End-to-end indexed prepare -> publish -> ResearchAPI (/v2/chart/status and
  decision chart) with single-child readback and O(1) marker reconciliation.
- Concurrently introduced unresolved marker during publication is reconciled.
- Interrupted registration after .entries.json write resumes cleanly on exact
  match and denies on tampered .entries.json.
"""

from __future__ import annotations

import json

import pytest
import sqlalchemy as sa
from test_sf367_chart import engine as engine
from test_sf367_population import population as population
from test_sf367_population import prepare

from signalforge.explorer import population as pop_mod
from signalforge.explorer.artifact import digest, encoded, write_new
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.population import (
    _entries_index_path,
    _live_db_guard,
    _rows_sql_sha256,
    population_case,
    publish_population,
    registered_population,
)
from signalforge.explorer.research_api import ResearchAPI
from signalforge.explorer.scope import utc
from signalforge.persistence.research_models import charts, outcomes


def test_pg_live_db_guard_matches_sql_sha_and_catches_same_cardinality_mutation(
    population,
) -> None:
    engine, store, _, pins, _, _, _, rows = population
    prepare(population)

    # Verify PostgreSQL _LIVE_DB_GUARD_SQL matches Python _rows_sql_sha256 exactly.
    with engine.connect() as connection:
        _live_db_guard(
            connection, store, pins,
            expected_rows=rows,
            expected_outcomes_sha256=_rows_sql_sha256(rows),
        )

    keys = sorted({r[0] for r in rows})
    assert len(keys) >= 3
    unrelated_stamp = keys[-1]
    mutated = {"done": False}

    def mutate_after_first_commit(phase: str) -> None:
        # After decision 0 is durably committed and reconciled, mutate an
        # unrelated decision's outcome category in-place (same cardinality,
        # same decision_count, same studies.projection_sha256).
        if phase == "RECONCILED" and not mutated["done"]:
            mutated["done"] = True
            with engine.begin() as conn:
                current = conn.scalar(
                    sa.select(outcomes.c.category).where(
                        outcomes.c.study_id == pins.study_id,
                        outcomes.c.decision_end == utc(unrelated_stamp),
                        outcomes.c.path == "BTC_OHLC_PATH_V1",
                        outcomes.c.profile == "REFERENCE_RAW",
                    )
                )
                assert current is not None
                replacement = "STOP" if current != "STOP" else "TARGET"
                conn.execute(
                    outcomes.update()
                    .where(
                        outcomes.c.study_id == pins.study_id,
                        outcomes.c.decision_end == utc(unrelated_stamp),
                        outcomes.c.path == "BTC_OHLC_PATH_V1",
                        outcomes.c.profile == "REFERENCE_RAW",
                    )
                    .values(category=replacement)
                )

    with pytest.raises(AdapterUnavailable):
        publish_population(engine, store, pins.study_id, checkpoint=mutate_after_first_commit)

    assert mutated["done"] is True
    # Only the first chart (committed before the mutation) exists; subsequent
    # publication was halted immediately before writing decision 1.
    with engine.connect() as connection:
        published_count = connection.scalar(
            sa.select(sa.func.count())
            .select_from(charts)
            .where(charts.c.study_id == pins.study_id)
        )
    assert published_count == 1


def test_pg_indexed_prepare_publish_reconcile_and_api_end_to_end(
    population, monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, store, _, pins, _, _, _, rows = population
    prepare(population)

    root_case = population_case(pins.study_id)
    assert _entries_index_path(store, root_case).exists()

    keys = sorted({r[0] for r in rows})
    injected = {"done": False}
    concurrent_marker_path = store.root / "logs" / f"sf367-{pins.study_id}-{'e' * 32}.json"

    def inject_concurrent_marker(phase: str) -> None:
        if phase == "RECONCILED" and not injected["done"]:
            injected["done"] = True
            expected, _ = registered_population(
                store, pins.study_id, rows, pins.qualification_id, keys[0],
            )
            assert expected is not None
            write_new(
                concurrent_marker_path,
                encoded({
                    "study_id": pins.study_id,
                    "decision": keys[0],
                    "projection_sha256": digest(encoded(expected)),
                }),
            )

    publish_population(engine, store, pins.study_id, checkpoint=inject_concurrent_marker)
    assert injected["done"] is True
    assert concurrent_marker_path.with_suffix(".resolved.json").exists()

    # SF-444: ResearchAPI /v2/chart/status verifies manifest, entries index,
    # live DB inventory, qualification, authority and revocation at both
    # boundaries with zero child artifact loads, while single-decision chart
    # requests load only the requested child.
    api = ResearchAPI(engine, "inc2-study", store=store, fictional_id=pins.study_id)
    loaded: list[str] = []
    real_load = store.load

    def counting_load(case: str) -> bytes:
        loaded.append(case)
        return real_load(case)

    monkeypatch.setattr(store, "load", counting_load)

    status, body = api.request("/v2/chart/status")
    assert status == 200
    assert json.loads(body)["ready"] is True
    assert [c for c in loaded if c != root_case] == []

    loaded.clear()
    status, body = api.request(f"/v2/studies/inc2-study/decisions/{keys[0]}/chart")
    assert status == 200
    assert json.loads(body)["chart"]["status"] == "AVAILABLE"
    # Called twice (inside snapshot + fresh post-snapshot check), loading only keys[0] each time.
    child_loads = [c for c in loaded if c != root_case]
    assert set(child_loads) == {population_case(pins.study_id, keys[0])}
    assert len(child_loads) == 2

    # SF-444: Corrupting an individual child leaves /v2/chart/status capability
    # ready (200), but retrieving that child fails closed (503) and default
    # full-population verification (verify_all_children=True) still denies.
    from signalforge.explorer.chart_import import registered_receipt

    unrelated_case = population_case(pins.study_id, keys[-1])
    unrelated_reg, _, _ = registered_receipt(store, unrelated_case)
    (store.root / "objects" / unrelated_reg.object_key / "view.json").write_bytes(b"{}")
    status, _ = api.request("/v2/chart/status")
    assert status == 200
    status, _ = api.request(f"/v2/studies/inc2-study/decisions/{keys[-1]}/chart")
    assert status == 503
    with pytest.raises(AdapterUnavailable):
        registered_population(store, pins.study_id, rows, pins.qualification_id, None)

    # Corrupting the manifest-pinned entries index denies /v2/chart/status (503).
    entries_path = pop_mod._entries_index_path(store, root_case)
    entries_path.write_bytes(b"[]")
    status, _ = api.request("/v2/chart/status")
    assert status == 503


def test_pg_interrupted_registration_after_entries_index_resumes_and_denies_tamper(
    population, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, store, _, pins, _, _, _, rows = population
    root_case = population_case(pins.study_id)
    real_register = pop_mod._register
    failed_once = {"done": False}

    def fail_on_manifest(st, case, artifact, p, rev, proof, **kwargs):
        if artifact.kind == "MANIFEST" and not failed_once["done"]:
            failed_once["done"] = True
            raise RuntimeError("simulated crash after entries index write")
        return real_register(st, case, artifact, p, rev, proof, **kwargs)

    monkeypatch.setattr(pop_mod, "_register", fail_on_manifest)
    with pytest.raises(RuntimeError, match="simulated crash"):
        prepare(population)

    # .entries.json exists, but MANIFEST was not published.
    index_path = _entries_index_path(store, root_case)
    assert index_path.exists()
    assert not (store.root / "registrations" / (root_case + ".json")).exists()

    # Tampered .entries.json on re-entry fails closed.
    original_bytes = index_path.read_bytes()
    index_path.write_bytes(b"[]\n")
    with pytest.raises(AdapterUnavailable):
        prepare(population)

    # Exact intact .entries.json resumes and completes cleanly.
    index_path.write_bytes(original_bytes)
    prepare(population)
    assert (store.root / "registrations" / (root_case + ".json")).exists()
    _, manifest = registered_population(store, pins.study_id, rows, pins.qualification_id, None)
    assert manifest is not None and manifest.disposition == "REGISTERED_INVENTORY_COMPLETE"


def test_pg_sf440_reconcile_only_uses_live_db_guard_at_entry_and_catches_mid_entry_mutation(
    population, monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine, store, _, pins, _, _, _, rows = population
    prepare(population)
    publish_population(engine, store, pins.study_id)

    keys = sorted({r[0] for r in rows})
    marker_paths = [
        p for p in sorted((store.root / "logs").glob(f"sf367-{pins.study_id}-*.json"))
        if not p.name.endswith(".resolved.json")
    ]
    assert len(marker_paths) >= 2

    # 1. Fresh reconcile_only=True emits MARKER_RECONCILIATION + RECONCILIATION
    # and runs full _load only at entry (not per marker), while catching a
    # concurrently introduced unresolved marker at exit.
    load_count = 0
    real_load = pop_mod._load

    def counting_load(conn, sid):
        nonlocal load_count
        load_count += 1
        return real_load(conn, sid)

    monkeypatch.setattr(pop_mod, "_load", counting_load)
    concurrent_marker = store.root / "logs" / f"sf367-{pins.study_id}-{'c' * 32}.json"
    injected = {"done": False}

    def inject_concurrent(phase: str) -> None:
        if phase == "RECONCILED" and not injected["done"]:
            injected["done"] = True
            expected, _ = registered_population(
                store, pins.study_id, rows, pins.qualification_id, keys[0],
            )
            assert expected is not None
            write_new(
                concurrent_marker,
                encoded({
                    "study_id": pins.study_id,
                    "decision": keys[0],
                    "projection_sha256": digest(encoded(expected)),
                }),
            )

    events: list[tuple[str, int, int]] = []
    publish_population(
        engine, store, pins.study_id,
        reconcile_only=True,
        checkpoint=inject_concurrent,
        progress=lambda s, d, t: events.append((s, d, t)),
    )
    # _load runs at entry + inside entry _guard only (not 5x per marker).
    assert load_count <= 3
    assert events[0] == ("MARKER_RECONCILIATION", 0, len(marker_paths))
    assert ("MARKER_RECONCILIATION", len(marker_paths), len(marker_paths)) in events
    assert ("RECONCILIATION", 0, len(keys)) in events
    assert events[-1] == ("RECONCILIATION", len(keys), len(keys))
    assert concurrent_marker.with_suffix(".resolved.json").exists()

    # 2. Same-cardinality in-place mutation of an unrelated outcome mid-entry
    # marker reconciliation fails closed immediately via _live_db_guard.
    mutated = {"done": False}
    real_read_chart = pop_mod.read_chart

    def mutate_during_first_marker(conn, sid, key, r, cls, exp):
        result = real_read_chart(conn, sid, key, r, cls, exp)
        if not mutated["done"]:
            mutated["done"] = True
            with engine.begin() as mut_conn:
                current = mut_conn.scalar(
                    sa.select(outcomes.c.category).where(
                        outcomes.c.study_id == pins.study_id,
                        outcomes.c.decision_end == utc(keys[-1]),
                        outcomes.c.path == "BTC_OHLC_PATH_V1",
                        outcomes.c.profile == "REFERENCE_RAW",
                    )
                )
                assert current is not None
                replacement = "STOP" if current != "STOP" else "TARGET"
                mut_conn.execute(
                    outcomes.update()
                    .where(
                        outcomes.c.study_id == pins.study_id,
                        outcomes.c.decision_end == utc(keys[-1]),
                        outcomes.c.path == "BTC_OHLC_PATH_V1",
                        outcomes.c.profile == "REFERENCE_RAW",
                    )
                    .values(category=replacement)
                )
        return result

    monkeypatch.setattr(pop_mod, "read_chart", mutate_during_first_marker)
    with pytest.raises(AdapterUnavailable):
        publish_population(engine, store, pins.study_id, reconcile_only=True)
    assert mutated["done"] is True
