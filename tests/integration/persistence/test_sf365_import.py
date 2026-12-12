"""Exercise the actual SF-365 operator entry with genuinely generated fictional evidence."""

import io
import os
import resource
import shutil
import signal
from pathlib import Path
from typing import Literal

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import make_url

from scripts import sf365_inventory
from signalforge.explorer import inspection_scope, inventory_import, inventory_projection
from signalforge.explorer.artifact import ArtifactStore, digest, encoded, write_new
from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.create_artifact import create_artifact
from signalforge.explorer.diagnostics import StartupDiagnostics
from signalforge.explorer.inspection_scope import InspectionSelection
from signalforge.explorer.inventory_import import read_admitted_inventory
from signalforge.explorer.local_logs import LocalLogs
from signalforge.explorer.scope import utc
from signalforge.persistence import research_inventory, research_provenance
from signalforge.persistence.research_models import decisions, outcomes, qualifications, studies


@pytest.mark.parametrize("commit_fault", ["postcommit", "ack_lost", "not_committed"])
def test_sf365_actual_entry_committed_journey(tmp_path, monkeypatch, capsys, commit_fault):
    url = os.environ.get("DATABASE_URL")
    if url is None:
        pytest.skip("DATABASE_URL required for PostgreSQL integration")
    parsed = make_url(url)
    assert parsed.database == "signalforge_test"
    assert parsed.host in ("localhost", "127.0.0.1")
    assert os.environ.get("SIGNALFORGE_DESTRUCTIVE_MIGRATION_TESTS") == "1"
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    with engine.connect() as reader:
        assert reader.execute(sa.text("SELECT current_database(), current_user")).one() == (
            "signalforge_test", "signalforge",
        )
        assert reader.scalar(sa.text(
            "SELECT description FROM pg_shdescription WHERE objoid = "
            "(SELECT oid FROM pg_database WHERE datname = current_database()) "
            "AND classoid = 'pg_database'::regclass"
        )) == "signalforge:disposable-migration-tests:v1"
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "unit/explorer"))
    from test_saved_admission import generated_service

    service, custody, first = generated_service(tmp_path / "inputs", monkeypatch)
    try:
        scope = service._authority.scope
        for module in (inspection_scope, inventory_projection, research_inventory,
                       research_provenance):
            monkeypatch.setattr(module, "IS_START", utc(scope.is_start))
            monkeypatch.setattr(module, "IS_END", utc(scope.is_end))
        # The genuine synthetic runner requires a synthetic-prefixed diagnostic
        # identity, whereas authentic provenance requires a SHA-256 identity.
        # Preserve the actual fictional source ID and substitute just its field
        # contract in this test; all other provenance validation stays real.
        assert scope.source_binding.diagnostic_id == "synthetic-sf258"

        class FictionalProvenance(research_provenance.StudyProvenance):
            source_diagnostic_id: Literal["synthetic-sf258"]

        monkeypatch.setattr(research_provenance, "StudyProvenance", FictionalProvenance)
        monkeypatch.setattr(inventory_import, "StudyProvenance", FictionalProvenance)
        qualification = encoded({
            "schema": "sf335-private-preparation-record-v1", "four_lane_structure": "PASS",
            "candle_window": "PASS", "custody_anchors_matched": 16, "execution_valid": False,
            "strict_unknown_not_pass": True, "oos": "SEALED",
            "selected_decision_end": scope.selected_decision_end,
            "context_start": scope.context_start, "context_end": scope.context_end,
            "sets": [s.model_dump() for s in scope.sets],
            "candle_chunks": [c.model_dump() for c in scope.candle_binding.chunks],
            "disclosure": scope.disclosure.model_dump(),
            "source_binding": scope.source_binding.model_dump(),
            "original_audit_linkage": "Synthetic retained independent acceptance",
        })
        qid = digest(qualification)
        audit = scope.candle_binding.audit_binding.model_copy(update={
            "qualification_record_sha256": qid,
        })
        scope = scope.model_copy(update={"candle_binding": scope.candle_binding.model_copy(
            update={"audit_binding": audit},
        )})
        selection = InspectionSelection.from_retained_scope(scope)
        config = service._authority.config
        config_path = Path(config.control_root) / "config.json"
        qualification_path = Path(config.control_root) / "qualification.json"
        write_new(qualification_path, qualification)
        # The generated fixture uses shortened dates and invented trust pins.
        # Substitute only the retained-scope parsing edge: qualification bytes
        # still go through the real verifier in prepare_inventory.
        monkeypatch.setattr(sf365_inventory, "retained_selection", lambda c, q: (
            selection, custody, Path(config.candle_source_root), q.read_bytes(),
        ) if c == config_path and q == qualification_path else pytest.fail("wrong inputs"))
        store = ArtifactStore(tmp_path / "store", create=True)
        logs = LocalLogs(store.root / "logs")
        diag = StartupDiagnostics(io.StringIO())
        diag.open(logs.directory)
        try:
            create_artifact(selection, custody, Path(config.candle_source_root),
                            qualification, store, "case", "e" * 40, diag, logs)
        finally:
            diag.close()
            logs.close()
        monkeypatch.setenv("SF365_DATABASE_URL", url)
        args = ["--store", str(store.root), "--case", "case",
                "--retained-config", str(config_path), "--qualification",
                str(qualification_path), "--confirm-local-readiness"]
        # The command is normally a dedicated process. Preserve pytest's
        # own process resource ceilings and signal handlers around main().
        def run(arguments=None):
            ceilings = {kind: resource.getrlimit(kind) for kind in (
                resource.RLIMIT_CORE, resource.RLIMIT_AS, resource.RLIMIT_CPU,
            )}
            handlers = {sig: signal.getsignal(sig) for sig in (signal.SIGALRM, signal.SIGXCPU)}
            # Core hard limit is irreversible in a non-root test worker.
            original = resource.setrlimit
            def set_limit(kind, value):
                if kind == resource.RLIMIT_CORE:
                    original(kind, (0, ceilings[kind][1]))
                else:
                    original(kind, value)
            with monkeypatch.context() as patch:
                patch.setattr(resource, "setrlimit", set_limit)
                try:
                    return sf365_inventory.main(args if arguments is None else arguments)
                finally:
                    for kind, value in ceilings.items():
                        original(kind, value)
                    for sig, handler in handlers.items():
                        signal.signal(sig, handler)

        def registered_ids(conn):
            return conn.scalars(sa.select(studies.c.study_id).where(
                studies.c.qualification_id == qid,
            )).all()

        with engine.connect() as reader:
            assert not registered_ids(reader)
            assert reader.scalar(sa.select(qualifications.c.valid).where(
                qualifications.c.qualification_id == qid,
            )) is None
        try:
            # Fail only the postcommit read; all earlier verification and the
            # real transaction complete. Preserve the publication for recovery.
            actual_read = sf365_inventory.read_admitted_inventory

            def fail_after_commit(connection, *read_args):
                if not connection.in_transaction():
                    raise AdapterUnavailable()
                return actual_read(connection, *read_args)

            if commit_fault == "postcommit":
                with monkeypatch.context() as fault:
                    fault.setattr(sf365_inventory, "read_admitted_inventory", fail_after_commit)
                    result = run()
                assert result == 2
                assert "SF365_COMMITTED_UNVERIFIED" in capsys.readouterr().out
            else:
                # Intercept the actual dialect COMMIT for only the importer's
                # engine. Model a lost acknowledgement after real DBAPI commit,
                # or a connection failure before DBAPI commit. No mocked rows.
                create_engine = sa.create_engine
                commits = []

                def engine_with_commit_fault(*args, **kwargs):
                    importer_engine = create_engine(*args, **kwargs)
                    real_commit = importer_engine.dialect.do_commit

                    def fail_commit(dbapi_connection):
                        commits.append(True)
                        if commit_fault == "ack_lost":
                            real_commit(dbapi_connection)
                        else:
                            importer_engine.dialect.do_rollback(dbapi_connection)
                        raise RuntimeError("fictional commit acknowledgement unavailable")

                    importer_engine.dialect.do_commit = fail_commit
                    return importer_engine

                with monkeypatch.context() as fault:
                    fault.setattr(sa, "create_engine", engine_with_commit_fault)
                    result = run()
                assert commits == [True]
                assert result == 2
                output = capsys.readouterr().out
                assert "SF365_COMMIT_UNCERTAIN" in output
                assert "SF365_COMMITTED_UNVERIFIED" not in output
                assert "SF365_PUBLISHED" not in output
                assert "ROLLBACK" not in output
            recovery_args = ["--store", str(store.root), "--case", "case",
                             "--confirm-local-readiness", "--reconcile"]
            with engine.connect() as reader:
                ids = registered_ids(reader)
                if commit_fault == "not_committed":
                    assert ids == []
                    assert reader.scalar(sa.select(qualifications.c.valid).where(
                        qualifications.c.qualification_id == qid,
                    )) is None
                else:
                    assert len(ids) == 1
                    assert read_admitted_inventory(reader, ids[0], store, "case")[
                        "unique_actionable"
                    ] == 1
            with monkeypatch.context() as fault:
                def no_originals(*args, **kwargs):
                    pytest.fail("reconciliation reopened original evidence")
                fault.setattr(sf365_inventory, "retained_selection", no_originals)
                fault.setattr(inventory_import, "prepare_inventory", no_originals)
                fault.setattr(inventory_import, "ApprovedReader", no_originals)
                assert run(recovery_args) == (1 if commit_fault == "not_committed" else 0)
            output = capsys.readouterr().out
            if commit_fault == "not_committed":
                assert "SF365_UNAVAILABLE" in output
                assert "SF365_RECONCILED" not in output
                assert "ROLLBACK" not in output
                with engine.connect() as reader:
                    assert not registered_ids(reader)
                # Explicit retry only after the independent absence proof above.
                assert run() == 0
                assert "SF365_PUBLISHED" in capsys.readouterr().out
            else:
                assert "SF365_RECONCILED" in output
            result = run()
            assert result == 0, "\n".join(
                item.read_text() for item in sorted((store.root / "logs").glob(
                    "session-*/operations.jsonl",
                ))
            )
            assert "SF365_ALREADY_PUBLISHED" in capsys.readouterr().out
            with engine.connect() as reader:
                sid, = registered_ids(reader)
                before = read_admitted_inventory(reader, sid, store, "case")
                assert before["unique_actionable"] == 1
                assert len(before["scenarios"]) == 4
                raw = reader.scalar(sa.select(studies.c.provenance).where(
                    studies.c.study_id == sid,
                ))
                assert raw is not None
                identity = research_provenance.StudyProvenance.model_validate_json(raw)
                assert identity.qualification_id == qid
                assert len({lane.run_id for lane in identity.lanes}) == 4
                assert identity.study_id() == sid
                assert reader.scalar(sa.select(sa.func.count()).select_from(outcomes).where(
                    outcomes.c.study_id == sid,
                )) == 4
            assert run() == 0
            assert "SF365_ALREADY_PUBLISHED" in capsys.readouterr().out
            with engine.connect() as reader:
                assert registered_ids(reader) == [sid]
                assert read_admitted_inventory(reader, sid, store, "case") == before
            # Corrupt an original pin; admission fails, but ordinary DB reads
            # remain independent of original custody until explicit invalidation.
            (custody / first.records.verification_consumed.relative_path).write_bytes(b"bad")
            assert run() == 1
            assert "SF365_UNAVAILABLE" in capsys.readouterr().out
            with engine.connect() as reader:
                assert read_admitted_inventory(reader, sid, store, "case") == before
            backup = tmp_path / "stale-store"
            shutil.copytree(store.root, backup)
            stale = ArtifactStore(backup)
            with engine.connect() as reader:
                with pytest.raises(AdapterUnavailable):
                    read_admitted_inventory(reader, sid, stale, "case")
            # File-first invalidation remains effective before DB reconciliation.
            store.set_status("case", permission="ACTIVE", qualification="INVALID")
            assert run() == 1
            with engine.connect() as reader:
                with pytest.raises(AdapterUnavailable):
                    read_admitted_inventory(reader, sid, stale, "case")
            invalidate_args = ["--store", str(store.root), "--case", "case",
                               "--confirm-local-readiness", "--invalidate"]
            assert run(invalidate_args) == 0
            with engine.connect() as reader:
                assert reader.scalar(sa.select(qualifications.c.valid).where(
                    qualifications.c.qualification_id == qid,
                )) is False
            with engine.connect() as reader:
                with pytest.raises(AdapterUnavailable):
                    read_admitted_inventory(reader, sid, store, "case")
        finally:
            with engine.begin() as cleanup:
                for sid in registered_ids(cleanup):
                    for table in (outcomes, decisions, studies):
                        cleanup.execute(table.delete().where(table.c.study_id == sid))
                cleanup.execute(qualifications.delete().where(
                    qualifications.c.qualification_id == qid,
                ))
    finally:
        service.close()
        engine.dispose()
