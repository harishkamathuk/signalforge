"""Runner preflight regression using invented metadata; no private evidence."""

import sys

import pytest

from scripts import sf367_population as runner
from signalforge.explorer import artifact


@pytest.mark.parametrize("dirty,grant", [
    (True, None),
    (False, b"wrong revision"),
])
def test_runner_denies_before_reference_loading(monkeypatch, tmp_path, dirty, grant):
    revision = "a" * 40
    events = []
    reads = []

    class Log:
        def __init__(self, mode, actual_revision):
            assert mode == "prepare"
            assert actual_revision == revision

        def stage(self, stage):
            events.append(stage)

        def finish(self, status, code, error):
            assert status == "STOPPED"
            assert code == 1
            assert error is not None
            events.append("STOPPED")

    def git(*args):
        return revision if args == ("rev-parse", "HEAD") else ("dirty" if dirty else "")

    def read(path, maximum):
        reads.append(path)
        assert path == tmp_path / "grant"
        assert maximum == 4096
        return grant

    monkeypatch.setattr(runner, "RunLog", Log)
    monkeypatch.setattr(runner, "git", git)
    monkeypatch.setattr(runner, "GRANT", tmp_path / "grant")
    monkeypatch.setattr(artifact, "read_private", read)
    monkeypatch.setattr(sys, "argv", ["sf367_population", "prepare"])
    assert runner.main() == 1
    assert "REFERENCE_LOADING" not in events
    assert events[-1] == "STOPPED"
    assert reads == ([] if dirty else [tmp_path / "grant"])
