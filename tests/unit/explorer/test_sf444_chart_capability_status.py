"""Deterministic unit and negative regressions for SF-444 chart capability status.

Verifies the owner-approved SF-444 contract (#368#issuecomment-8034147360):
- Indexed /v2/chart/status verifies manifest, entries index, live DB inventory,
  qualification, authority and revocation at both boundaries with zero child
  artifact loads.
- Capability readiness is not population child-integrity certification: a
  corrupt individual child may leave capability ready, while retrieving that
  child or running default full-population verification fails closed.
- Legacy non-indexed manifests continue to verify all children even when
  verify_all_children=False.
- Missing/corrupt/inconsistent manifest, entries index, DB inventory,
  qualification or revocation denies capability status fail-closed.
"""

from __future__ import annotations

import json
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from signalforge.explorer import population as pop_mod
from signalforge.explorer import research_api as api_mod
from signalforge.explorer.artifact import (
    ArtifactStore,
    QualificationStatus,
    Receipt,
    digest,
    encoded,
    write_new,
)
from signalforge.explorer.chart_import import registered_receipt
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.population import (
    PopulationArtifact,
    _entries_index_path,
    _register,
    _write_entries_index,
    population_case,
    registered_population,
)
from signalforge.explorer.population_cohort import (
    PopulationPins,
    fictional_authority_identity,
    population_pins_payload,
)
from signalforge.explorer.research_api import ResearchAPI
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
    rows: list[tuple[str, str, str, str]] = []
    for i in range(count):
        stamp = (start + timedelta(minutes=5 * i)).isoformat()
        for path, profile in sorted(LANES):
            rows.append((stamp, path, profile, "BLOCKED"))
    return tuple(rows)


def _make_pins(
    store: ArtifactStore, rows: tuple[tuple[str, str, str, str], ...],
) -> PopulationPins:
    study_id = _HEX_A
    qid = _HEX_B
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
    return PopulationPins.model_validate({
        "study_id": study_id,
        "qualification_id": qid,
        "authority_sha256": fictional_authority_identity(store, study_id, qid),
        "selection_sha256": _HEX_C,
        "inventory_sha256": _digest(rows),
        "parent_bindings_sha256": _HEX_D,
        "lanes": lanes,
    })


def _register_population(
    store: ArtifactStore,
    rows: tuple[tuple[str, str, str, str], ...],
    *,
    with_entries_index: bool = True,
) -> tuple[PopulationPins, list[str]]:
    pins = _make_pins(store, rows)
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
        receipt_sha = _register(
            store, population_case(pins.study_id, key), child, pins, _REVISION, None,
        )
        entries.append([key, receipt_sha])
    entries_sha = digest(encoded(entries))
    root_case = population_case(pins.study_id)
    if with_entries_index:
        _write_entries_index(store, root_case, entries, entries_sha)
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
    if with_entries_index:
        _register(
            store, root_case, manifest, pins, _REVISION, parent_proof,
            entries_index_sha256=entries_sha,
        )
    else:
        receipt = Receipt.model_validate({
            "schema": "sf367-population-fictional-publication-v1",
            "creator_revision": _REVISION,
            "qualification_reference": (
                "https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7497171995"
            ),
            "qualification_sha256": pins.qualification_id,
            "authority": "FICTIONAL_SF367_POPULATION_REVIEW_V1",
            "selection_sha256": pins_sha,
            "payload_sha256": digest(manifest.wire_bytes()),
            "provenance": {
                "pins": population_pins_payload(pins),
                "assurance": pop_mod.population_assurance("FICTIONAL"),
                "parent_proof": parent_proof,
            },
        })
        store.publish(root_case, manifest, receipt)
    return pins, keys


def _count_store_loads(
    store: ArtifactStore, monkeypatch: pytest.MonkeyPatch,
) -> list[str]:
    loaded: list[str] = []
    real_load = store.load

    def spy(case: str) -> bytes:
        loaded.append(case)
        return real_load(case)

    monkeypatch.setattr(store, "load", spy)
    return loaded


def test_sf444_indexed_capability_loads_zero_children(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ArtifactStore(tmp_path / "store", create=True)
    rows = _make_rows(25)
    pins, keys = _register_population(store, rows, with_entries_index=True)
    root_case = population_case(pins.study_id)
    loaded = _count_store_loads(store, monkeypatch)

    # verify_all_children=False on indexed manifest loads zero child artifacts.
    expected, manifest = registered_population(
        store, pins.study_id, rows, pins.qualification_id, None,
        verify_all_children=False,
    )
    assert expected is None
    assert manifest is not None and manifest.kind == "MANIFEST"
    assert [c for c in loaded if c != root_case] == []
    assert loaded == [root_case, root_case]

    # Default (verify_all_children=True) continues to load and verify all children.
    loaded.clear()
    expected, manifest = registered_population(
        store, pins.study_id, rows, pins.qualification_id, None,
    )
    assert expected is None and manifest is not None
    child_loads = [c for c in loaded if c != root_case]
    assert len(child_loads) == len(keys)

    # Per-decision read always verifies the requested child even if verify_all_children=False.
    loaded.clear()
    _, child = registered_population(
        store, pins.study_id, rows, pins.qualification_id, keys[0],
        verify_all_children=False,
    )
    assert child is not None and child.decision == keys[0]
    assert [c for c in loaded if c != root_case] == [population_case(pins.study_id, keys[0])]


def test_sf444_legacy_non_indexed_still_verifies_all_children(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ArtifactStore(tmp_path / "store", create=True)
    rows = _make_rows(6)
    pins, keys = _register_population(store, rows, with_entries_index=False)
    root_case = population_case(pins.study_id)
    loaded = _count_store_loads(store, monkeypatch)

    _, manifest = registered_population(
        store, pins.study_id, rows, pins.qualification_id, None,
        verify_all_children=False,
    )
    assert manifest is not None
    assert len([c for c in loaded if c != root_case]) == len(keys)

    # Corrupting a child still fails closed on legacy non-indexed manifests.
    child_case = population_case(pins.study_id, keys[-1])
    reg, _, _ = registered_receipt(store, child_case)
    (store.root / "objects" / reg.object_key / "view.json").write_bytes(b"{}")
    with pytest.raises(AdapterUnavailable):
        registered_population(
            store, pins.study_id, rows, pins.qualification_id, None,
            verify_all_children=False,
        )


def test_sf444_corrupt_child_denied_on_retrieval_and_full_verify(
    tmp_path: Path,
) -> None:
    store = ArtifactStore(tmp_path / "store", create=True)
    rows = _make_rows(5)
    pins, keys = _register_population(store, rows, with_entries_index=True)

    child_case = population_case(pins.study_id, keys[2])
    reg, _, _ = registered_receipt(store, child_case)
    (store.root / "objects" / reg.object_key / "view.json").write_bytes(b"{}")

    # Capability check (manifest + entries index) succeeds without reading child.
    _, manifest = registered_population(
        store, pins.study_id, rows, pins.qualification_id, None,
        verify_all_children=False,
    )
    assert manifest is not None and manifest.kind == "MANIFEST"

    # Retrieving the corrupt child fails closed.
    with pytest.raises(AdapterUnavailable):
        registered_population(
            store, pins.study_id, rows, pins.qualification_id, keys[2],
        )

    # Default full-population verification (prepare/publish/reconcile) fails closed.
    with pytest.raises(AdapterUnavailable):
        registered_population(
            store, pins.study_id, rows, pins.qualification_id, None,
        )


@pytest.mark.parametrize(
    "tamper",
    [
        "missing_entries_index",
        "corrupt_entries_index",
        "inventory_mismatch",
        "corrupt_manifest",
        "invalid_qualification",
        "revoked_projection",
        "revoked_view",
    ],
)
def test_sf444_capability_negative_regressions(
    tmp_path: Path, tamper: str,
) -> None:
    store = ArtifactStore(tmp_path / "store", create=True)
    rows = _make_rows(5)
    pins, _ = _register_population(store, rows, with_entries_index=True)
    root_case = population_case(pins.study_id)
    check_rows = rows

    if tamper == "missing_entries_index":
        _entries_index_path(store, root_case).unlink()
    elif tamper == "corrupt_entries_index":
        _entries_index_path(store, root_case).write_bytes(b"[]")
    elif tamper == "inventory_mismatch":
        check_rows = rows[:-4]
    elif tamper == "corrupt_manifest":
        reg, _, _ = registered_receipt(store, root_case)
        (store.root / "objects" / reg.object_key / "view.json").write_bytes(b"{}")
    elif tamper == "invalid_qualification":
        qpath = store.root / "qualifications" / (pins.qualification_id + ".json")
        qpath.write_bytes(
            QualificationStatus.model_validate({
                "schema": "sf335-qualification-status-v1",
                "qualification_sha256": pins.qualification_id,
                "state": "INVALID",
            }).model_dump_json(by_alias=True).encode(),
        )
    elif tamper == "revoked_projection":
        write_new(store.root / "projection.revoked", b"revoked")
    elif tamper == "revoked_view":
        write_new(store.root / "view.revoked", b"revoked")

    with pytest.raises(AdapterUnavailable):
        registered_population(
            store, pins.study_id, check_rows, pins.qualification_id, None,
            verify_all_children=False,
        )


def test_sf444_research_api_wiring_zero_child_loads_and_both_boundaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise actual ResearchAPI._chart_request wiring for status and decision routes."""
    store = ArtifactStore(tmp_path / "store", create=True)
    rows = _make_rows(8)
    pins, keys = _register_population(store, rows, with_entries_index=True)
    root_case = population_case(pins.study_id)

    class _FakeConn:
        dialect = SimpleNamespace(name="postgresql")

        def execution_options(self, **kwargs: Any) -> _FakeConn:
            return self

        def begin(self) -> Any:
            return nullcontext()

        def __enter__(self) -> _FakeConn:
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    class _FakeEngine:
        dialect = SimpleNamespace(name="postgresql")

        def connect(self) -> _FakeConn:
            return _FakeConn()

    live_guard_calls = 0

    def fake_load(conn: Any, study_id: str) -> tuple[Any, int, str, None]:
        return rows, len(keys), pins.qualification_id, None

    def fake_live_db_guard(conn: Any, st: Any, p: Any, **kwargs: Any) -> None:
        nonlocal live_guard_calls
        live_guard_calls += 1

    def fake_current_qual(conn: Any, study_id: str, qid: str) -> None:
        return None

    def fake_read_chart(
        conn: Any, study_id: str, key: str, r: Any, mode: str, expected: Any,
    ) -> dict[str, str]:
        return {"status": "UNAVAILABLE", "reason_code": "NOT_PERSISTED"}

    monkeypatch.setattr(api_mod, "_load", fake_load)
    monkeypatch.setattr(api_mod, "current_qualification", fake_current_qual)
    monkeypatch.setattr(api_mod, "read_chart", fake_read_chart)
    monkeypatch.setattr(pop_mod, "_live_db_guard", fake_live_db_guard)

    api = ResearchAPI(_FakeEngine(), "sf444-study", store=store, fictional_id=pins.study_id)
    loaded = _count_store_loads(store, monkeypatch)

    status, body = api.request("/v2/chart/status")
    assert status == 200
    payload = json.loads(body)
    assert payload["ready"] is True
    assert payload["chart_supported"] is True
    assert payload["cache_ttl_ms"] == 0
    assert live_guard_calls == 2
    assert [c for c in loaded if c != root_case] == []

    # Decision chart route still loads the requested child at both boundaries.
    loaded.clear()
    live_guard_calls = 0
    status, body = api.request(f"/v2/studies/sf444-study/decisions/{keys[0]}/chart")
    assert status == 200
    assert json.loads(body)["chart"] == {"status": "UNAVAILABLE", "reason_code": "UNSUPPORTED"}
    assert live_guard_calls == 2
    assert [c for c in loaded if c != root_case] == [
        population_case(pins.study_id, keys[0]),
        population_case(pins.study_id, keys[0]),
    ]

    # Corrupting keys[0] leaves /v2/chart/status 200, but denies keys[0] retrieval with 503.
    child_case = population_case(pins.study_id, keys[0])
    reg, _, _ = registered_receipt(store, child_case)
    (store.root / "objects" / reg.object_key / "view.json").write_bytes(b"{}")
    assert api.request("/v2/chart/status")[0] == 200
    assert api.request(f"/v2/studies/sf444-study/decisions/{keys[0]}/chart")[0] == 503

    # Corrupting .entries.json denies /v2/chart/status with 503.
    _entries_index_path(store, root_case).write_bytes(b"[]")
    assert api.request("/v2/chart/status")[0] == 503
