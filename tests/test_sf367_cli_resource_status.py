"""Fictional-only SF367 CLI operational categories; no real DB or original data."""

import sys
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from scripts import sf367_chart
from signalforge.explorer import representative
from signalforge.explorer.diagnostics import Category, OperationalFailure


@pytest.mark.parametrize(
    ("category", "expected"),
    [
        (Category.RESOURCE_EXHAUSTED, "SF367_RESOURCE_EXHAUSTED"),
        (Category.INTERRUPTED, "SF367_INTERRUPTED"),
        (Category.EVIDENCE_VALIDATION, "SF367_UNAVAILABLE"),
    ],
)
def test_fictional_precommit_operational_failure_is_classified(
    tmp_path, monkeypatch, capsys, category, expected,
):
    """No source path, source values or raw exception enters CLI status."""
    class Engine:
        def begin(self):
            return nullcontext(object())

        def dispose(self):
            pass

    monkeypatch.setattr(sys, "argv", [
        "sf367_chart", "--store", str(tmp_path), "--case", "fictional",
        "--confirm-local-readiness", "--representative", "--prepare-representative",
        "--retained-config", str(tmp_path / "config"),
        "--qualification", str(tmp_path / "qualification"),
        "--diagnostic-report", str(tmp_path / "diagnostic"),
        "--evidence-report", str(tmp_path / "evidence"),
        "--decision", "fictional", "--context-start", "fictional",
        "--context-end", "fictional",
    ])
    monkeypatch.setenv(
        "SF367_DATABASE_URL", "postgresql+psycopg://fictional@localhost/fictional",
    )
    monkeypatch.setattr(sf367_chart, "ArtifactStore",
                        lambda _: SimpleNamespace(root=tmp_path))
    monkeypatch.setattr(sf367_chart, "publication_lock",
                        lambda _: nullcontext())
    monkeypatch.setattr(sf367_chart.sa, "create_engine", lambda *a, **k: Engine())
    monkeypatch.setattr(sf367_chart.subprocess, "run", lambda *a, **k:
                        SimpleNamespace(stdout="0" * 40))

    def fail(*args, **kwargs):
        raise OperationalFailure(category)

    monkeypatch.setattr(representative, "create_representative", fail)
    assert sf367_chart.main() == 1
    assert capsys.readouterr().out.strip() == expected


def test_commit_uncertainty_never_reclassified_as_precommit_resource_error(
    tmp_path, monkeypatch, capsys,
):
    """The existing uncertain-commit recovery rule has precedence."""
    class Connection:
        pass

    class Engine:
        def begin(self):
            class Transaction:
                def __enter__(self):
                    return Connection()

                def __exit__(self, *args):
                    raise OperationalFailure(Category.RESOURCE_EXHAUSTED)

            return Transaction()

        def dispose(self):
            pass

    monkeypatch.setattr(sys, "argv", [
        "sf367_chart", "--store", str(tmp_path), "--case", "fictional",
        "--confirm-local-readiness",
    ])
    monkeypatch.setenv(
        "SF367_DATABASE_URL", "postgresql+psycopg://fictional@localhost/fictional",
    )
    monkeypatch.setattr(sf367_chart, "ArtifactStore",
                        lambda _: SimpleNamespace(root=tmp_path))
    monkeypatch.setattr(sf367_chart, "publication_lock",
                        lambda _: nullcontext())
    monkeypatch.setattr(sf367_chart.sa, "create_engine", lambda *a, **k: Engine())
    monkeypatch.setattr(sf367_chart, "admitted_chart",
                        lambda *a, **k: ("study", "decision", True))
    assert sf367_chart.main() == 2
    assert capsys.readouterr().out.strip().startswith("SF367_COMMIT_UNCERTAIN")
