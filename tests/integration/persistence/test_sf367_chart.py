"""SF367 chart persistence proof; only invented data in a disposable database."""

import copy
import json
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy.engine import make_url

from alembic import command
from signalforge.explorer.contracts import IS_END, AdapterUnavailable
from signalforge.persistence.research_chart import (
    fictional_projection,
    publish_fictional_chart,
    read_chart,
)
from signalforge.persistence.research_inventory import (
    _load,
    import_fictional_projection,
    invalidate_qualification,
)
from signalforge.persistence.research_models import (
    chart_candles,
    chart_lanes,
    charts,
    decisions,
    outcomes,
    qualifications,
    studies,
)

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def engine():
    url = os.environ.get("DATABASE_URL")
    if url is None:
        pytest.skip("DATABASE_URL required for PostgreSQL integration")
    parsed = make_url(url)
    assert parsed.database == "signalforge_test"
    assert parsed.host in ("localhost", "127.0.0.1")
    assert os.environ.get("SIGNALFORGE_DESTRUCTIVE_MIGRATION_TESTS") == "1"
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    try:
        with engine.connect() as reader:
            assert reader.execute(sa.text("SELECT current_database(), current_user")).one() == (
                "signalforge_test", "signalforge",
            )
            assert reader.scalar(sa.text(
                "SELECT description FROM pg_shdescription WHERE objoid = "
                "(SELECT oid FROM pg_database WHERE datname = current_database()) "
                "AND classoid = 'pg_database'::regclass"
            )) == "signalforge:disposable-migration-tests:v1"
        yield engine
    finally:
        engine.dispose()


def _cleanup(engine, sid, qid, source_key):
    with engine.begin() as conn:
        for table in (chart_lanes, charts, outcomes, decisions, studies):
            conn.execute(table.delete().where(table.c.study_id == sid))
        conn.execute(chart_candles.delete().where(chart_candles.c.source_key == source_key))
        conn.execute(qualifications.delete().where(qualifications.c.qualification_id == qid))


def _counts(conn, sid, source_key):
    return (
        conn.scalar(sa.select(sa.func.count()).select_from(chart_candles).where(
            chart_candles.c.source_key == source_key,
        )),
        conn.scalar(sa.select(sa.func.count()).select_from(charts).where(charts.c.study_id == sid)),
        conn.scalar(sa.select(sa.func.count()).select_from(chart_lanes).where(
            chart_lanes.c.study_id == sid,
        )),
    )


@pytest.fixture
def fictional(engine):
    packet = json.loads((ROOT / "tests/fixtures/sf367/chart-v1.json").read_text())
    view, key = packet["chart"]["view"], packet["decision_id"]
    sid, qid = secrets.token_hex(32), secrets.token_hex(32)
    categories = (
        ("BTC_OHLC_PATH_V1", "REFERENCE_RAW", "TARGET"),
        ("BTC_OLHC_PATH_V1", "REFERENCE_RAW", "STOP"),
        ("BTC_OHLC_PATH_V1", "ADVERSE_RAW", "EXPIRED"),
        ("BTC_OLHC_PATH_V1", "ADVERSE_RAW", "BLOCKED"),
    )
    rows = tuple(sorted(
        [(key, path, profile, category) for path, profile, category in categories]
        + [(IS_END.isoformat(), path, profile, "CENSORED")
           for path, profile, _ in categories]
    ))
    source_key = fictional_projection(sid, view)["source_key"]
    try:
        with engine.begin() as conn:
            assert import_fictional_projection(conn, sid, qid, rows)
        yield engine, sid, qid, key, view, rows, source_key
    finally:
        _cleanup(engine, sid, qid, source_key)


def test_sf367_committed_roundtrip_idempotency_and_downgrade_refusal(fictional):
    engine, sid, _, key, view, rows, source = fictional
    # Exercise unconstrained NUMERIC and lexical fidelity beyond float precision.
    view["candles"][0]["open"] = "100.0000000000000000000000001"
    with engine.begin() as writer:
        assert read_chart(writer, sid, key, rows, "FICTIONAL", None) == {
            "status": "UNAVAILABLE", "reason_code": "NOT_PERSISTED",
        }
        assert publish_fictional_chart(writer, sid, view)
        with engine.connect() as reader:
            assert _counts(reader, sid, source) == (0, 0, 0)
    with engine.connect() as reader:
        assert _counts(reader, sid, source) == (11, 1, 4)
        result = read_chart(reader, sid, key, _load(reader, sid)[0], "FICTIONAL", None)
        assert result == {"status": "AVAILABLE", "view": view}
        first = reader.execute(sa.select(chart_candles).where(
            chart_candles.c.source_key == source,
        ).order_by(chart_candles.c.bucket_start)).mappings().first()
        assert first is not None
        assert first["open"] == Decimal(view["candles"][0]["open"])
        assert first["open_text"] == view["candles"][0]["open"]
        assert first["volume"] is None
        assert read_chart(reader, sid, IS_END.isoformat(), rows, "FICTIONAL", None) == {
            "status": "UNAVAILABLE", "reason_code": "UNSUPPORTED",
        }
    with engine.begin() as writer:
        assert not publish_fictional_chart(writer, sid, view)
        changed = copy.deepcopy(view)
        changed["candles"][1]["open"] = "100.00000"
        with pytest.raises(AdapterUnavailable):
            publish_fictional_chart(writer, sid, changed)
        assert read_chart(writer, sid, key, rows, "FICTIONAL", None)["view"] == view
    config = Config("alembic.ini")
    with pytest.raises(RuntimeError, match="Research chart evidence exists"):
        command.downgrade(config, "20261212_0012")
    with engine.connect() as reader:
        assert reader.scalar(sa.text("SELECT version_num FROM alembic_version")) == (
            "20261216_0013"
        )
        assert _counts(reader, sid, source) == (11, 1, 4)
        assert read_chart(reader, sid, key, rows, "FICTIONAL", None)["view"] == view


def test_sf367_atomic_rollback_conflict_and_partial_denial(fictional):
    engine, sid, qid, key, view, rows, source = fictional

    def interrupt(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO research_chart_lanes"):
            raise RuntimeError("fictional chart interruption")

    with engine.begin() as writer:
        sa.event.listen(writer, "before_cursor_execute", interrupt)
        try:
            with pytest.raises(RuntimeError, match="fictional chart interruption"):
                publish_fictional_chart(writer, sid, view)
        finally:
            sa.event.remove(writer, "before_cursor_execute", interrupt)
        assert _counts(writer, sid, source) == (0, 0, 0)
        with writer.begin_nested() as staged:
            assert publish_fictional_chart(writer, sid, view)
            staged.rollback()
        assert _counts(writer, sid, source) == (0, 0, 0)
        assert publish_fictional_chart(writer, sid, view)
    with engine.begin() as writer:
        writer.execute(chart_lanes.delete().where(
            chart_lanes.c.study_id == sid, chart_lanes.c.category == "BLOCKED",
        ))
        with pytest.raises(AdapterUnavailable):
            read_chart(writer, sid, key, rows, "FICTIONAL", None)
        with pytest.raises(AdapterUnavailable):
            publish_fictional_chart(writer, sid, view)
        assert _counts(writer, sid, source) == (11, 1, 3)
        invalidate_qualification(writer, qid)
        with pytest.raises(AdapterUnavailable):
            _load(writer, sid)
        with pytest.raises(AdapterUnavailable):
            publish_fictional_chart(writer, sid, view)


def test_sf367_concurrent_publication_reconciles_identical_chart(fictional):
    engine, sid, _, key, view, rows, source = fictional
    started = Event()
    backend = []

    def duplicate():
        with engine.begin() as conn:
            conn.execute(sa.text("SET LOCAL lock_timeout = '20s'"))
            backend.append(conn.scalar(sa.text("SELECT pg_backend_pid()")))
            started.set()
            return publish_fictional_chart(conn, sid, view)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with engine.begin() as publisher:
            pid = publisher.scalar(sa.text("SELECT pg_backend_pid()"))
            assert publish_fictional_chart(publisher, sid, view)
            future = pool.submit(duplicate)
            assert started.wait(10)
            deadline = monotonic() + 10
            with engine.connect() as observer:
                while not observer.scalar(sa.text(
                    "SELECT :publisher = ANY(pg_blocking_pids(:duplicate))"
                ), {"publisher": pid, "duplicate": backend[0]}):
                    assert not future.done(), "duplicate did not serialize against publisher"
                    assert monotonic() < deadline, "duplicate never waited for publisher"
                    sleep(0.02)
        assert future.result(timeout=15) is False
    with engine.connect() as reader:
        assert _counts(reader, sid, source) == (11, 1, 4)
        assert read_chart(reader, sid, key, rows, "FICTIONAL", None)["view"] == view


def test_sf367_candle_storage_conflict_and_corrupt_value_denied(fictional):
    engine, sid, _, key, view, rows, source = fictional
    with engine.begin() as writer:
        assert publish_fictional_chart(writer, sid, view)
        where = chart_candles.c.source_key == source
        with pytest.raises(sa.exc.IntegrityError), writer.begin_nested():
            writer.execute(chart_candles.update().where(where).values(open_text="99"))
        # A valid NUMERIC/lexeme pair with a different value is still not the
        # originally published chart: digest reconciliation must deny it.
        writer.execute(chart_candles.update().where(
            where, chart_candles.c.bucket_start == datetime.fromisoformat(
                view["candles"][0]["bucket_start"],
            ),
        ).values(open=Decimal("100.01"), open_text="100.01"))
        with pytest.raises(AdapterUnavailable):
            read_chart(writer, sid, key, rows, "FICTIONAL", None)
        with pytest.raises(AdapterUnavailable):
            publish_fictional_chart(writer, sid, view)
        assert _counts(writer, sid, source) == (11, 1, 4)
