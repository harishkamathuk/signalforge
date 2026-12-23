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


def test_prepare_with_existing_registration_does_not_prepare(dispatch):
    assert run("prepare") == 0
    assert terminal()[:2] == ("ALREADY_REGISTERED", 0)
    assert dispatch["calls"] == []
    assert dispatch["engine"].disposed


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
