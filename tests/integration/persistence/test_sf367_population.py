"""Full fictional pinned custody → population → PostgreSQL → API acceptance."""

import json
import os
import secrets
import subprocess
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from pydantic import ValidationError

# Import the fixture explicitly: collecting its test module first gives a
# pytest_plugins registration module-local visibility, not population visibility.
from test_sf367_chart import _cleanup
from test_sf367_chart import engine as engine

from signalforge.explorer import boundary_source, saved_evidence
from signalforge.explorer.artifact import ArtifactStore, digest, encoded
from signalforge.explorer.boundary_source import BoundaryBinding
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.chart_import import registered_receipt
from signalforge.explorer.inspection_scope import (
    CreationLimits,
    InspectionSelection,
    ProjectionSelection,
)
from signalforge.explorer.population import (
    PopulationArtifact,
    PopulationRecoveryRequired,
    population_case,
    prepare_fictional_population,
    publish_population,
    registered_population,
)
from signalforge.explorer.population_cohort import PopulationPins, fictional_authority_identity
from signalforge.explorer.population_source import Parent, parent_set_pin
from signalforge.explorer.research_api import ResearchAPI
from signalforge.explorer.scope import utc
from signalforge.persistence.research_inventory import _digest, _publish_projection
from signalforge.persistence.research_models import chart_lanes, charts, qualifications
from signalforge.persistence.research_provenance import OriginalLane
from signalforge.research.scenario_reportability import _decode_canonical
from signalforge.research.sf308_science_v2 import cross_lane_decision_causes


@pytest.fixture
def population(engine, tmp_path, monkeypatch, request):
    unit = Path(__file__).resolve().parents[2] / "unit" / "explorer"
    monkeypatch.syspath_prepend(str(unit))
    from test_saved_admission import generated_service

    variant = getattr(request, "param", "normal")
    extra = (
        {i: ("100.02", "100.05", "100.01", "100.02") for i in range(1255, 1260)}
        | {1260: ("100.2", "105", "98", "100")}
        if variant == "expiry"
        else {}
    )
    # Leave real, unselected five-minute decision slots in the extra-inventory
    # case. The oracle and scenario results are generated together, not forged.
    signals = (251, 253, 255, 256) if variant == "extra_decision" else (
        251, 252, 253, 254, 255, 256
    )
    service, custody_root, _ = generated_service(
        tmp_path / "inputs",
        monkeypatch,
        signal_counts=signals,
        entry_open="100.2",
        extra_prices=extra,
    )
    scope = service._authority.scope
    representative = json.loads(service.get_view())
    representative = {k: representative[k] for k in ("decision", "units", "candles", "lanes")}
    for paths in representative["lanes"].values():
        for lane in paths.values():
            if lane["membership"] == "CREATED":
                lane["r"] = {"status": "WITHHELD", "reason_code": "NOT_APPROVED"}
    (custody_root.parent / "representative-view.json").write_text(json.dumps(representative))
    service.close()
    service._expiry.join()
    # Explicit fictional trust-edge substitution only. No original source access.
    monkeypatch.setattr(boundary_source, "IS_START", utc(scope.is_start))
    monkeypatch.setattr(boundary_source, "IS_END", utc(scope.is_end))
    originals, saved = [], {}
    for lane in scope.sets:
        data = _decode_canonical(
            (custody_root / lane.components.scenario_result.relative_path).read_bytes()
        )
        result = data["result"]
        originals.append(
            OriginalLane.model_validate(
                {
                    "path": lane.policy,
                    "profile": lane.profile,
                    "run_id": result["scenario_run_id"],
                    "result_sha256": lane.components.scenario_result.sha256,
                    "oracle_sha256": lane.components.actionable_decisions.sha256,
                    "custody_sha256": digest(encoded(lane.records.model_dump())),
                }
            )
        )
        saved[lane.policy, lane.profile] = saved_evidence._retain_is(result, None)
    actions = {r["signal_interval_end"] for r in saved[next(iter(saved))]["outcomes"]}
    actions |= {r["interval_end"] for r in saved[next(iter(saved))]["blocked_decisions"]}
    ledger = cross_lane_decision_causes(
        saved, actions, is_start=utc(scope.is_start), oos_start=utc(scope.is_end)
    )
    rows = []
    for key, lanes in sorted(ledger.items()):
        for (path, profile), (membership, oid) in sorted(lanes.items()):
            if membership == "BLOCKED":
                category = "BLOCKED"
            else:
                row = next(
                    r for r in saved[path, profile]["outcomes"] if r["opportunity_id"] == oid
                )
                terminal = utc(row["terminal_event_bucket"])
                contained = terminal < utc(scope.is_end) or (
                    terminal == utc(scope.is_end)
                    and row["state"] == "EXPIRED"
                    and row["reason"] == "VALIDITY_WINDOW_END"
                )
                category = (
                    (row["reason"] if row["state"] == "CLOSED" else row["state"])
                    if contained
                    else "CENSORED"
                )
            rows.append((key, path, profile, category))
    rows = tuple(sorted(rows))
    if variant == "missing_decision":
        rows = tuple(row for row in rows if row[0] != rows[0][0])
    elif variant == "extra_decision":
        actual_keys = {row[0] for row in rows}
        count = int((utc(scope.is_end) - utc(scope.is_start)) / timedelta(minutes=5))
        eligible_grid = (
            (utc(scope.is_start) + timedelta(minutes=5 * offset)).isoformat()
            for offset in range(1, count + 1)
        )
        extra_key = next((key for key in eligible_grid if key not in actual_keys), None)
        assert extra_key is not None, "fictional oracle must leave an eligible grid slot"
        lanes = {(path, profile) for key, path, profile, _ in rows if key == rows[0][0]}
        assert len(lanes) == 4
        rows = tuple(sorted((*rows, *(
            (extra_key, path, profile, "BLOCKED") for path, profile in sorted(lanes)
        ))))
    sid, qid, authority = secrets.token_hex(32), secrets.token_hex(32), secrets.token_hex(32)
    root = tmp_path / "store"
    root.mkdir(mode=0o700)
    store = ArtifactStore(root, create=True)
    authority = fictional_authority_identity(store, sid, qid)
    sources = tmp_path / "parents"
    sources.mkdir(mode=0o700)
    left, split, end = (
        utc(scope.is_start),
        utc(scope.is_start) + timedelta(minutes=13),
        utc(scope.is_end),
    )
    parents = []
    for i, (a, b) in enumerate(((left, split), (split, end + timedelta(minutes=1)))):
        candles = []
        at = a
        while at < b:
            offset = (at - left) // timedelta(minutes=1)
            prices = (
                ("100.2", "105", "98", "100") if offset == 5 else ("100", "100.05", "99.95", "100")
            )
            prices = extra.get(1250 + offset, prices)
            if at >= end:
                prices = ("SEALED",) * 4
            candles.append(
                {
                    "time": int(at.timestamp()),
                    **dict(zip(("open", "high", "low", "close"), prices, strict=True)),
                    "volume": 7,
                }
            )
            at += timedelta(minutes=1)
        raw = json.dumps({"success": True, "result": candles}, separators=(",", ":")).encode()
        path = sources / f"parent-{i}.json"
        path.write_bytes(raw)
        path.chmod(0o600)
        binding = BoundaryBinding(
            schema="sf367-boundary-is-source-admission-v1",
            study_identity_sha256=sid,
            qualification_sha256=qid,
            authority_sha256=authority,
            evidence_manifest_sha256="1" * 64,
            independent_audit_sha256=scope.source_binding.independent_audit_sha256,
            diagnostic_sha256=digest(scope.source_binding.diagnostic_id.encode()),
            parent_raw_sha256=digest(raw),
            chunk_identity=f"fictional-{i}",
            chunk_start=a,
            chunk_end=b,
            size_policy="PINNED_HISTORICAL",
            parent_historical_size=len(raw),
        )
        parents.append(Parent(path.name, binding))
    parents = tuple(parents)
    # The immutable fixture pins are retained independently before any new admission.
    fields = {
        k: getattr(scope, k)
        for k in ProjectionSelection.model_fields
        if k not in ("schema_id", "limits")
    }
    limits = CreationLimits.model_validate(
        {
            k: getattr(scope.limits, k)
            for k in (
                "max_component_bytes",
                "max_total_read_bytes",
                "max_original_file_count",
                "max_view_bytes",
                "max_candle_rows",
                "accepted_raw_modes",
            )
        }
    )
    # Substitute fictional windows/source names only; use the existing standing
    # selection resource contract, with no production fixture bypass.
    selection = InspectionSelection.model_construct(
        **fields, limits=limits, schema_id="sf335-standing-local-selection-v1"
    )
    pins = PopulationPins.model_validate(
        {
            "study_id": sid,
            "qualification_id": qid,
            "authority_sha256": authority,
            "selection_sha256": digest(encoded(selection.model_dump(by_alias=True))),
            "inventory_sha256": _digest(rows),
            "lanes": tuple(originals),
            "parent_bindings_sha256": parent_set_pin(parents),
        }
    )
    with engine.begin() as connection:
        _publish_projection(connection, sid, qid, rows, None)
    yield engine, store, selection, pins, custody_root, sources, parents, rows
    _cleanup(
        engine,
        sid,
        qid,
        digest(
            encoded(
                {
                    "domain": "sf367-chart-source-v1",
                    "classification": "FICTIONAL",
                    "study_id": sid,
                }
            )
        ),
    )


def prepare(data, **kwargs):
    engine, store, scope, pins, custody, sources, parents, _ = data
    prepare_fictional_population(
        engine, store, scope, pins, custody, sources, parents, revision="a" * 40, **kwargs
    )


def test_complete_population_restart_api_and_shared_candles(population, tmp_path):
    engine, store, _, pins, custody, sources, _, rows = population
    prepare(population)
    prepare(population)  # immutable registration is idempotent
    with engine.connect() as connection:
        manifest = registered_population(store, pins.study_id, rows, pins.qualification_id, None)[1]
        assert manifest.disposition == "REGISTERED_INVENTORY_COMPLETE"
    publish_population(engine, store, pins.study_id)
    publish_population(engine, store, pins.study_id)  # exact duplicate/no-op
    publish_population(engine, store, pins.study_id, reconcile_only=True)
    # Restart/retrieval cannot reopen any original evidence.
    custody.rename(custody.with_name("custody-not-available"))
    sources.rename(sources.with_name("parents-not-available"))
    prepare(population)  # committed registration reconciles without original IO
    api = ResearchAPI(engine, "population-fixture", store=store, fictional_id=pins.study_id)
    assert api.request("/v2/chart/status")[0] == 200
    available = []
    for key in sorted({r[0] for r in rows}):
        status, body = api.request(f"/v2/studies/population-fixture/decisions/{key}/chart")
        assert status == 200
        packet = json.loads(body)
        assert packet["schema"] == "sf-research-chart-population-v1"
        assert pins.study_id not in body.decode() and pins.qualification_id not in body.decode()
        assert packet["assurance"]["adoption"] == "PROPOSED"
        assert packet["assurance"]["oos_economic_consistency"] == "NOT_VERIFIED"
        assert packet["assurance"]["oos"] == "SEALED"
        if packet["chart"]["status"] == "AVAILABLE":
            available.append(packet)
    assert len(available) >= 2
    # Kept as fictional test evidence for a downstream real Atlas decoder test.
    packet_path = tmp_path / "population-api.json"
    packet_path.write_text(json.dumps(available[0]))
    atlas = Path(__file__).resolve().parents[3] / "apps" / "backtest-atlas"
    runner = atlas / "node_modules" / ".bin" / "vitest"
    if runner.exists():
        # The real Atlas decoder/component consumes this exact PostgreSQL/API
        # packet. No network or source file is involved in frontend readback.
        result = subprocess.run(
            [str(runner), "run", "src/test/population-chart.test.tsx"],
            cwd=atlas,
            env={**os.environ, "SF367_POPULATION_PACKET": str(packet_path)},
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert result.returncode == 0, result.stdout + result.stderr
    with engine.connect() as connection:
        assert connection.scalar(
            sa.select(sa.func.count()).select_from(charts).where(charts.c.study_id == pins.study_id)
        ) == len(available)
        assert connection.scalar(
            sa.select(sa.func.count())
            .select_from(chart_lanes)
            .where(chart_lanes.c.study_id == pins.study_id)
        ) == 4 * len(available)


@pytest.mark.parametrize("population", ["missing_decision", "extra_decision"], indirect=True)
def test_population_inventory_rejects_oracle_membership_mismatch(population, monkeypatch):
    from signalforge.persistence.research_inventory import _load

    engine, store, _, pins, *_, rows = population
    # The altered inventory is internally consistent, including its DB count
    # and digest. Only the independently authenticated oracle can reject it.
    with engine.connect() as connection:
        loaded, count, qid, provenance = _load(connection, pins.study_id)
    assert loaded == rows and count == len({row[0] for row in rows})
    assert qid == pins.qualification_id and provenance is None
    assert _digest(rows) == pins.inventory_sha256
    original = saved_evidence._common_identity
    actions = []

    def observe(*args, **kwargs):
        result = original(*args, **kwargs)
        actions.append(result[1])
        return result

    monkeypatch.setattr(saved_evidence, "_common_identity", observe)
    with pytest.raises(AdapterUnavailable):
        prepare(population)
    assert len(actions) == 4 and all(value == actions[0] for value in actions)
    assert len(actions[0] ^ {row[0] for row in rows}) == 1
    assert not list((store.root / "registrations").glob("*.json"))


@pytest.mark.parametrize("fault", ["missing", "contradictory"])
def test_population_incomplete_disposition_denies_manifest(population, fault):
    _, store, _, pins, *_, rows = population
    prepare(population)
    keys = sorted({row[0] for row in rows})
    _, manifest = registered_population(store, pins.study_id, rows, pins.qualification_id, None)
    assert manifest.disposition == "REGISTERED_INVENTORY_COMPLETE"
    key = keys[0]
    case = population_case(pins.study_id, key)
    record = json.loads(store.load(case))
    assert record["decision"] == key
    if fault == "missing":
        (store.root / "registrations" / (case + ".json")).unlink()
        with pytest.raises((AdapterUnavailable, OSError)):
            registered_population(store, pins.study_id, rows, pins.qualification_id, None)
    else:
        # Two independent fail-closed boundaries: the child schema refuses
        # contradictory disposition semantics, and actual persisted tampering
        # cannot be promoted through registered manifest readback. Do not
        # bypass ArtifactStore's receipt/payload authentication with a mock.
        record["disposition"] = "REGISTERED_INVENTORY_COMPLETE"
        contradictory = encoded(record)
        with pytest.raises(ValidationError, match="SF335_EVIDENCE_UNAVAILABLE") as error:
            PopulationArtifact.model_validate_json(contradictory)
        assert len(error.value.errors()) == 1
        assert error.value.errors()[0]["type"] == "value_error"
        registration, _, _ = registered_receipt(store, case)
        view_path = store.root / "objects" / registration.object_key / "view.json"
        assert view_path.read_bytes() != contradictory
        view_path.write_bytes(contradictory)
        with pytest.raises(AdapterUnavailable):
            registered_population(store, pins.study_id, rows, pins.qualification_id, None)


@pytest.mark.parametrize("phase", ["COMMIT_UNCERTAIN", "COMMITTED_UNVERIFIED"])
def test_uncertain_commit_reconciles_before_resume(population, phase):
    engine, store, _, pins, *_ = population
    prepare(population)

    def interrupt(actual):
        if actual == phase:
            raise RuntimeError("fictional interruption")

    with pytest.raises(PopulationRecoveryRequired) as error:
        publish_population(engine, store, pins.study_id, checkpoint=interrupt)
    assert error.value.phase == phase
    publish_population(engine, store, pins.study_id)
    publish_population(engine, store, pins.study_id, reconcile_only=True)
    pending = [
        p for p in (store.root / "logs").glob("*.json") if not p.name.endswith("resolved.json")
    ]
    assert pending and all(p.with_suffix(".resolved.json").exists() for p in pending)


def test_custody_tamper_and_qualification_loss_deny(population):
    engine, _, scope, pins, root, *_ = population
    ack = root / scope.sets[0].records.producer_ack.relative_path
    ack.write_bytes(b"fictional wrong ACK")
    with pytest.raises(ValueError):
        prepare(population)
    with engine.connect() as connection:
        assert (
            connection.scalar(
                sa.select(sa.func.count())
                .select_from(charts)
                .where(charts.c.study_id == pins.study_id)
            )
            == 0
        )


def test_parent_tamper_denies_without_registration(population):
    _, store, _, pins, _, sources, parents, _ = population
    path = sources / parents[1].relative_path
    path.write_bytes(path.read_bytes().replace(b"SEALED", b"CHANGED"))
    with pytest.raises(ValueError):
        prepare(population)
    assert not (store.root / "registrations" / (population_case(pins.study_id) + ".json")).exists()


def test_invalidation_and_partial_conflict_deny(population):
    engine, store, _, pins, *_ = population
    prepare(population)
    publish_population(engine, store, pins.study_id)
    with engine.begin() as connection:
        connection.execute(
            qualifications.update()
            .where(qualifications.c.qualification_id == pins.qualification_id)
            .values(valid=False)
        )
    api = ResearchAPI(engine, "population-fixture", store=store, fictional_id=pins.study_id)
    assert api.request("/v2/chart/status")[0] == 503
    with pytest.raises(ValueError):
        publish_population(engine, store, pins.study_id)


@pytest.mark.parametrize("published", [False, True])
def test_revoked_projection_denies_population_use(population, published):
    engine, store, _, pins, _, _, _, rows = population
    prepare(population)
    if published:
        publish_population(engine, store, pins.study_id)
    api = ResearchAPI(engine, "population-fixture", store=store, fictional_id=pins.study_id)
    routes = [
        "/v2/chart/status",
        f"/v2/studies/population-fixture/decisions/{rows[0][0]}/chart",
    ]
    assert all(api.request(route)[0] == 200 for route in routes)
    with engine.connect() as connection:
        before = connection.scalar(sa.select(sa.func.count()).select_from(charts))
    # Only the projection marker changes: DB qualification and artifact status
    # stay valid, so neither can mask a missing current-authority check.
    (store.root / "projection.revoked").write_text("fictional revocation")
    for route in routes:
        status, body = api.request(route)
        assert status == 503
        assert json.loads(body) == {
            "schema": "sf-research-chart-v1", "code": "EVIDENCE_UNAVAILABLE",
        }
    with pytest.raises(AdapterUnavailable):
        registered_population(store, pins.study_id, rows, pins.qualification_id, None)
    for reconcile_only in (False, True):
        with pytest.raises(AdapterUnavailable):
            publish_population(engine, store, pins.study_id, reconcile_only=reconcile_only)
    with engine.connect() as connection:
        assert connection.scalar(sa.select(sa.func.count()).select_from(charts)) == before


def test_projection_revoked_during_population_read_denies(population, monkeypatch):
    _, store, _, pins, _, _, _, rows = population
    prepare(population)
    original = store.load
    case = population_case(pins.study_id, rows[0][0])

    def revoke_after_read(key):
        result = original(key)
        if key == case:
            (store.root / "projection.revoked").write_text("fictional mid-read revocation")
        return result

    monkeypatch.setattr(store, "load", revoke_after_read)
    with pytest.raises(AdapterUnavailable):
        registered_population(store, pins.study_id, rows, pins.qualification_id, rows[0][0])


@pytest.mark.parametrize("phase", ["COMMIT_UNCERTAIN", "COMMITTED_UNVERIFIED"])
def test_projection_revoked_at_population_commit_denies(population, phase):
    engine, store, _, pins, _, _, _, rows = population
    prepare(population)
    expected, _ = registered_population(
        store, pins.study_id, rows, pins.qualification_id, rows[0][0]
    )
    assert expected is not None

    def revoke(actual):
        if actual == phase:
            (store.root / "projection.revoked").write_text("fictional commit revocation")

    with pytest.raises(PopulationRecoveryRequired) as error:
        publish_population(engine, store, pins.study_id, checkpoint=revoke)
    assert error.value.phase == phase
    with engine.connect() as connection:
        assert connection.scalar(
            sa.select(sa.func.count()).select_from(charts).where(charts.c.study_id == pins.study_id)
        ) == (0 if phase == "COMMIT_UNCERTAIN" else 1)
    # Uncertainty remains unresolved under revoked authority; a retry must not
    # resume publication or mark the attempt reconciled.
    assert not list((store.root / "logs").glob("sf367-*.resolved.json"))
    with pytest.raises(AdapterUnavailable):
        publish_population(engine, store, pins.study_id, reconcile_only=True)


@pytest.mark.parametrize("status_route", [False, True])
def test_projection_revoked_during_population_response_denies(
    population, monkeypatch, status_route,
):
    from signalforge.explorer import research_api

    engine, store, _, pins, _, _, _, rows = population
    prepare(population)
    publish_population(engine, store, pins.study_id)
    api = ResearchAPI(engine, "population-fixture", store=store, fictional_id=pins.study_id)
    original = research_api.wire

    def revoke_after_encoding(value):
        result = original(value)
        if isinstance(value, dict) and "data_mode" in value:
            (store.root / "projection.revoked").write_text("fictional response revocation")
        return result

    monkeypatch.setattr(research_api, "wire", revoke_after_encoding)
    route = "/v2/chart/status" if status_route else (
        f"/v2/studies/population-fixture/decisions/{rows[0][0]}/chart"
    )
    status, body = api.request(route)
    assert status == 503
    assert json.loads(body) == {
        "schema": "sf-research-chart-v1", "code": "EVIDENCE_UNAVAILABLE",
    }


def test_partial_registration_resumes_without_replacing_children(population, monkeypatch):
    from signalforge.explorer import population as implementation

    _, store, _, pins, *_ = population
    original = implementation._register
    seen = []

    def interrupt(*args, **kwargs):
        result = original(*args, **kwargs)
        seen.append(result)
        if len(seen) == 1:
            raise KeyboardInterrupt()
        return result

    with monkeypatch.context() as patch:
        patch.setattr(implementation, "_register", interrupt)
        with pytest.raises(KeyboardInterrupt):
            prepare(population)
    assert not (store.root / "registrations" / (population_case(pins.study_id) + ".json")).exists()
    prepare(population)
    assert any(p.exists() for p in (store.root / "registrations").glob("*.json"))


def test_preserves_existing_representative_chart(population):
    from signalforge.persistence.research_chart import publish_fictional_chart

    engine, store, scope, pins, custody, _, _, rows = population
    view = json.loads((custody.parent / "representative-view.json").read_text())
    key = scope.selected_decision_end
    with engine.begin() as connection:
        publish_fictional_chart(connection, pins.study_id, view)
        before = (
            connection.execute(
                sa.select(charts).where(
                    charts.c.study_id == pins.study_id,
                    charts.c.decision_end == utc(key),
                )
            )
            .mappings()
            .one()
        )
    prepare(population)
    expected, record = registered_population(store, pins.study_id, rows, pins.qualification_id, key)
    assert expected is None and record.disposition == "PRESERVED"
    publish_population(engine, store, pins.study_id)
    with engine.connect() as connection:
        after = (
            connection.execute(
                sa.select(charts).where(
                    charts.c.study_id == pins.study_id,
                    charts.c.decision_end == utc(key),
                )
            )
            .mappings()
            .one()
        )
    assert dict(after) == dict(before)
    api = ResearchAPI(engine, "population-fixture", store=store, fictional_id=pins.study_id)
    status, body = api.request(f"/v2/studies/population-fixture/decisions/{key}/chart")
    assert status == 200 and json.loads(body)["schema"] == "sf-research-chart-v1"


def test_missing_source_coverage_has_explicit_unavailable_dispositions(population):
    engine, store, scope, pins, custody, sources, parents, rows = population
    available = parents[:1]
    changed_pins = pins.model_copy(update={"parent_bindings_sha256": parent_set_pin(available)})
    subset = (engine, store, scope, changed_pins, custody, sources, available, rows)
    prepare(subset)
    key = sorted({r[0] for r in rows})[-2]
    expected, record = registered_population(store, pins.study_id, rows, pins.qualification_id, key)
    assert expected is None and record.disposition == "UNAVAILABLE"
    assert record.reason == "MISSING_CANDLES"
    publish_population(engine, store, pins.study_id)


def test_ordered_parent_seam_and_missing_lane_deny(population):
    engine, store, scope, pins, custody, sources, parents, rows = population
    reverse = tuple(reversed(parents))
    bad = pins.model_copy(update={"parent_bindings_sha256": parent_set_pin(reverse)})
    with pytest.raises(ValueError):
        prepare((engine, store, scope, bad, custody, sources, reverse, rows))
    # Missing a source lane cannot become an unsupported chart mask.
    (custody / scope.sets[-1].records.verifier_ack.relative_path).unlink()
    with pytest.raises((ValueError, OSError)):
        prepare(population)


@pytest.mark.parametrize("population", ["expiry"], indirect=True)
def test_shared_expiry_boundary_and_next_opening_bucket(population):
    engine, store, scope, pins, _, _, _, rows = population
    prepare(population)
    keys = sorted({r[0] for r in rows})
    _, expired = registered_population(store, pins.study_id, rows, pins.qualification_id, keys[0])
    _, following = registered_population(store, pins.study_id, rows, pins.qualification_id, keys[1])
    lane = expired.view.lanes.REFERENCE_RAW.BTC_OHLC_PATH_V1
    assert lane.state == "EXPIRED" and lane.reason == "VALIDITY_WINDOW_END"
    assert lane.terminal_event_bucket == keys[1]
    assert utc(expired.view.candles[-1].bucket_start) + timedelta(minutes=1) == utc(keys[1])
    next_lane = following.view.lanes.REFERENCE_RAW.BTC_OHLC_PATH_V1
    assert next_lane.entry_bucket == keys[1]
    assert any(c.bucket_start == keys[1] for c in following.view.candles)
    publish_population(engine, store, pins.study_id)


@pytest.mark.parametrize("fault", ["lexeme", "partial_lane", "permission"])
def test_corrupt_or_revoked_persisted_population_denies_without_repair(population, fault):
    from signalforge.persistence.research_models import chart_candles

    engine, store, _, pins, *_ = population
    prepare(population)
    publish_population(engine, store, pins.study_id)
    key = population[-1][0][0]
    expected, _ = registered_population(
        store, pins.study_id, population[-1], pins.qualification_id, key
    )
    if fault == "permission":
        store.set_status(
            population_case(pins.study_id), permission="REVOKED", qualification="VALID"
        )
    else:
        with engine.begin() as connection:
            if fault == "lexeme":
                candle = expected["candles"][0]
                connection.execute(
                    chart_candles.update()
                    .where(
                        chart_candles.c.source_key == expected["source_key"],
                        chart_candles.c.bucket_start == utc(candle["bucket_start"]),
                    )
                    .values(open_text="0" + candle["open"])
                )
            else:
                connection.execute(
                    chart_lanes.delete().where(
                        chart_lanes.c.study_id == pins.study_id,
                        chart_lanes.c.decision_end == utc(key),
                        chart_lanes.c.path == "BTC_OHLC_PATH_V1",
                        chart_lanes.c.profile == "REFERENCE_RAW",
                    )
                )
    api = ResearchAPI(engine, "population-fixture", store=store, fictional_id=pins.study_id)
    assert api.request(f"/v2/studies/population-fixture/decisions/{key}/chart")[0] == 503
    with pytest.raises(ValueError):
        publish_population(engine, store, pins.study_id)


def test_independently_pinned_oos_parent_changes_do_not_change_is_views(population):
    engine, store, scope, pins, custody, sources, parents, rows = population
    prepare(population)
    key = rows[0][0]
    first, _ = registered_population(store, pins.study_id, rows, pins.qualification_id, key)
    sid, qid = secrets.token_hex(32), secrets.token_hex(32)
    authority = fictional_authority_identity(store, sid, qid)
    changed = []
    for parent in parents:
        path = sources / parent.relative_path
        raw = path.read_bytes().replace(b"SEALED", b"OPAQUE_DIFFERENT_OOS")
        path.write_bytes(raw)
        changed.append(
            replace(
                parent,
                binding=replace(
                    parent.binding,
                    study_identity_sha256=sid,
                    qualification_sha256=qid,
                    authority_sha256=authority,
                    parent_raw_sha256=digest(raw),
                    parent_historical_size=len(raw),
                ),
            )
        )
    changed = tuple(changed)
    second_pins = pins.model_copy(
        update={
            "study_id": sid,
            "qualification_id": qid,
            "authority_sha256": authority,
            "parent_bindings_sha256": parent_set_pin(changed),
        }
    )
    with engine.begin() as connection:
        _publish_projection(connection, sid, qid, rows, None)
    try:
        prepare((engine, store, scope, second_pins, custody, sources, changed, rows))
        second, _ = registered_population(store, sid, rows, qid, key)
        assert first["candles"] == second["candles"] and first["lanes"] == second["lanes"]
        assert first["binding"]["parent_set_sha256"] != second["binding"]["parent_set_sha256"]
        # First registration still reconciles after its original raw bytes changed;
        # a retry must use immutable registered evidence, never reread parents.
        publish_population(engine, store, pins.study_id)
        publish_population(engine, store, sid)
    finally:
        _cleanup(
            engine,
            sid,
            qid,
            digest(
                encoded(
                    {
                        "domain": "sf367-chart-source-v1",
                        "classification": "FICTIONAL",
                        "study_id": sid,
                    }
                )
            ),
        )
