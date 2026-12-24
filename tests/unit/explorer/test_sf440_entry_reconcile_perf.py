"""Deterministic unit verification for SF-440 entry reconciliation optimisation.

Covers:
- Entry _reconcile_pending uses _live_db_guard (0 per-marker full _load calls).
- Bounded MARKER_RECONCILIATION progress events (0, every 100, total; omitted when 0).
- RunLog.progress compatibility across MARKER_RECONCILIATION + RECONCILIATION.
- reconcile_only=True invokes _reconcile_pending at entry + exit (2x, not D+1)
  while detecting concurrently introduced unresolved markers and mid-run
  tampering of resolved markers at exit.
- Mid-entry revocation/mutation fails closed before reaching RECONCILIATION.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from scripts.sf367_population_log import RunLog
from signalforge.explorer import population
from signalforge.explorer.artifact import ArtifactStore, digest, encoded, write_new
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.population import (
    PopulationArtifact,
    _register,
    _write_entries_index,
    population_case,
    publish_population,
)
from signalforge.explorer.population_cohort import (
    PopulationPins,
    fictional_authority_identity,
    population_pins_payload,
)
from signalforge.explorer.scope import LANES
from signalforge.persistence.research_inventory import _digest
from signalforge.persistence.research_provenance import OriginalLane

_HEX_A = "a" * 64
_HEX_B = "b" * 64
_HEX_C = "c" * 64
_HEX_D = "d" * 64
_REVISION = "1" * 40


def _make_rows(count: int) -> tuple[tuple[str, str, str, str], ...]:
    start = datetime(2025, 11, 1, 0, 5, tzinfo=UTC)
    return tuple(
        ((start + timedelta(minutes=5 * i)).isoformat(), path, profile, "BLOCKED")
        for i in range(count)
        for path, profile in sorted(LANES)
    )


def _setup_registered_store(
    tmp_path: Path, decision_count: int,
) -> tuple[ArtifactStore, PopulationPins, tuple[tuple[str, str, str, str], ...], list[str]]:
    store = ArtifactStore(tmp_path / "store", create=True)
    rows = _make_rows(decision_count)
    lanes = tuple(
        OriginalLane.model_validate({
            "path": path,
            "profile": profile,
            "run_id": f"{idx + 30:064x}",
            "result_sha256": f"{idx:064x}",
            "oracle_sha256": f"{idx + 10:064x}",
            "custody_sha256": f"{idx + 20:064x}",
        })
        for idx, (path, profile) in enumerate(sorted(LANES), 1)
    )
    pins = PopulationPins.model_validate({
        "study_id": _HEX_A,
        "qualification_id": _HEX_B,
        "authority_sha256": fictional_authority_identity(store, _HEX_A, _HEX_B),
        "selection_sha256": _HEX_C,
        "inventory_sha256": _digest(rows),
        "parent_bindings_sha256": _HEX_D,
        "lanes": lanes,
    })
    proof_body: dict[str, object] = {
        "schema": "sf367-population-parent-set-v1",
        "bindings_sha256": pins.parent_bindings_sha256,
        "projection_sha256": _HEX_C,
        "parents": [],
    }
    parent_proof: dict[str, object] = {
        **proof_body,
        "aggregate_sha256": digest(encoded(proof_body)),
    }
    pins_sha = digest(encoded(population_pins_payload(pins)))
    keys = sorted({r[0] for r in rows})
    entries: list[list[str]] = []
    for key in keys:
        child = PopulationArtifact.model_validate({
            "schema": "sf367-population-fictional-artifact-v1",
            "kind": "DECISION",
            "pins_sha256": pins_sha,
            "inventory_sha256": pins.inventory_sha256,
            "parent_set_sha256": parent_proof["aggregate_sha256"],
            "decision": key,
            "disposition": "UNSUPPORTED",
            "reason": "LIFECYCLE_UNSUPPORTED",
            "view": None,
        })
        rsha = _register(
            store, population_case(pins.study_id, key), child, pins, _REVISION, parent_proof,
        )
        entries.append([key, rsha])
    entries_sha = digest(encoded(entries))
    manifest = PopulationArtifact.model_validate({
        "schema": "sf367-population-fictional-artifact-v1",
        "kind": "MANIFEST",
        "pins_sha256": pins_sha,
        "inventory_sha256": pins.inventory_sha256,
        "parent_set_sha256": parent_proof["aggregate_sha256"],
        "entries_sha256": entries_sha,
        "disposition": "REGISTERED_INVENTORY_COMPLETE",
        "reason": "NONE",
    })
    root = population_case(pins.study_id)
    _write_entries_index(store, root, entries, entries_sha)
    _register(
        store, root, manifest, pins, _REVISION, parent_proof,
        entries_index_sha256=entries_sha,
    )
    return store, pins, rows, keys


class _FakeConn:
    def __enter__(self) -> _FakeConn:
        return self

    def __exit__(self, *a: object) -> None:
        return None


class _FakeEngine:
    def connect(self) -> _FakeConn:
        return _FakeConn()

    def begin(self) -> _FakeConn:
        return _FakeConn()


def _write_resolved_markers(
    store: ArtifactStore, study_id: str, keys: list[str], count: int,
) -> list[Path]:
    paths: list[Path] = []
    for i in range(count):
        key = keys[i % len(keys)]
        expected = {"decision_end": key}
        mpath = store.root / "logs" / f"sf367-{study_id}-{i:032x}.json"
        mdata = {
            "study_id": study_id,
            "decision": key,
            "projection_sha256": digest(encoded(expected)),
        }
        write_new(mpath, encoded(mdata))
        write_new(
            mpath.with_suffix(".resolved.json"),
            encoded({"marker_sha256": digest(encoded(mdata)), "state": "COMMITTED"}),
        )
        paths.append(mpath)
    return paths


def test_sf440_entry_reconcile_uses_live_db_guard_emits_progress_and_runs_twice_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store, pins, rows, keys = _setup_registered_store(tmp_path, decision_count=5)
    _write_resolved_markers(store, pins.study_id, keys, count=125)

    load_calls = 0
    full_guard_calls = 0
    live_db_guard_calls = 0
    reconcile_calls = 0

    def fake_load(_conn: object, _sid: str) -> Any:
        nonlocal load_calls
        load_calls += 1
        return rows, len(keys), pins.qualification_id, None

    def fake_guard(_conn: object, _st: object, _p: object) -> Any:
        nonlocal full_guard_calls
        full_guard_calls += 1
        return rows

    def fake_live_db_guard(*_a: object, **_k: object) -> None:
        nonlocal live_db_guard_calls
        live_db_guard_calls += 1

    real_reconcile = population._reconcile_pending

    def counting_reconcile(*a: Any, **k: Any) -> None:
        nonlocal reconcile_calls
        reconcile_calls += 1
        return real_reconcile(*a, **k)

    monkeypatch.setattr(population, "_load", fake_load)
    monkeypatch.setattr(population, "_guard", fake_guard)
    monkeypatch.setattr(population, "_live_db_guard", fake_live_db_guard)
    monkeypatch.setattr(population, "_reconcile_pending", counting_reconcile)
    monkeypatch.setattr(
        population,
        "registered_population",
        lambda _st, _sid, _r, _q, k, **kw: (
            (None, object()) if k is None else ({"decision_end": k}, SimpleRecord())
        ),
    )
    monkeypatch.setattr(population, "read_chart", lambda *a: {"status": "AVAILABLE"})

    events: list[tuple[str, int, int]] = []
    run_log = RunLog("reconcile", _REVISION, root=tmp_path / "runlog")

    def combined_progress(stage: str, done: int, total: int) -> None:
        events.append((stage, done, total))
        run_log.progress(stage, done, total)

    publish_population(
        _FakeEngine(), store, pins.study_id,
        reconcile_only=True, progress=combined_progress,
    )
    run_log.finish("COMPLETED", 0)

    # Full _load and full _guard ran ONLY once at entry (0 per-marker full _load scans!).
    assert load_calls == 1
    assert full_guard_calls == 1
    # 125 markers * 2 _live_db_guard + 5 decisions * 3 _live_db_guard = 265 calls.
    assert live_db_guard_calls == 125 * 2 + 5 * 3
    # reconcile_only=True runs _reconcile_pending at entry + exit only (2x, not D+1=6x).
    assert reconcile_calls == 2
    assert events == [
        ("MARKER_RECONCILIATION", 0, 125),
        ("MARKER_RECONCILIATION", 100, 125),
        ("MARKER_RECONCILIATION", 125, 125),
        ("RECONCILIATION", 0, 5),
        ("RECONCILIATION", 5, 5),
    ]


class SimpleRecord:
    disposition = "SUPPORTED"


def test_sf440_zero_markers_emits_no_marker_reconciliation_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store, pins, rows, keys = _setup_registered_store(tmp_path, decision_count=2)
    monkeypatch.setattr(
        population, "_load", lambda _c, _s: (rows, len(keys), pins.qualification_id, None),
    )
    monkeypatch.setattr(population, "_guard", lambda _c, _st, _p: rows)
    monkeypatch.setattr(population, "_live_db_guard", lambda *a, **k: None)
    monkeypatch.setattr(
        population,
        "registered_population",
        lambda _st, _sid, _r, _q, k, **kw: (
            (None, object()) if k is None else ({"decision_end": k}, SimpleRecord())
        ),
    )
    monkeypatch.setattr(population, "read_chart", lambda *a: {"status": "AVAILABLE"})

    events: list[tuple[str, int, int]] = []
    publish_population(
        _FakeEngine(), store, pins.study_id,
        reconcile_only=True, progress=lambda s, d, t: events.append((s, d, t)),
    )
    assert events == [("RECONCILIATION", 0, 2), ("RECONCILIATION", 2, 2)]


@pytest.mark.parametrize("mode", ["concurrent_unresolved", "tampered_resolved"])
def test_sf440_reconcile_only_exit_pass_catches_concurrent_marker_and_tamper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str,
) -> None:
    store, pins, rows, keys = _setup_registered_store(tmp_path, decision_count=3)
    existing = _write_resolved_markers(store, pins.study_id, keys, count=2)

    monkeypatch.setattr(
        population, "_load", lambda _c, _s: (rows, len(keys), pins.qualification_id, None),
    )
    monkeypatch.setattr(population, "_guard", lambda _c, _st, _p: rows)
    monkeypatch.setattr(population, "_live_db_guard", lambda *a, **k: None)
    monkeypatch.setattr(
        population,
        "registered_population",
        lambda _st, _sid, _r, _q, k, **kw: (
            (None, object()) if k is None else ({"decision_end": k}, SimpleRecord())
        ),
    )
    monkeypatch.setattr(population, "read_chart", lambda *a: {"status": "AVAILABLE"})

    concurrent_path = store.root / "logs" / f"sf367-{pins.study_id}-{'f' * 32}.json"
    injected = {"done": False}

    def inject_mid_loop(phase: str) -> None:
        if phase == "RECONCILED" and not injected["done"]:
            injected["done"] = True
            if mode == "concurrent_unresolved":
                write_new(
                    concurrent_path,
                    encoded({
                        "study_id": pins.study_id,
                        "decision": keys[2],
                        "projection_sha256": digest(encoded({"decision_end": keys[2]})),
                    }),
                )
            else:
                tampered = existing[0].with_suffix(".resolved.json")
                tampered.write_bytes(b'{"tampered":true}')
                os.utime(
                    tampered,
                    ns=(tampered.stat().st_atime_ns, tampered.stat().st_mtime_ns + 1_000_000),
                )

    if mode == "concurrent_unresolved":
        publish_population(
            _FakeEngine(), store, pins.study_id,
            reconcile_only=True, checkpoint=inject_mid_loop,
        )
        assert concurrent_path.with_suffix(".resolved.json").exists()
    else:
        with pytest.raises(AdapterUnavailable):
            publish_population(
                _FakeEngine(), store, pins.study_id,
                reconcile_only=True, checkpoint=inject_mid_loop,
            )


def test_sf440_entry_reconcile_fails_closed_mid_markers_before_reconciliation_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store, pins, rows, keys = _setup_registered_store(tmp_path, decision_count=3)
    _write_resolved_markers(store, pins.study_id, keys, count=3)

    monkeypatch.setattr(
        population, "_load", lambda _c, _s: (rows, len(keys), pins.qualification_id, None),
    )
    monkeypatch.setattr(population, "_guard", lambda _c, _st, _p: rows)
    monkeypatch.setattr(
        population,
        "registered_population",
        lambda _st, _sid, _r, _q, k, **kw: (
            (None, object()) if k is None else ({"decision_end": k}, SimpleRecord())
        ),
    )
    monkeypatch.setattr(population, "read_chart", lambda *a: {"status": "AVAILABLE"})

    calls = 0

    def fail_on_second_marker(*_a: object, **_k: object) -> None:
        nonlocal calls
        calls += 1
        if calls == 3:
            raise AdapterUnavailable()

    monkeypatch.setattr(population, "_live_db_guard", fail_on_second_marker)
    stages: list[str] = []
    with pytest.raises(AdapterUnavailable):
        publish_population(
            _FakeEngine(), store, pins.study_id,
            reconcile_only=True, progress=lambda s, _d, _t: stages.append(s),
        )
    assert stages == ["MARKER_RECONCILIATION"]
