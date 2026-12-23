"""Runner stop/recovery regressions using invented metadata; no private evidence."""

import json
import sys
from pathlib import Path

import pytest

from scripts import sf367_population as runner
from signalforge.explorer import artifact, population

REVISION = "b" * 40
GRANT = f"{runner.AUTHORITY}\n{REVISION}\n".encode()


class Log:
    """Records every runner interaction; never touches the real private state root."""

    instances: list["Log"] = []

    def __init__(self, mode, revision):
        self.mode, self.revision = mode, revision
        self.stages, self.terminal, self.emitted, self.gates = [], None, [], 0
        Log.instances.append(self)

    def stage(self, stage):
        self.stages.append(stage)

    def emit(self, event, **fields):
        self.emitted.append(event)

    def progress(self, stage, done, total):
        pass

    def gate_passed(self):
        self.gates += 1

    def finish(self, status, code, error):
        self.terminal = (status, code, error)


class FakeStore:
    def __init__(self, root):
        self.root = Path(root)


@pytest.fixture
def harness(monkeypatch, tmp_path):
    Log.instances = []
    refs, adoption = tmp_path / "refs.json", tmp_path / "adoption.json"
    files = {
        runner.GRANT: GRANT,
        refs: json.dumps({"adoption_control": str(adoption)}).encode(),
        adoption: json.dumps({"store": str(tmp_path / "store"), "case": "x"}).encode(),
    }
    monkeypatch.setattr(runner, "RunLog", Log)
    monkeypatch.setattr(runner, "GRANT", tmp_path / "grant")
    monkeypatch.setattr(runner, "CONFIG", tmp_path)
    files[tmp_path / "grant"] = GRANT
    files[tmp_path / "sf367-source-references.json"] = files[refs]

    def read(path, maximum):
        return files[Path(path)]

    def git(*args):
        return REVISION if args == ("rev-parse", "HEAD") else ""

    monkeypatch.setattr(runner, "git", git)
    monkeypatch.setattr(artifact, "read_private", read)
    monkeypatch.setattr(artifact, "ArtifactStore", FakeStore)
    monkeypatch.setattr(sys, "argv", ["sf367_population", "prepare"])
    monkeypatch.delenv("SF367_DATABASE_URL", raising=False)
    return files


def terminal():
    assert len(Log.instances) == 1
    return Log.instances[0].terminal


def test_interrupt_is_distinct_nonzero_and_never_completion(harness, monkeypatch):
    def interrupt(store):
        raise KeyboardInterrupt

    monkeypatch.setattr(population, "check_population_revocation", interrupt)
    assert runner.main() == 2
    status, code, error = terminal()
    assert (status, code) == ("INTERRUPTED", 2)
    assert isinstance(error, KeyboardInterrupt)
    assert Log.instances[0].gates == 0


def test_revocation_marker_stops_before_database_configuration(harness, tmp_path):
    (tmp_path / "store").mkdir()
    (tmp_path / "store" / "view.revoked").touch()
    assert runner.main() == 1
    status, code, error = terminal()
    assert (status, code) == ("STOPPED", 1)
    assert error is not None
    stages = Log.instances[0].stages
    assert "REFERENCE_LOADING" in stages
    assert "DATABASE_CONFIGURATION" not in stages
    assert Log.instances[0].gates == 0


def test_grant_withdrawn_between_checks_stops_without_progress(harness, tmp_path, monkeypatch):
    calls = []

    def revoke_after_first(store):
        calls.append(store)
        harness[tmp_path / "grant"] = b"withdrawn"

    monkeypatch.setattr(population, "check_population_revocation", revoke_after_first)
    assert runner.main() == 1
    assert terminal()[:2] == ("STOPPED", 1)
    assert len(calls) == 1
    assert "DATABASE_CONFIGURATION" in Log.instances[0].stages


@pytest.mark.parametrize("url", [
    "postgresql+psycopg://u:p@db.example.invalid/d",
    "postgresql+psycopg://u:p@localhost/d?sslmode=disable",
    "postgresql+psycopg://localhost/d",
    "postgresql://u:p@localhost/d",
])
def test_unsafe_database_url_stops_before_any_connection(harness, monkeypatch, url):
    import sqlalchemy as sa

    def forbidden(*args, **kwargs):
        raise AssertionError("engine must not be created")

    monkeypatch.setattr(population, "check_population_revocation", lambda store: None)
    monkeypatch.setattr(sa, "create_engine", forbidden)
    monkeypatch.setenv("SF367_DATABASE_URL", url)
    assert runner.main() == 1
    status, code, error = terminal()
    assert (status, code) == ("STOPPED", 1)
    assert error is not None
    assert "REGISTERED_ANCHOR" not in Log.instances[0].stages


def test_missing_database_url_stops_without_completion(harness, monkeypatch):
    monkeypatch.setattr(population, "check_population_revocation", lambda store: None)
    assert runner.main() == 1
    assert terminal()[:2] == ("STOPPED", 1)


def test_diagnostic_finalisation_failure_is_nonzero_and_reported(harness, monkeypatch, capsys):
    class BrokenFinish(Log):
        def finish(self, status, code, error):
            raise OSError("disk full")

    monkeypatch.setattr(runner, "RunLog", BrokenFinish)
    assert runner.main() == 1
    assert "diagnostic_finalisation_failed" in capsys.readouterr().out


class FakeEngine:
    def __init__(self):
        self.disposed = False

    def connect(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def dispose(self):
        self.disposed = True


@pytest.fixture
def dispatch(harness, monkeypatch):
    """Runner with the database-facing collaborators replaced by recording fakes."""
    import sqlalchemy as sa

    from signalforge.explorer import chart_import
    from signalforge.persistence import research_inventory, research_provenance

    state = {"existing": object(), "calls": [], "publish_error": None}
    engine = FakeEngine()

    def publish(eng, store, sid, **kwargs):
        state["calls"].append(("publish", kwargs["reconcile_only"]))
        if state["publish_error"] is not None:
            raise state["publish_error"]

    def prepare(*args, **kwargs):
        state["calls"].append(("prepare",))

    monkeypatch.setattr(population, "check_population_revocation", lambda store: None)
    monkeypatch.setattr(population, "publish_population", publish)
    monkeypatch.setattr(population, "prepare_authentic_population", prepare)
    monkeypatch.setattr(
        population, "registered_population", lambda *a: (None, state["existing"]),
    )
    monkeypatch.setattr(sa, "create_engine", lambda *a, **k: engine)
    monkeypatch.setattr(chart_import, "admitted_chart", lambda *a: ("study", None, None))
    monkeypatch.setattr(research_inventory, "_load", lambda *a: ([], None, "qual", b"{}"))
    monkeypatch.setattr(
        research_provenance.StudyProvenance, "model_validate_json", lambda raw: object(),
    )
    monkeypatch.setenv("SF367_DATABASE_URL", "postgresql+psycopg://u:p@localhost/d")
    state["engine"] = engine
    return state


def run(mode):
    sys.argv = ["sf367_population", mode]
    return runner.main()


def test_prepare_with_existing_registration_requires_core_pin_and_provenance_validation(
    harness, monkeypatch, tmp_path,
):
    """Valid existing registration passes real core _guard + pin match with no payload reread."""
    state = _prepare_existing_fixture(harness, monkeypatch, tmp_path)
    assert run("prepare") == 0
    assert terminal()[:2] == ("ALREADY_REGISTERED", 0)
    assert state["guard_passed"] >= 2
    assert "PREPARE_REGISTRATION" in Log.instances[0].stages
    assert "REGISTRATION_READBACK" in Log.instances[0].stages
    assert state["engine"].disposed


def test_prepare_with_existing_registration_denies_pin_mismatch(harness, monkeypatch, tmp_path):
    """Stored registration with mismatched pins_sha256 is denied; never ALREADY_REGISTERED."""
    state = _prepare_existing_fixture(harness, monkeypatch, tmp_path, stored_pins_sha="0" * 64)
    assert run("prepare") == 1
    status, code, error = terminal()
    assert (status, code) == ("STOPPED", 1)
    assert error is not None
    assert state["guard_passed"] == 1
    assert state["registered_calls"] == 2
    assert "PREPARE_REGISTRATION" in Log.instances[0].stages
    assert "REGISTRATION_READBACK" not in Log.instances[0].stages
    assert state["engine"].disposed


def test_prepare_with_existing_registration_denies_provenance_mismatch(
    harness, monkeypatch, tmp_path,
):
    """Canonical DB/store authority mismatch in real _guard is denied; never ALREADY_REGISTERED."""
    state = _prepare_existing_fixture(harness, monkeypatch, tmp_path, authority_override="f" * 64)
    assert run("prepare") == 1
    status, code, error = terminal()
    assert (status, code) == ("STOPPED", 1)
    assert error is not None
    assert state["guard_entered"] == 1
    assert state["guard_passed"] == 0
    assert state["registered_calls"] == 1
    assert "PREPARE_REGISTRATION" in Log.instances[0].stages
    assert "REGISTRATION_READBACK" not in Log.instances[0].stages
    assert state["engine"].disposed


def _prepare_existing_fixture(
    harness, monkeypatch, tmp_path, *, stored_pins_sha=None, authority_override=None,
):
    import contextlib
    from types import SimpleNamespace

    import sqlalchemy as sa

    from signalforge.explorer import (
        boundary_source,
        chart_import,
        create_artifact,
        population_cohort,
        population_source,
        representative,
        saved_evidence,
        service,
    )
    from signalforge.explorer.contracts import IS_END, IS_START
    from signalforge.persistence import research_inventory, research_provenance
    from signalforge.research.delta_historical_dataset_acquisition import build_sf088_chunk_plan

    store_dir = tmp_path / "store"
    custody_dir = tmp_path / "custody"
    source_dir = tmp_path / "source"
    cfg_path = tmp_path / "cfg" / "selection.json"
    qual_path = tmp_path / "qual" / "qualification.json"
    diag_path = tmp_path / "diag" / "diagnostic.json"
    evid_path = tmp_path / "evid" / "evidence.json"
    for directory in (
        store_dir, custody_dir, source_dir,
        cfg_path.parent, qual_path.parent, diag_path.parent, evid_path.parent,
    ):
        directory.mkdir(parents=True, exist_ok=True)

    harness[tmp_path / "sf367-source-references.json"] = json.dumps({
        "adoption_control": str(tmp_path / "adoption.json"),
        "retained_config": str(cfg_path),
        "retained_qualification": str(qual_path),
        "frozen_diagnostic_report": str(diag_path),
        "original_evidence_report": str(evid_path),
    }).encode()

    qualification_raw = b'{"qualification":"invented"}'
    qid = artifact.digest(qualification_raw)
    authority_sha = "1" * 64
    lanes = [
        research_provenance.OriginalLane(
            path=path,
            profile=profile,
            run_id=f"{idx:064x}",
            result_sha256="2" * 64,
            oracle_sha256="3" * 64,
            custody_sha256="4" * 64,
        )
        for idx, (path, profile) in enumerate(sorted([
            ("BTC_OHLC_PATH_V1", "ADVERSE_RAW"),
            ("BTC_OHLC_PATH_V1", "REFERENCE_RAW"),
            ("BTC_OLHC_PATH_V1", "ADVERSE_RAW"),
            ("BTC_OLHC_PATH_V1", "REFERENCE_RAW"),
        ]), 1)
    ]
    identity = research_provenance.StudyProvenance(
        qualification_id=qid,
        status_authority_sha256=authority_sha,
        dataset_id="invented-dataset",
        source_content_hash="5" * 64,
        source_diagnostic_id="6" * 64,
        original_audit_sha256="7" * 64,
        matrix_sha256="8" * 64,
        strategy_id="btc_momentum_baseline_v0",
        strategy_version="0.1.0-experimental",
        config_hash="9" * 64,
        engine_calculation_version="engine-v1",
        producer_revision="a" * 40,
        verifier_revision="a" * 40,
        is_start=IS_START.isoformat(),
        is_end=IS_END.isoformat(),
        lanes=lanes,
    )
    sid = identity.study_id()
    raw_identity = identity.canonical().encode()
    rows = ()
    selection = {"selection": "invented"}
    scope = SimpleNamespace(model_dump=lambda by_alias=True: selection, limits=None)
    chunks = tuple(c for c in build_sf088_chunk_plan() if c.start < IS_END and c.end > IS_START)
    manifest_sha = "c" * 64
    provenance_sha = artifact.digest(raw_identity)
    manifest_data = {"first_pass_raw_sha256": {c.index: f"{c.index:064x}" for c in chunks}}
    parents = tuple(
        population_source.Parent(
            f"pass-1/chunk-{c.index:06d}.json",
            boundary_source.BoundaryBinding(
                schema="sf367-boundary-is-source-admission-v1",
                study_identity_sha256=provenance_sha,
                qualification_sha256=qid,
                authority_sha256=authority_sha,
                evidence_manifest_sha256=manifest_sha,
                independent_audit_sha256=identity.original_audit_sha256,
                diagnostic_sha256=identity.source_diagnostic_id,
                parent_raw_sha256=manifest_data["first_pass_raw_sha256"][c.index],
                chunk_identity=c.identity,
                chunk_start=c.start,
                chunk_end=c.end,
                size_policy="OBSERVED_RESOURCE_ONLY",
            ),
        )
        for c in chunks
    )
    expected_pins = population_cohort.PopulationPins(
        schema_id="sf367-population-authentic-pins-v1",
        classification="AUTHENTIC",
        study_id=sid,
        qualification_id=qid,
        authority_sha256=authority_sha,
        selection_sha256=artifact.digest(artifact.encoded(selection)),
        inventory_sha256=research_inventory._digest(rows),
        parent_bindings_sha256=population_source.parent_set_pin(parents),
        anchor_case="x",
        source_key=population.source_key_for_authentic(identity),
        study_provenance_sha256=provenance_sha,
        manifest_sha256=manifest_sha,
        lanes=tuple(identity.lanes),
    )
    actual_stored_sha = (
        stored_pins_sha
        if stored_pins_sha is not None
        else artifact.digest(artifact.encoded(
            population_cohort.population_pins_payload(expected_pins)
        ))
    )
    existing_manifest = SimpleNamespace(pins_sha256=actual_stored_sha)
    engine = FakeEngine()
    state = {"engine": engine, "guard_entered": 0, "guard_passed": 0, "registered_calls": 0}
    real_guard = population._guard

    def tracked_guard(*args, **kwargs):
        state["guard_entered"] += 1
        result = real_guard(*args, **kwargs)
        state["guard_passed"] += 1
        return result

    def tracked_registered(*args, **kwargs):
        state["registered_calls"] += 1
        return (None, existing_manifest)

    @contextlib.contextmanager
    def shared_pytest_resources(meter):
        # Actual single-thread trusted_local_resources guard is verified in an
        # isolated subprocess in test_sf367_population_log.py; avoid coupling
        # this unit test to background threads left by other tests in pytest.
        yield lambda: None

    def forbid_reread(*args, **kwargs):
        raise AssertionError("existing valid/invalid prepare must not reread original payloads")

    monkeypatch.setattr(boundary_source, "trusted_local_resources", shared_pytest_resources)
    monkeypatch.setattr(sa, "create_engine", lambda *a, **k: engine)
    monkeypatch.setattr(chart_import, "admitted_chart", lambda *a: (sid, None, None))
    monkeypatch.setattr(
        chart_import, "registered_receipt",
        lambda *a: (None, SimpleNamespace(provenance={"selection": selection}), None),
    )
    monkeypatch.setattr(
        create_artifact, "retained_selection",
        lambda *a: (scope, custody_dir, source_dir, qualification_raw),
    )
    monkeypatch.setattr(saved_evidence, "check_anchors", lambda *a: None)
    monkeypatch.setattr(
        representative, "_metadata",
        lambda path, meter: manifest_data if path == evid_path else {},
    )
    monkeypatch.setattr(representative, "manifest_pin", lambda *a: (manifest_sha, None, None))
    monkeypatch.setattr(research_inventory, "_load", lambda *a: (rows, None, qid, raw_identity))
    monkeypatch.setattr(population, "_load", lambda *a: (rows, None, qid, raw_identity))
    monkeypatch.setattr(population, "_guard", tracked_guard)
    monkeypatch.setattr(population, "current_qualification", lambda *a: None)
    monkeypatch.setattr(
        population, "authority_identity",
        lambda *a: authority_override if authority_override is not None else authority_sha,
    )
    monkeypatch.setattr(population, "reconcile_inventory", lambda *a: sid)
    monkeypatch.setattr(population, "require_current_qualification", lambda *a: None)
    monkeypatch.setattr(population, "check_population_revocation", lambda *a: None)
    monkeypatch.setattr(population, "registered_population", tracked_registered)
    monkeypatch.setattr(population, "_verify_original_parent_manifest", forbid_reread)
    monkeypatch.setattr(service, "_saved_cohort_reader", forbid_reread)
    monkeypatch.setenv("SF367_DATABASE_URL", "postgresql+psycopg://u:p@localhost/d")
    return state


@pytest.mark.parametrize("mode", ["publish", "reconcile"])
def test_publish_and_reconcile_require_registration(dispatch, mode):
    dispatch["existing"] = None
    assert run(mode) == 1
    status, code, error = terminal()
    assert (status, code) == ("STOPPED", 1)
    assert error is not None
    assert dispatch["calls"] == []
    assert dispatch["engine"].disposed


@pytest.mark.parametrize("mode,reconcile_only,status", [
    ("publish", False, "PUBLICATION_COMPLETED"),
    ("reconcile", True, "RECONCILED"),
])
def test_publish_and_reconcile_dispatch(dispatch, mode, reconcile_only, status):
    assert run(mode) == 0
    assert terminal()[:2] == (status, 0)
    assert dispatch["calls"] == [("publish", reconcile_only)]
    assert dispatch["engine"].disposed


@pytest.mark.parametrize("mode", ["publish", "reconcile"])
def test_interrupted_publication_is_not_completion(dispatch, mode):
    dispatch["publish_error"] = KeyboardInterrupt()
    assert run(mode) == 2
    status, code, error = terminal()
    assert (status, code) == ("INTERRUPTED", 2)
    assert isinstance(error, KeyboardInterrupt)
    assert dispatch["engine"].disposed


def test_uncertain_commit_recovery_required_reports_stopped(dispatch):
    """Interrupt translated into PopulationRecoveryRequired stops nonzero without completion."""
    dispatch["publish_error"] = population.PopulationRecoveryRequired("COMMITTING")
    assert run("publish") == 1
    status, code, error = terminal()
    assert (status, code) == ("STOPPED", 1)
    assert isinstance(error, population.PopulationRecoveryRequired)
    assert dispatch["engine"].disposed


def test_operational_interrupted_in_prepare_reports_interrupted(harness, monkeypatch, tmp_path):
    """Ctrl+C translated by trusted_local_resources to OperationalFailure(INTERRUPTED) exits 2."""
    from signalforge.explorer.diagnostics import Category, OperationalFailure

    state = _prepare_existing_fixture(harness, monkeypatch, tmp_path)

    def interrupt_prepare(*args, **kwargs):
        raise OperationalFailure(Category.INTERRUPTED)

    monkeypatch.setattr(population, "prepare_authentic_population", interrupt_prepare)
    assert run("prepare") == 2
    status, code, error = terminal()
    assert (status, code) == ("INTERRUPTED", 2)
    assert isinstance(error, OperationalFailure)
    assert error.category == Category.INTERRUPTED
    assert state["engine"].disposed


def test_non_interrupt_operational_failure_in_prepare_reports_stopped(
    harness, monkeypatch, tmp_path,
):
    """Non-interrupt OperationalFailure (e.g., RESOURCE_EXHAUSTED) still reports STOPPED/1."""
    from signalforge.explorer.diagnostics import Category, OperationalFailure

    state = _prepare_existing_fixture(harness, monkeypatch, tmp_path)

    def fail_prepare(*args, **kwargs):
        raise OperationalFailure(Category.RESOURCE_EXHAUSTED)

    monkeypatch.setattr(population, "prepare_authentic_population", fail_prepare)
    assert run("prepare") == 1
    status, code, error = terminal()
    assert (status, code) == ("STOPPED", 1)
    assert isinstance(error, OperationalFailure)
    assert error.category == Category.RESOURCE_EXHAUSTED
    assert state["engine"].disposed
