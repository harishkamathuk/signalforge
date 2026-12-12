"""PostgreSQL B1 proof using disposable fictional data and rolled-back writes."""

import os
from datetime import timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import make_url

from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable
from signalforge.explorer.scope import LANES
from signalforge.persistence.research_inventory import (
    import_fictional_projection,
    invalidate_qualification,
    read_inventory,
)
from signalforge.persistence.research_models import outcomes, studies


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
