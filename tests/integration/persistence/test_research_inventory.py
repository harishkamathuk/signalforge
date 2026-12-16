"""PostgreSQL B1 proof using disposable fictional data and isolated transactions."""

import os
from datetime import UTC, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import make_url

from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable
from signalforge.explorer.inventory_projection import project_inventory
from signalforge.explorer.scope import LANES
from signalforge.persistence.research_inventory import (
    _load,
    _publish_projection,
    import_fictional_projection,
    invalidate_qualification,
    read_inventory,
)
from signalforge.persistence.research_models import decisions, outcomes, qualifications, studies
from signalforge.persistence.research_provenance import StudyProvenance
from signalforge.research.sf308_science_v2 import cross_lane_decision_causes


@pytest.fixture
def connection():
    url = os.environ.get("DATABASE_URL")
    if url is None:
        pytest.skip("DATABASE_URL required for PostgreSQL integration")
    parsed = make_url(url)
    assert parsed.database == "signalforge_test"
    assert parsed.host in ("localhost", "127.0.0.1")
    engine = sa.create_engine(url)
    try:
        with engine.connect() as conn:
            tx = conn.begin()
            try:
                assert conn.scalar(sa.text("SELECT current_database()")) == "signalforge_test"
                yield conn
            finally:
                tx.rollback()
    finally:
        engine.dispose()


def _projection():
    keys = [(IS_START + timedelta(minutes=5)).isoformat(), IS_END.isoformat()]
    return tuple(sorted(
        (key, path, profile,
         "CENSORED" if key == keys[1] else
         "TARGET" if profile == "REFERENCE_RAW" else "STOP")
        for key in keys for path, profile in LANES
    ))


def test_import_counts_idempotency_and_invalidation(connection):
    rows = _projection()
    assert import_fictional_projection(connection, "a" * 64, "b" * 64, rows)
    assert not import_fictional_projection(connection, "a" * 64, "b" * 64, rows)
    result = read_inventory(connection, "a" * 64)
    assert result["unique_actionable"] == 2
    assert result["exact_split_decisions"] == 1
    assert result["lifecycle_candidates_not_chart_qualified"] == 1
    for scenario in result["scenarios"]:
        assert scenario["created"] == 2
        assert scenario["completed_modeled"] == 1
        assert scenario["censored"] == 1
        assert scenario["target"] == int(scenario["profile"] == "REFERENCE_RAW")
    assert import_fictional_projection(connection, "c" * 64, "b" * 64, ())
    assert read_inventory(connection, "c" * 64)["unique_actionable"] == 0
    invalidate_qualification(connection, "b" * 64)
    for study in ("a" * 64, "c" * 64):
        with pytest.raises(AdapterUnavailable):
            read_inventory(connection, study)
    with pytest.raises(AdapterUnavailable):
        import_fictional_projection(connection, "a" * 64, "b" * 64, rows)


def test_conflicting_import_and_invalid_projection_leave_no_partial_study(connection):
    rows = _projection()
    assert import_fictional_projection(connection, "a" * 64, "b" * 64, rows)
    with pytest.raises(AdapterUnavailable):
        import_fictional_projection(connection, "a" * 64, "c" * 64, rows)
    with pytest.raises(AdapterUnavailable):
        import_fictional_projection(connection, "d" * 64, "b" * 64, rows[:-1])
    assert connection.scalar(sa.select(sa.func.count()).select_from(studies).where(
        studies.c.study_id == "d" * 64,
    )) == 0
    assert read_inventory(connection, "a" * 64)["unique_actionable"] == 2


def test_corrupt_projection_is_denied(connection):
    assert import_fictional_projection(connection, "a" * 64, "b" * 64, _projection())
    connection.execute(outcomes.delete().where(
        outcomes.c.study_id == "a" * 64, outcomes.c.profile == "REFERENCE_RAW",
    ))
    with pytest.raises(AdapterUnavailable):
        read_inventory(connection, "a" * 64)


def test_outer_rollback_removes_completed_import(connection):
    with connection.begin_nested() as staged:
        assert import_fictional_projection(connection, "a" * 64, "b" * 64, _projection())
        staged.rollback()
    with pytest.raises(AdapterUnavailable):
        read_inventory(connection, "a" * 64)


def test_projection_to_database_end_to_end(connection):
    # Exercise the actual projection -> transactional import -> inventory path.
    # Two valid continuations agree on all admitted IS facts but differ in
    # their eventual OOS terminal economics and reason.
    a = IS_START + timedelta(minutes=5)
    b = a + timedelta(minutes=5)
    c = IS_END - timedelta(minutes=5)
    oracle = {key.isoformat() for key in (a, b, c)}
    lanes = {}
    for lane in LANES:
        lanes[lane] = {
            "outcomes": [
                {
                    "opportunity_id": "first", "signal_interval_end": a.isoformat(),
                    "state": "CLOSED", "reason": "STOP",
                    "terminal_event_bucket": (b + timedelta(minutes=1)).isoformat(),
                    "entry_bucket": a.isoformat(),
                    "exit_bucket": (b + timedelta(minutes=1)).isoformat(),
                },
                {
                    "opportunity_id": "last", "signal_interval_end": c.isoformat(),
                    "state": "CLOSED", "reason": "TARGET",
                    "terminal_event_bucket": (IS_END + timedelta(minutes=1)).isoformat(),
                    "entry_bucket": c.isoformat(),
                    "exit_bucket": (IS_END + timedelta(minutes=1)).isoformat(),
                    "r": "999.123",
                },
            ],
            "blocked_decisions": [{
                "interval_start": a.isoformat(), "interval_end": b.isoformat(),
                "blocking_opportunity_id": "first", "blocking_state": "OPEN",
            }],
        }
    rows = project_inventory(lanes, oracle)
    assert import_fictional_projection(connection, "a" * 64, "b" * 64, rows)
    before = read_inventory(connection, "a" * 64)
    for saved in lanes.values():
        saved["outcomes"][1].update(
            reason="STOP", r="-99.123",
            terminal_event_bucket=(IS_END + timedelta(minutes=2)).isoformat(),
            exit_bucket=(IS_END + timedelta(minutes=2)).isoformat(),
        )
    alternative = project_inventory(lanes, oracle)
    assert alternative == rows
    assert not import_fictional_projection(connection, "a" * 64, "b" * 64, alternative)
    assert read_inventory(connection, "a" * 64) == before
    assert before["unique_actionable"] == 3
    assert before["lifecycle_candidates_not_chart_qualified"] == 2
    for scenario in before["scenarios"]:
        assert scenario["blocked"] == 1
        assert scenario["stop"] == 1
        assert scenario["censored"] == 1
        assert scenario["target"] == 0


def test_mid_import_database_failure_rolls_back_savepoint(connection):
    # Fail the outcomes insertion after qualification/study/decision writes.
    def fail_outcomes(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO research_outcomes"):
            raise RuntimeError("fictional interruption")

    sa.event.listen(connection, "before_cursor_execute", fail_outcomes)
    try:
        with pytest.raises(RuntimeError, match="fictional interruption"):
            import_fictional_projection(connection, "a" * 64, "b" * 64, _projection())
    finally:
        sa.event.remove(connection, "before_cursor_execute", fail_outcomes)
    assert connection.scalar(sa.select(sa.func.count()).select_from(studies).where(
        studies.c.study_id == "a" * 64,
    )) == 0
    assert import_fictional_projection(connection, "a" * 64, "b" * 64, _projection())


def test_database_rejects_oos_and_duplicate_membership(connection):
    from sqlalchemy.exc import IntegrityError

    assert import_fictional_projection(connection, "a" * 64, "b" * 64, _projection())
    path, profile = sorted(LANES)[0]
    row = {
        "study_id": "a" * 64, "decision_end": IS_END,
        "path": path, "profile": profile, "category": "CENSORED",
    }
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(outcomes.insert(), row)
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(outcomes.update().where(
            outcomes.c.study_id == "a" * 64, outcomes.c.decision_end == IS_END,
        ).values(category="TARGET"))
    assert read_inventory(connection, "a" * 64)["unique_actionable"] == 2


def test_sf364_committed_publication_journey():
    url = os.environ.get("DATABASE_URL")
    if url is None:
        pytest.skip("DATABASE_URL required for PostgreSQL integration")
    parsed = make_url(url)
    assert parsed.database == "signalforge_test"
    assert parsed.host in ("localhost", "127.0.0.1")
    assert os.environ.get("SIGNALFORGE_DESTRUCTIVE_MIGRATION_TESTS") == "1"
    # Use fresh physical sessions, not just separate pooled Connection wrappers.
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    study_id, qual_id = "1" * 64, "2" * 64
    failed_id, failed_qual = "3" * 64, "4" * 64
    conflict_qual = "5" * 64

    def residue(conn, sid, qid):
        return tuple(conn.scalar(sa.select(sa.func.count()).select_from(table).where(
            column == value,
        )) for table, column, value in (
            (qualifications, qualifications.c.qualification_id, qid),
            (studies, studies.c.study_id, sid),
            (decisions, decisions.c.study_id, sid),
            (outcomes, outcomes.c.study_id, sid),
        ))

    a = IS_START + timedelta(minutes=5)
    b = a + timedelta(minutes=5)
    oracle = {a.isoformat(), b.isoformat()}
    lanes = {}
    for path, profile in LANES:
        # In reference lanes the first opportunity closes before b; adverse
        # lanes retain an open opportunity at b and must block that decision.
        reference = profile == "REFERENCE_RAW"
        terminal = a + timedelta(minutes=2) if reference else b + timedelta(minutes=2)
        first = {
            "opportunity_id": "first", "signal_interval_end": a.isoformat(),
            "state": "CLOSED", "reason": "TARGET" if reference else "STOP",
            "terminal_event_bucket": terminal.isoformat(),
            "entry_bucket": a.isoformat(), "exit_bucket": terminal.isoformat(),
        }
        saved = {"outcomes": [first], "blocked_decisions": []}
        if reference:
            saved["outcomes"].append({
                "opportunity_id": "second", "signal_interval_end": b.isoformat(),
                "state": "EXPIRED", "reason": "VALIDITY_WINDOW_END",
                "terminal_event_bucket": (b + timedelta(minutes=5)).isoformat(),
                "entry_bucket": None, "exit_bucket": None,
            })
        else:
            saved["blocked_decisions"].append({
                "interval_start": a.isoformat(), "interval_end": b.isoformat(),
                "blocking_opportunity_id": "first", "blocking_state": "OPEN",
            })
        lanes[path, profile] = saved
    ledger = cross_lane_decision_causes(lanes, oracle, is_start=IS_START, oos_start=IS_END)
    for lane in LANES:
        assert ledger[a.isoformat()][lane] == ("CREATED", "first")
        assert ledger[b.isoformat()][lane] == (
            ("CREATED", "second") if lane[1] == "REFERENCE_RAW" else ("BLOCKED", "first")
        )
    rows = project_inventory(lanes, oracle)
    try:
        # Require the same database-owned disposable marker as migration tests.
        with engine.connect() as reader:
            assert reader.execute(sa.text("SELECT current_database(), current_user")).one() == (
                "signalforge_test", "signalforge",
            )
            assert reader.scalar(sa.text(
                "SELECT description FROM pg_shdescription WHERE objoid = "
                "(SELECT oid FROM pg_database WHERE datname = current_database()) "
                "AND classoid = 'pg_database'::regclass"
            )) == "signalforge:disposable-migration-tests:v1"
            assert residue(reader, study_id, qual_id) == (0, 0, 0, 0)
            assert residue(reader, failed_id, failed_qual) == (0, 0, 0, 0)
            assert reader.scalar(sa.select(sa.func.count()).select_from(qualifications).where(
                qualifications.c.qualification_id == conflict_qual,
            )) == 0
        try:
            with engine.begin() as publisher:
                assert import_fictional_projection(publisher, study_id, qual_id, rows)
                with engine.connect() as reader:
                    assert residue(reader, study_id, qual_id) == (0, 0, 0, 0)
                    with pytest.raises(AdapterUnavailable):
                        read_inventory(reader, study_id)
            with engine.connect() as reader:
                before = read_inventory(reader, study_id)
                assert residue(reader, study_id, qual_id) == (1, 1, 2, 8)
                assert before["unique_actionable"] == 2
                assert before["lifecycle_candidates_not_chart_qualified"] == 2
                for scenario in before["scenarios"]:
                    reference = scenario["profile"] == "REFERENCE_RAW"
                    assert scenario["actionable"] == 2
                    assert scenario["created"] == (2 if reference else 1)
                    assert scenario["blocked"] == (0 if reference else 1)
                    assert scenario["target"] == int(reference)
                    assert scenario["stop"] == int(not reference)
                    assert scenario["expired"] == int(reference)
                    assert scenario["completed_modeled"] == 1
                    assert scenario["censored"] == scenario["unsupported"] == 0
                persisted = reader.execute(sa.select(
                    outcomes.c.decision_end, outcomes.c.path, outcomes.c.profile,
                    outcomes.c.category,
                ).where(outcomes.c.study_id == study_id)).all()
                assert tuple(sorted(
                    (end.astimezone(UTC).isoformat(), path, profile, category)
                    for end, path, profile, category in persisted
                )) == rows
            with engine.begin() as publisher:
                assert not import_fictional_projection(publisher, study_id, qual_id, rows)
            with engine.begin() as publisher:
                with pytest.raises(AdapterUnavailable):
                    import_fictional_projection(publisher, study_id, conflict_qual, rows)
                conflicting_rows = tuple(sorted(
                    (key, path, profile, "STOP" if category == "TARGET" else category)
                    for key, path, profile, category in rows
                ))
                assert conflicting_rows != rows
                with pytest.raises(AdapterUnavailable):
                    import_fictional_projection(publisher, study_id, qual_id, conflicting_rows)
            with engine.connect() as reader:
                assert read_inventory(reader, study_id) == before
                assert residue(reader, study_id, qual_id) == (1, 1, 2, 8)
                assert reader.scalar(sa.select(sa.func.count()).select_from(qualifications).where(
                    qualifications.c.qualification_id == conflict_qual,
                )) == 0

            def interrupt(conn, cursor, statement, parameters, context, executemany):
                if statement.startswith("INSERT INTO research_outcomes"):
                    raise RuntimeError("fictional interruption")

            with engine.begin() as publisher:
                sa.event.listen(publisher, "before_cursor_execute", interrupt)
                try:
                    with pytest.raises(RuntimeError, match="fictional interruption"):
                        import_fictional_projection(publisher, failed_id, failed_qual, rows)
                finally:
                    sa.event.remove(publisher, "before_cursor_execute", interrupt)
                assert residue(publisher, failed_id, failed_qual) == (0, 0, 0, 0)
            with engine.connect() as reader:
                assert residue(reader, failed_id, failed_qual) == (0, 0, 0, 0)
                assert read_inventory(reader, study_id) == before
            with engine.begin() as publisher:
                invalidate_qualification(publisher, qual_id)
            with engine.connect() as reader:
                with pytest.raises(AdapterUnavailable):
                    read_inventory(reader, study_id)
                assert residue(reader, study_id, qual_id) == (1, 1, 2, 8)
            with engine.begin() as publisher:
                with pytest.raises(AdapterUnavailable):
                    import_fictional_projection(publisher, study_id, qual_id, rows)
        finally:
            with engine.begin() as cleanup:
                for table in (outcomes, decisions, studies):
                    cleanup.execute(table.delete().where(
                        table.c.study_id.in_((study_id, failed_id)),
                    ))
                cleanup.execute(qualifications.delete().where(
                    qualifications.c.qualification_id.in_((qual_id, failed_qual, conflict_qual)),
                ))
    finally:
        engine.dispose()


def _fictional_provenance():
    return StudyProvenance.model_validate({
        "qualification_id": "b" * 64, "dataset_id": "invented-source",
        "status_authority_sha256": "5" * 64,
        "source_content_hash": "c" * 64, "source_diagnostic_id": "d" * 64,
        "original_audit_sha256": "e" * 64, "matrix_sha256": "f" * 64,
        "strategy_id": "btc_momentum_baseline_v0", "strategy_version": "0.1.0-experimental",
        "config_hash": "a" * 64, "engine_calculation_version": "engine-v1",
        "producer_revision": "1" * 40, "verifier_revision": "1" * 40,
        "is_start": IS_START.isoformat(), "is_end": IS_END.isoformat(),
        "lanes": [
            {"path": path, "profile": profile, "run_id": f"{index:064x}",
             "result_sha256": "2" * 64, "oracle_sha256": "3" * 64,
             "custody_sha256": "4" * 64}
            for index, (path, profile) in enumerate(sorted(LANES))
        ],
    })


def test_sf365_atomic_provenance_publication(connection):
    provenance = _fictional_provenance()
    sid, qid = provenance.study_id(), provenance.qualification_id
    rows = _projection()
    assert _publish_projection(connection, sid, qid, rows, provenance)
    assert not _publish_projection(connection, sid, qid, rows, provenance)
    assert _load(connection, sid) == (rows, 2, qid, provenance.canonical())
    # Same original study but different qualification must conflict, not
    # create a replacement or leave a new qualification behind.
    changed = provenance.model_copy(update={"qualification_id": "9" * 64})
    assert changed.study_id() == sid
    with pytest.raises(AdapterUnavailable):
        _publish_projection(connection, sid, changed.qualification_id, rows, changed)
    assert connection.scalar(sa.select(sa.func.count()).select_from(qualifications).where(
        qualifications.c.qualification_id == changed.qualification_id,
    )) == 0
    # The fictional entry and reader cannot bypass the future status bridge.
    with pytest.raises(AdapterUnavailable):
        import_fictional_projection(connection, sid, qid, rows)
    with pytest.raises(AdapterUnavailable):
        read_inventory(connection, sid)
    assert _load(connection, sid)[3] == provenance.canonical()
    connection.execute(studies.update().where(studies.c.study_id == sid).values(
        provenance_sha256="0" * 64,
    ))
    with pytest.raises(AdapterUnavailable):
        _load(connection, sid)


def test_sf365_provenance_and_rows_rollback_together(connection):
    provenance = _fictional_provenance()
    sid, qid = provenance.study_id(), provenance.qualification_id

    def interrupt(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO research_outcomes"):
            raise RuntimeError("fictional interruption")

    sa.event.listen(connection, "before_cursor_execute", interrupt)
    try:
        with pytest.raises(RuntimeError, match="fictional interruption"):
            _publish_projection(connection, sid, qid, _projection(), provenance)
    finally:
        sa.event.remove(connection, "before_cursor_execute", interrupt)
    for table in (outcomes, decisions, studies):
        assert connection.scalar(sa.select(sa.func.count()).select_from(table).where(
            table.c.study_id == sid,
        )) == 0
    assert connection.scalar(sa.select(sa.func.count()).select_from(qualifications).where(
        qualifications.c.qualification_id == qid,
    )) == 0


def test_sf365_authentic_classification_cannot_lose_provenance(connection):
    provenance = _fictional_provenance()
    sid, qid = provenance.study_id(), provenance.qualification_id
    assert _publish_projection(connection, sid, qid, _projection(), provenance)
    for changes in (
        {"provenance": None, "provenance_sha256": None},
        {"classification": "FICTIONAL"},
        {"classification": "INVALID"},
    ):
        with pytest.raises(sa.exc.IntegrityError), connection.begin_nested():
            connection.execute(studies.update().where(studies.c.study_id == sid).values(
                **changes,
            ))
    with pytest.raises(AdapterUnavailable):
        read_inventory(connection, sid)
    invalidate_qualification(connection, qid)
    with pytest.raises(AdapterUnavailable):
        _load(connection, sid)
    with pytest.raises(AdapterUnavailable):
        import_fictional_projection(connection, sid, qid, _projection())
