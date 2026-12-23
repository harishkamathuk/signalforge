"""Deterministic verification for SF-368 Option C Increment 2.

Covers:
- SF-426 additive hash-pinned entries index: O(1) single-decision readback,
  legacy manifest backward compatibility, fail-closed index tamper/absence,
  child artifact tamper and revocation detection.
- Proposal A custody guard split: per-chunk _live_guard vs lane entry/exit
  full _guard and mid-chunk revocation/qualification denial.
- Proposal B operation-local AnchorLookup: O(1) non-matching key resolution,
  live detection of anchor/representative underlying artifact mutations,
  mid-run representative add/delete, and revocation.
- Proposal C _live_db_guard: single-SQL-statement cryptographic outcomes digest
  catching same-cardinality in-place mutations of unrelated outcomes.
- SF-428 _reconcile_pending: O(1) per-decision marker reconciliation skipping
  unchanged verified resolved markers while catching concurrent unresolved
  markers and mid-run tamper/deletion of resolved markers.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from signalforge.explorer import boundary_source, chart_import, population, saved_evidence
from signalforge.explorer.artifact import (
    ArtifactStore,
    QualificationStatus,
    Receipt,
    digest,
    encoded,
    metadata,
    read_private,
    write_new,
)
from signalforge.explorer.chart_import import AnchorLookup, registered_receipt, representative_case
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.population import (
    PopulationArtifact,
    _entries_index_path,
    _live_db_guard,
    _live_guard,
    _reconcile_pending,
    _register,
    _rows_sql_sha256,
    _write_entries_index,
    population_case,
    registered_population,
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
    rows: list[tuple[str, str, str, str]] = []
    for i in range(count):
        stamp = (start + timedelta(minutes=5 * i)).isoformat()
        for path, profile in sorted(LANES):
            rows.append((stamp, path, profile, "BLOCKED"))
    return tuple(rows)


def _make_pins(store: ArtifactStore, rows: tuple[tuple[str, str, str, str], ...]) -> PopulationPins:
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


def _register_fictional_population(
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
            store, population_case(pins.study_id, key), child, pins, _REVISION, parent_proof,
        )
        entries.append([key, receipt_sha])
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
    if with_entries_index:
        _write_entries_index(store, root, entries, entries_sha)
    _register(
        store, root, manifest, pins, _REVISION, parent_proof,
        entries_index_sha256=entries_sha if with_entries_index else None,
    )
    return pins, keys


def test_sf426_indexed_readback_loads_single_child_independent_of_d(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ArtifactStore(tmp_path / "store", create=True)
    rows = _make_rows(12)
    pins, keys = _register_fictional_population(store, rows, with_entries_index=True)

    loaded: list[str] = []
    real_load = store.load

    def counting_load(case: str) -> bytes:
        loaded.append(case)
        return real_load(case)

    monkeypatch.setattr(store, "load", counting_load)
    root_case = population_case(pins.study_id)

    # Single-decision readback loads only the manifest root (before/after) and 1 child.
    expected, record = registered_population(
        store, pins.study_id, rows, pins.qualification_id, keys[5],
    )
    assert expected is None and record is not None and record.decision == keys[5]
    child_loads = [c for c in loaded if c != root_case]
    assert child_loads == [population_case(pins.study_id, keys[5])]

    # Full manifest readback (decision=None) preserves full verification of all D children.
    loaded.clear()
    _, manifest = registered_population(
        store, pins.study_id, rows, pins.qualification_id, None,
    )
    assert manifest is not None and manifest.kind == "MANIFEST"
    assert len([c for c in loaded if c != root_case]) == len(keys)


def test_sf426_legacy_manifest_without_entries_index_remains_readable(tmp_path: Path) -> None:
    store = ArtifactStore(tmp_path / "store", create=True)
    rows = _make_rows(4)
    pins, keys = _register_fictional_population(store, rows, with_entries_index=False)
    root_case = population_case(pins.study_id)
    assert not _entries_index_path(store, root_case).exists()

    _, manifest = registered_population(
        store, pins.study_id, rows, pins.qualification_id, None,
    )
    assert manifest is not None and manifest.kind == "MANIFEST"

    _, child = registered_population(
        store, pins.study_id, rows, pins.qualification_id, keys[2],
    )
    assert child is not None and child.decision == keys[2]


@pytest.mark.parametrize("fault", ["missing_index", "corrupt_bytes", "wrong_hash_entry"])
def test_sf426_indexed_manifest_missing_or_tampered_index_fails_closed(
    tmp_path: Path, fault: str,
) -> None:
    store = ArtifactStore(tmp_path / "store", create=True)
    rows = _make_rows(4)
    pins, keys = _register_fictional_population(store, rows, with_entries_index=True)
    index_path = _entries_index_path(store, population_case(pins.study_id))

    if fault == "missing_index":
        index_path.unlink()
    elif fault == "corrupt_bytes":
        index_path.write_bytes(b"not-valid-json")
    else:
        parsed = metadata(read_private(index_path, 4096))
        assert isinstance(parsed, list)
        parsed[0][1] = "f" * 64
        index_path.write_bytes(encoded(parsed))

    with pytest.raises(AdapterUnavailable):
        registered_population(store, pins.study_id, rows, pins.qualification_id, keys[0])
    with pytest.raises(AdapterUnavailable):
        registered_population(store, pins.study_id, rows, pins.qualification_id, None)


@pytest.mark.parametrize("fault", ["tampered_child", "projection_revoked", "view_revoked"])
def test_sf426_indexed_readback_detects_tampered_child_and_revocation(
    tmp_path: Path, fault: str,
) -> None:
    store = ArtifactStore(tmp_path / "store", create=True)
    rows = _make_rows(4)
    pins, keys = _register_fictional_population(store, rows, with_entries_index=True)
    if fault == "tampered_child":
        case = population_case(pins.study_id, keys[1])
        reg, _, _ = registered_receipt(store, case)
        (store.root / "objects" / reg.object_key / "view.json").write_bytes(b"{}")
    elif fault == "projection_revoked":
        (store.root / "projection.revoked").write_text("revoked")
    else:
        (store.root / "view.revoked").write_text("revoked")

    with pytest.raises(AdapterUnavailable):
        registered_population(store, pins.study_id, rows, pins.qualification_id, keys[1])


def test_proposal_a_custody_chunks_use_live_guard_and_lanes_bracket_full_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ArtifactStore(tmp_path / "store", create=True)
    rows = _make_rows(2)
    pins = _make_pins(store, rows)

    full_guard_calls = 0
    live_guard_calls = 0
    chunk_checks_invoked = 0

    def fake_full_guard(conn: object, st: object, p: object) -> Any:
        nonlocal full_guard_calls
        full_guard_calls += 1
        return rows

    def fake_live_guard(conn: object, st: object, p: object) -> None:
        nonlocal live_guard_calls
        live_guard_calls += 1

    class _FakeReader:
        def __init__(self, check: Any) -> None:
            self.check = check

        def read_chunks(self, count: int) -> None:
            nonlocal chunk_checks_invoked
            for _ in range(count):
                chunk_checks_invoked += 1
                self.check()

    class _FakeConnection:
        def __enter__(self) -> _FakeConnection:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    class _FakeEngine:
        def connect(self) -> _FakeConnection:
            return _FakeConnection()

    class _FakeResources:
        def __enter__(self) -> Any:
            return lambda: None

        def __exit__(self, *args: object) -> None:
            return None

    class _StopAfterCustody(RuntimeError):
        pass

    from signalforge.explorer import population_cohort, population_source, service

    monkeypatch.setattr(population, "_guard", fake_full_guard)
    monkeypatch.setattr(population, "_live_guard", fake_live_guard)
    monkeypatch.setattr(population, "registered_population", lambda *a, **k: (None, None))
    monkeypatch.setattr(population_source, "parent_set_pin", lambda _p: pins.parent_bindings_sha256)
    monkeypatch.setattr(boundary_source, "boundary_resources", lambda *a, **k: _FakeResources())
    monkeypatch.setattr(
        service, "_saved_cohort_reader", lambda _s, _r, _b, check: _FakeReader(check),
    )

    lane_events: list[str] = []

    def fake_auth_lane(_scope: object, lane: Any, reader: _FakeReader, used: Any) -> dict[str, Any]:
        lane_events.append(f"lane:{lane.name}")
        # Simulate 50 chunks per lane (200 chunks total across 4 lanes).
        reader.read_chunks(50)
        for s in used:
            s.add(f"{lane.name}-1")
            s.add(f"{lane.name}-2")
        return {}

    monkeypatch.setattr(saved_evidence, "check_anchors", lambda _s: None)
    monkeypatch.setattr(saved_evidence, "authenticate_lane", fake_auth_lane)

    orig_prepare = population_cohort.prepare_cohort

    def wrapped_prepare(scope: Any, reader: Any, p: Any, r: Any, **kwargs: Any) -> Any:
        # Stop right after LANE_CUSTODY completes (before structural decoding).
        orig_progress = kwargs.get("progress", lambda *a: None)

        def progress(stage: str, done: int, total: int) -> None:
            orig_progress(stage, done, total)
            if stage == "STRUCTURAL_VALIDATION":
                raise _StopAfterCustody()

        kwargs["progress"] = progress
        return orig_prepare(scope, reader, p, r, **kwargs)

    monkeypatch.setattr(population_cohort, "prepare_cohort", wrapped_prepare)

    fake_scope = SimpleNamespace(
        limits=SimpleNamespace(
            max_total_read_bytes=1024,
            max_original_file_count=10,
            max_component_bytes=1024,
            wall_seconds=10,
            cpu_seconds=10,
            memory_bytes=1024 * 1024,
            accepted_raw_modes=(0o600,),
        ),
        sets=[SimpleNamespace(name=f"lane-{i}") for i in range(4)],
        model_dump=lambda by_alias=True: {"stub": True},
    )
    pins = pins.model_copy(
        update={"selection_sha256": digest(encoded({"stub": True}))},
    )

    with pytest.raises(_StopAfterCustody):
        population._prepare_population(
            _FakeEngine(), store, fake_scope, pins,
            tmp_path, tmp_path, (object(),),
            revision=_REVISION, check=lambda: None,
            authentic_bulk_gate=None, diagnostic_report=None, evidence_report=None,
        )

    # 200 chunk reads invoke _live_guard 200 times and NEVER invoke full _guard.
    assert chunk_checks_invoked == 200
    assert live_guard_calls == 200
    # Full _guard ran only at: entry (1) + prepare_cohort entry (1) + 4 lanes * (entry + exit) (8)
    # = 10 calls total (strictly lane-bounded, independent of the 200 chunks).
    assert full_guard_calls == 10
    assert len(lane_events) == 4


@pytest.mark.parametrize("fault", ["db_invalid", "file_invalid", "projection_revoked"])
def test_proposal_a_live_guard_fails_closed_mid_chunk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str,
) -> None:
    store = ArtifactStore(tmp_path / "store", create=True)
    rows = _make_rows(1)
    pins = _make_pins(store, rows)

    if fault == "db_invalid":
        def deny_qual(*_a: object) -> None:
            raise AdapterUnavailable()

        monkeypatch.setattr(population, "current_qualification", deny_qual)
    else:
        monkeypatch.setattr(population, "current_qualification", lambda *a: None)

    if fault == "file_invalid":
        qstatus = QualificationStatus.model_validate({
            "schema": "sf335-qualification-status-v1",
            "qualification_sha256": pins.qualification_id,
            "state": "INVALID",
        })
        write_new(
            store.root / "qualifications" / (pins.qualification_id + ".json"),
            qstatus.model_dump_json(by_alias=True).encode(),
        )
    elif fault == "projection_revoked":
        (store.root / "projection.revoked").write_text("revoked")

    with pytest.raises(AdapterUnavailable):
        _live_guard(object(), store, pins)


def _setup_anchor_store(
    tmp_path: Path, *, with_representative: bool = False,
) -> tuple[ArtifactStore, str, Any, str, str | None]:
    store = ArtifactStore(tmp_path / "anchor-store", create=True)
    anchor_case = "sf367-anchor-case"
    qid = _HEX_B
    qstatus = QualificationStatus.model_validate({
        "schema": "sf335-qualification-status-v1",
        "qualification_sha256": qid,
        "state": "VALID",
    })
    write_new(
        store.root / "qualifications" / (qid + ".json"),
        qstatus.model_dump_json(by_alias=True).encode(),
    )

    def write_case(case_name: str, payload: bytes) -> None:
        obj_key = f"obj_{case_name.replace('-', '_')}"
        obj_dir = store.root / "objects" / obj_key
        obj_dir.mkdir(mode=0o700)
        write_new(obj_dir / "view.json", payload)
        receipt = Receipt.model_validate({
            "schema": "sf335-private-publication-v1",
            "payload_sha256": digest(payload),
            "qualification_sha256": qid,
            "selection_sha256": _HEX_C,
            "creator_revision": _REVISION,
            "qualification_reference": (
                "https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-7497171995"
            ),
            "authority": "APPROVE_STANDING_LOCAL_IS_RESEARCH_AND_DEVELOPMENT_AUTHORITY_V1",
            "provenance": {},
        })
        receipt_raw = receipt.model_dump_json(by_alias=True).encode()
        write_new(obj_dir / "receipt.json", receipt_raw)
        reg_raw = encoded({
            "schema": "sf335-artifact-registration-v1",
            "object_key": obj_key,
            "receipt_sha256": digest(receipt_raw),
            "payload_sha256": digest(payload),
            "qualification_sha256": qid,
            "selection_sha256": _HEX_C,
        })
        write_new(store.root / "registrations" / (case_name + ".json"), reg_raw)
        status_raw = encoded({
            "schema": "sf335-artifact-status-v1",
            "registration_sha256": digest(reg_raw),
            "permission": "ACTIVE",
            "qualification": "VALID",
            "superseded_by": None,
        })
        write_new(store.root / "status" / (case_name + ".json"), status_raw)

    write_case(anchor_case, b'{"kind":"anchor"}')
    extra_case = representative_case(store, anchor_case)
    rep_key: str | None = None
    if with_representative:
        write_case(extra_case, b'{"kind":"representative"}')
        rep_key = "2025-11-01T00:15:00+00:00"

    from signalforge.explorer.inventory_import import authority_identity

    identity = SimpleNamespace(
        qualification_id=qid,
        status_authority_sha256=authority_identity(store, anchor_case),
    )
    return store, anchor_case, identity, "2025-11-01T00:05:00+00:00", rep_key


def test_proposal_b_anchor_lookup_invokes_registered_projection_only_at_entry_and_matches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store, anchor_case, identity, orig_key, rep_key = _setup_anchor_store(
        tmp_path, with_representative=True,
    )
    assert rep_key is not None
    reg_proj_calls: list[bool] = []
    live_proj_calls: list[str | None] = []

    def fake_reg_proj(
        _st: object, _c: str, _id: object, *, representative: bool = False,
    ) -> dict[str, Any]:
        reg_proj_calls.append(representative)
        return {"decision_end": rep_key if representative else orig_key}

    def fake_proj_for_key(
        _st: object, _c: str, _id: object, key: str | None,
    ) -> dict[str, Any] | None:
        live_proj_calls.append(key)
        if key in (orig_key, rep_key):
            return {"decision_end": key}
        return None

    monkeypatch.setattr(chart_import, "registered_projection", fake_reg_proj)
    monkeypatch.setattr(chart_import, "projection_for_key", fake_proj_for_key)

    lookup = AnchorLookup(store, anchor_case, identity)
    assert reg_proj_calls == [False, True]

    start = datetime(2025, 11, 1, 0, 5, tzinfo=UTC)
    keys = [(start + timedelta(minutes=5 * i)).isoformat() for i in range(20)]
    results = {k: lookup.lookup(k) for k in keys}

    assert results[orig_key] == {"decision_end": orig_key}
    assert results[rep_key] == {"decision_end": rep_key}
    assert all(results[k] is None for k in keys if k not in (orig_key, rep_key))
    # Heavy registered_projection ran only at entry (2); live lookup ran only for 2 matches.
    assert len(reg_proj_calls) == 2
    assert live_proj_calls == [orig_key, rep_key]


@pytest.mark.parametrize(
    "mutation",
    [
        "anchor_view",
        "anchor_receipt",
        "anchor_status",
        "anchor_registration",
        "rep_added",
        "rep_deleted",
        "rep_view",
        "projection_revoked",
        "qual_invalid",
    ],
)
def test_proposal_b_anchor_lookup_detects_underlying_artifact_and_rep_mutations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutation: str,
) -> None:
    with_rep = mutation in ("rep_deleted", "rep_view")
    store, anchor_case, identity, orig_key, rep_key = _setup_anchor_store(
        tmp_path, with_representative=with_rep,
    )
    monkeypatch.setattr(
        chart_import,
        "registered_projection",
        lambda _st, _c, _id, *, representative=False: {
            "decision_end": rep_key if representative else orig_key,
        },
    )
    lookup = AnchorLookup(store, anchor_case, identity)
    non_matching_key = "2025-11-01T00:55:00+00:00"
    assert lookup.lookup(non_matching_key) is None

    extra_case = representative_case(store, anchor_case)
    anchor_reg, _, _ = registered_receipt(store, anchor_case)

    if mutation == "anchor_view":
        (store.root / "objects" / anchor_reg.object_key / "view.json").write_bytes(
            b'{"kind":"tampered"}'
        )
    elif mutation == "anchor_receipt":
        (store.root / "objects" / anchor_reg.object_key / "receipt.json").write_bytes(b"{}")
    elif mutation == "anchor_status":
        (store.root / "status" / (anchor_case + ".json")).write_bytes(b"{}")
    elif mutation == "anchor_registration":
        (store.root / "registrations" / (anchor_case + ".json")).write_bytes(b"{}")
    elif mutation == "rep_added":
        write_new(store.root / "registrations" / (extra_case + ".json"), b"{}")
    elif mutation == "rep_deleted":
        (store.root / "registrations" / (extra_case + ".json")).unlink()
    elif mutation == "rep_view":
        rep_reg, _, _ = registered_receipt(store, extra_case)
        (store.root / "objects" / rep_reg.object_key / "view.json").write_bytes(
            b'{"kind":"tampered-rep"}'
        )
    elif mutation == "projection_revoked":
        (store.root / "projection.revoked").write_text("revoked")
    elif mutation == "qual_invalid":
        qstatus = QualificationStatus.model_validate({
            "schema": "sf335-qualification-status-v1",
            "qualification_sha256": identity.qualification_id,
            "state": "INVALID",
        })
        (store.root / "qualifications" / (identity.qualification_id + ".json")).write_bytes(
            qstatus.model_dump_json(by_alias=True).encode()
        )

    with pytest.raises(AdapterUnavailable):
        lookup.lookup(non_matching_key)


@pytest.mark.parametrize("target", ["anchor", "representative"])
def test_proposal_b_anchor_lookup_denies_replacement_during_init_authentication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str,
) -> None:
    store, anchor_case, identity, orig_key, rep_key = _setup_anchor_store(
        tmp_path, with_representative=(target == "representative"),
    )
    extra_case = representative_case(store, anchor_case)

    def mutate_during_auth(
        _st: object, _c: str, _id: object, *, representative: bool = False,
    ) -> dict[str, Any]:
        if (target == "anchor" and not representative) or (
            target == "representative" and representative
        ):
            case_to_mutate = extra_case if representative else anchor_case
            reg, _, _ = registered_receipt(store, case_to_mutate)
            (store.root / "objects" / reg.object_key / "view.json").write_bytes(
                b'{"kind":"replaced-during-auth"}'
            )
        return {"decision_end": rep_key if representative else orig_key}

    monkeypatch.setattr(chart_import, "registered_projection", mutate_during_auth)
    with pytest.raises(AdapterUnavailable):
        AnchorLookup(store, anchor_case, identity)


def test_proposal_c_live_db_guard_detects_same_cardinality_unrelated_outcome_mutation(
    tmp_path: Path,
) -> None:
    store = ArtifactStore(tmp_path / "store", create=True)
    rows = _make_rows(3)
    pins = _make_pins(store, rows)
    expected_sha = _rows_sql_sha256(rows)

    # Mutate one unrelated outcome category in-place (same cardinality, same decision count).
    mutated_rows = list(rows)
    stamp, path, profile, _ = mutated_rows[-1]
    mutated_rows[-1] = (stamp, path, profile, "STOP")
    mutated_sha = _rows_sql_sha256(tuple(mutated_rows))
    assert mutated_sha != expected_sha

    class _FakePGResult:
        def __init__(self, row: Any) -> None:
            self._row = row

        def one_or_none(self) -> Any:
            return self._row

    class _FakePGConn:
        dialect = SimpleNamespace(name="postgresql")

        def __init__(self, outcomes_sha: str, valid: bool = True) -> None:
            self.outcomes_sha = outcomes_sha
            self.valid = valid
            self.queries = 0

        def execute(self, _sql: Any, _params: dict[str, Any]) -> _FakePGResult:
            self.queries += 1
            return _FakePGResult(SimpleNamespace(
                qualification_id=pins.qualification_id,
                projection_sha256=pins.inventory_sha256,
                decision_count=3,
                classification="FICTIONAL",
                provenance=None,
                provenance_sha256=None,
                valid=self.valid,
                actual_decisions=3,
                actual_outcomes=len(rows),
                authentic_study_count=0,
                outcomes_sha256=self.outcomes_sha,
            ))

    good_conn = _FakePGConn(expected_sha)
    _live_db_guard(
        good_conn, store, pins, expected_rows=rows, expected_outcomes_sha256=expected_sha,
    )
    assert good_conn.queries == 1

    # Same-cardinality in-place mutation of an unrelated outcome fails closed immediately.
    mutated_conn = _FakePGConn(mutated_sha)
    with pytest.raises(AdapterUnavailable):
        _live_db_guard(
            mutated_conn, store, pins, expected_rows=rows, expected_outcomes_sha256=expected_sha,
        )

    # Concurrent qualification invalidation fails closed immediately.
    invalid_conn = _FakePGConn(expected_sha, valid=False)
    with pytest.raises(AdapterUnavailable):
        _live_db_guard(
            invalid_conn, store, pins, expected_rows=rows, expected_outcomes_sha256=expected_sha,
        )


def test_sf428_reconcile_pending_skips_unchanged_resolved_and_catches_concurrent_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = ArtifactStore(tmp_path / "store", create=True)
    rows = _make_rows(5)
    pins, keys = _register_fictional_population(store, rows, with_entries_index=True)

    # Create M=4 pre-existing resolved markers.
    marker_paths: list[Path] = []
    for i in range(4):
        expected_proj = {"decision_end": keys[i], "marker_idx": i}
        mpath = store.root / "logs" / f"sf367-{pins.study_id}-{i:032x}.json"
        mdata = {
            "study_id": pins.study_id,
            "decision": keys[i],
            "projection_sha256": digest(encoded(expected_proj)),
        }
        write_new(mpath, encoded(mdata))
        write_new(
            mpath.with_suffix(".resolved.json"),
            encoded({"marker_sha256": digest(encoded(mdata)), "state": "COMMITTED"}),
        )
        marker_paths.append(mpath)

    db_connects = 0

    class _FakeConn:
        def __enter__(self) -> _FakeConn:
            return self

        def __exit__(self, *a: object) -> None:
            return None

    class _FakeEngine:
        def connect(self) -> _FakeConn:
            nonlocal db_connects
            db_connects += 1
            return _FakeConn()

    monkeypatch.setattr(
        population, "_load", lambda _c, _sid: (rows, len(keys), pins.qualification_id, None),
    )
    monkeypatch.setattr(population, "_guard", lambda _c, _st, _p: rows)
    monkeypatch.setattr(
        population,
        "registered_population",
        lambda _st, _sid, _r, _q, k, **kw: (
            {"decision_end": k, "marker_idx": keys.index(k)},
            object(),
        ),
    )
    monkeypatch.setattr(population, "read_chart", lambda *a: {"status": "AVAILABLE"})

    verified_resolved: dict[str, Any] = {}
    engine = _FakeEngine()

    # Entry pass verifies all 4 existing markers.
    _reconcile_pending(engine, store, pins.study_id, verified_resolved=verified_resolved)
    assert db_connects == 4
    assert len(verified_resolved) == 4

    # Subsequent pass with no new markers opens 0 DB connections.
    db_connects = 0
    _reconcile_pending(engine, store, pins.study_id, verified_resolved=verified_resolved)
    assert db_connects == 0

    # Concurrently introduced unresolved marker is detected and reconciled in O(1) (1 DB connect).
    concurrent_path = store.root / "logs" / f"sf367-{pins.study_id}-{'f' * 32}.json"
    concurrent_expected = {"decision_end": keys[4], "marker_idx": 4}
    write_new(
        concurrent_path,
        encoded({
            "study_id": pins.study_id,
            "decision": keys[4],
            "projection_sha256": digest(encoded(concurrent_expected)),
        }),
    )
    db_connects = 0
    _reconcile_pending(engine, store, pins.study_id, verified_resolved=verified_resolved)
    assert db_connects == 1
    assert concurrent_path.with_suffix(".resolved.json").exists()

    # Tampering an already-verified .resolved.json invalidates its stat signature and fails closed.
    tampered = marker_paths[0].with_suffix(".resolved.json")
    tampered.write_bytes(b'{"tampered":true}')
    os.utime(tampered, ns=(tampered.stat().st_atime_ns, tampered.stat().st_mtime_ns + 1_000_000))
    with pytest.raises(AdapterUnavailable):
        _reconcile_pending(engine, store, pins.study_id, verified_resolved=verified_resolved)
