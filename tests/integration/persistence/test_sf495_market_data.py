"""Fictional market data schema, CLI and atomic publication integration proof."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal, Inexact
from pathlib import Path

import psycopg
import pytest
from alembic.config import Config
from psycopg.rows import dict_row
from sqlalchemy.engine import make_url

from alembic import command
from signalforge.config.identity import config_hash
from signalforge.domain.instruments import Instrument
from signalforge.domain.money import Price
from signalforge.persistence.market_data import (
    MarketDataError,
    prepare_fictional_batch,
    publish,
    verify,
)
from signalforge.persistence.market_data_cli import main
from signalforge.research.historical_bars import load_historical_bar_fixture
from signalforge.research.historical_dataset_store import LocalHistoricalDatasetStore

FIXTURE = Path(__file__).resolve().parents[3] / "examples/research/historical-bars-one-session.json"


@pytest.fixture
def source():
    return load_historical_bar_fixture(FIXTURE)


@pytest.fixture
def connect():
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("Disposable PostgreSQL required")
    parsed = make_url(url)
    assert parsed.database == "signalforge_test" and parsed.host in {"localhost", "127.0.0.1"}
    assert os.environ.get("SIGNALFORGE_DESTRUCTIVE_MIGRATION_TESTS") == "1"
    dsn = parsed.set(drivername="postgresql").render_as_string(hide_password=False)

    def factory():
        return psycopg.connect(dsn, row_factory=dict_row, autocommit=True)

    with factory() as conn:
        assert conn.execute(
            "SELECT description FROM pg_shdescription WHERE "
            "objoid=(SELECT oid FROM pg_database WHERE datname=current_database()) "
            "AND classoid='pg_database'::regclass"
        ).fetchone() == {"description": "signalforge:disposable-migration-tests:v1"}
    command.upgrade(Config("alembic.ini"), "head")
    try:
        yield factory
    finally:
        with factory() as conn, conn.transaction():
            for table in ("market_candles", "market_datasets", "market_instruments"):
                conn.execute(f"DELETE FROM {table}")


def batch(source, **kwargs):
    return prepare_fictional_batch(
        source,
        Instrument(source.manifest.instrument_id, "NSE", "TEST"),
        "EQUITY",
        {"source_manifest_sha256": "a" * 64},
        **kwargs,
    )


def test_existing_hash_and_precision_guard(source):
    assert source.content_hash == config_hash(
        {
            "manifest": source.manifest.semantic_mapping(),
            "bars": [b.semantic_mapping() for b in source.bars],
        }
    )
    huge = Price(Decimal("1234567890123456789012345678.1234"))
    bar = replace(source.bars[0], open=huge, high=huge, low=huge, close=huge)
    changed = replace(source, bars=(bar, *source.bars[1:]))
    with pytest.raises(Inexact):
        batch(changed)


@pytest.mark.parametrize("parquet", [False, True])
def test_cli_exact_replay_and_catalog(connect, source, tmp_path, capsys, parquet):
    store = LocalHistoricalDatasetStore(tmp_path, parquet_min_rows=1 if parquet else 100000)
    key = str(store.save(source, detached_manifest=True))
    args = [
        "ingest",
        "--fictional",
        "--store-dir",
        str(tmp_path),
        "--dataset-id",
        key,
        "--exchange",
        "NSE",
        "--symbol",
        "TEST",
        "--instrument-kind",
        "EQUITY",
    ]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "INGESTED"
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "ALREADY_INGESTED"
    assert main(["verify", "--storage-key", key]) == 0
    assert json.loads(capsys.readouterr().out)["rows"] == len(source.bars)
    assert main(["list"]) == 0
    catalog = json.loads(capsys.readouterr().out)
    assert catalog["instruments"][0]["symbol"] == "TEST"
    assert catalog["datasets"][0]["storage_key"] == key
    with connect() as conn, conn.transaction():
        assert verify(conn, key)[1] == source.bars
        count = conn.execute(
            "SELECT count(*) AS n FROM market_candles WHERE storage_key=%s "
            "AND bucket_start >= %s AND bucket_start < %s",
            (key, source.bars[0].interval.start, source.bars[3].interval.start),
        ).fetchone()
        assert count == {"n": 3}


def test_exponent_conflict_rollback_and_bounded(connect, source, monkeypatch):
    price = Price(Decimal("1E+2"))
    first = replace(source.bars[0], open=price, high=price, low=price, close=price, volume=0)
    source = replace(source, bars=(first, *source.bars[1:]))
    full = batch(source)
    key = full.parent["storage_key"]
    with connect() as conn:
        assert publish(conn, full) == "INGESTED"
        row = conn.execute(
            "SELECT open,open_text,volume FROM market_candles WHERE storage_key=%s "
            "ORDER BY bucket_start LIMIT 1",
            (key,),
        ).fetchone()
        assert row == {"open": Decimal(100), "open_text": "1E+2", "volume": 0}
        alternate = replace(first, open=Price(Decimal("100")))
        conflicting = batch(replace(source, bars=(alternate, *source.bars[1:])))
        assert conflicting.parent["storage_key"] == key
        with pytest.raises(MarketDataError, match="conflict"):
            publish(conn, conflicting)
        with pytest.raises(MarketDataError, match="catalog conflict"):
            publish(conn, replace(full, instrument_kind="FUTURE"))
        bounded = batch(
            source, window=(first.interval.start, first.interval.start + timedelta(minutes=3))
        )
        assert bounded.parent["storage_key"] != key
        assert bounded.parent["canonical_dataset_id"] is None
        from signalforge.persistence import market_data

        original = market_data.verify
        monkeypatch.setattr(
            market_data,
            "verify",
            lambda *args: (_ for _ in ()).throw(RuntimeError("interrupted before commit")),
        )
        with pytest.raises(RuntimeError, match="interrupted"):
            publish(conn, bounded)
        assert conn.execute("SELECT count(*) AS n FROM market_datasets").fetchone() == {"n": 1}
        monkeypatch.setattr(market_data, "verify", original)
        assert publish(conn, bounded) == "INGESTED"
        with conn.transaction():
            assert len(verify(conn, bounded.parent["storage_key"])[1]) == 3
        with pytest.raises(RuntimeError, match="Market data exists"):
            command.downgrade(Config("alembic.ini"), "20261216_0013")
        conn.execute(
            "UPDATE market_candles SET volume=volume+1 WHERE storage_key=%s AND bucket_start=%s",
            (key, first.interval.start),
        )
        with conn.transaction(), pytest.raises(MarketDataError, match="payload differs"):
            verify(conn, key)


def test_concurrent_exact_import(connect, source):
    prepared = batch(source)

    def ingest():
        with connect() as conn:
            return publish(conn, prepared)

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: ingest(), range(2))) == ["ALREADY_INGESTED", "INGESTED"]


def test_window_and_authentic_denial(source):
    with pytest.raises(MarketDataError, match="outside source coverage"):
        batch(
            source,
            window=(
                source.manifest.requested_start - timedelta(minutes=1),
                source.manifest.requested_end,
            ),
        )
    changed = replace(source, manifest=replace(source.manifest, acquisition_adapter="actual"))
    with pytest.raises(MarketDataError, match="fictional"):
        batch(changed)


def test_restricted_roles_and_instrument_only_downgrade(connect, source):
    import secrets

    from psycopg import sql

    writer = "sf495_writer_" + secrets.token_hex(5)
    reader = "sf495_reader_" + secrets.token_hex(5)
    roles = (writer, reader)
    with connect() as conn:
        try:
            for role in roles:
                conn.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
                conn.execute(
                    sql.SQL(
                        "GRANT SELECT ON market_instruments, market_datasets, market_candles TO {}"
                    ).format(sql.Identifier(role))
                )
            conn.execute(
                sql.SQL(
                    "GRANT INSERT ON market_instruments, market_datasets, market_candles TO {}"
                ).format(sql.Identifier(writer))
            )
            prepared = batch(source)
            conn.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(writer)))
            assert publish(conn, prepared) == "INGESTED"
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute("DELETE FROM market_datasets")
            conn.execute("RESET ROLE")
            conn.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(reader)))
            with conn.transaction():
                assert verify(conn, prepared.parent["storage_key"])[1] == source.bars
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute("UPDATE market_candles SET volume=0")
            conn.execute("RESET ROLE")
            conn.execute("DELETE FROM market_candles")
            conn.execute("DELETE FROM market_datasets")
            with pytest.raises(RuntimeError, match="Market data exists"):
                command.downgrade(Config("alembic.ini"), "20261216_0013")
        finally:
            conn.execute("RESET ROLE")
            for role in roles:
                conn.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


def test_sparse_and_source_duplicates_roundtrip(connect, source):
    manifest = replace(
        source.manifest,
        raw_row_count=len(source.bars),
        canonical_row_count=len(source.bars) - 1,
        missing_interval_count=1,
        duplicate_observation_count=1,
    )
    sparse = replace(
        source, manifest=manifest, bars=(source.bars[0], source.bars[0], *source.bars[2:])
    )
    prepared = batch(sparse)
    with connect() as conn:
        assert publish(conn, prepared) == "INGESTED"
        with conn.transaction():
            parent, bars = verify(conn, prepared.parent["storage_key"])
        assert bars == sparse.bars
        assert parent["manifest"]["duplicate_observation_count"] == 1
        assert parent["manifest"]["missing_interval_count"] == 1


def test_cli_uncertain_commit_reconciles(connect, source, tmp_path, capsys, monkeypatch):
    from signalforge.persistence import market_data_cli

    store = LocalHistoricalDatasetStore(tmp_path)
    key = str(store.save(source, detached_manifest=True))
    args = [
        "ingest",
        "--fictional",
        "--store-dir",
        str(tmp_path),
        "--dataset-id",
        key,
        "--exchange",
        "NSE",
        "--symbol",
        "TEST",
        "--instrument-kind",
        "EQUITY",
    ]

    def committed_then_disconnected(conn, prepared):
        publish(conn, prepared)
        raise psycopg.OperationalError("fictional lost commit response")

    monkeypatch.setattr(market_data_cli, "publish", committed_then_disconnected)
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "INGESTED_RECONCILED"


def test_structural_checks_and_python_scope(connect, source):
    prepared = batch(source)
    with connect() as conn:
        assert publish(conn, prepared) == "INGESTED"
        key = prepared.parent["storage_key"]
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "UPDATE market_datasets SET execution_valid=true WHERE storage_key=%s", (key,)
            )
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "UPDATE market_datasets SET interval_minutes=0 WHERE storage_key=%s", (key,)
            )
        # M2 permits a future positive interval and an explicitly execution-valid
        # status structurally, while this increment's reader refuses that row.
        with conn.transaction(force_rollback=True):
            conn.execute(
                "UPDATE market_datasets SET interval_minutes=5, execution_valid=true, "
                "qualification_status='EXECUTION_VALID' WHERE storage_key=%s",
                (key,),
            )
            with pytest.raises(MarketDataError, match="fictional scope"):
                verify(conn, key)
        with conn.transaction():
            assert verify(conn, key)[1] == source.bars


def test_diagnostic_qualification_preserved(connect, source):
    diagnostic = replace(
        source,
        manifest=replace(
            source.manifest,
            limitations=(
                "UNQUALIFIED_HISTORICAL_METADATA",
                "RAW_DIAGNOSTIC_ONLY_NOT_EXECUTION_VALID",
            ),
        ),
    )
    prepared = batch(diagnostic)
    assert prepared.parent["qualification_status"] == "UNQUALIFIED_HISTORICAL_METADATA"
    with connect() as conn:
        assert publish(conn, prepared) == "INGESTED"
        with conn.transaction():
            parent, _ = verify(conn, prepared.parent["storage_key"])
        assert not parent["execution_valid"]
        assert parent["qualification_status"] == "UNQUALIFIED_HISTORICAL_METADATA"


def test_copy_overflow_rolls_back_catalog(connect, source):
    invalid = replace(source, bars=(replace(source.bars[0], volume=2**63), *source.bars[1:]))
    with connect() as conn:
        with pytest.raises(psycopg.errors.NumericValueOutOfRange):
            publish(conn, batch(invalid))
        assert conn.execute("SELECT count(*) AS n FROM market_instruments").fetchone() == {"n": 0}
        assert conn.execute("SELECT count(*) AS n FROM market_datasets").fetchone() == {"n": 0}
        assert conn.execute("SELECT count(*) AS n FROM market_candles").fetchone() == {"n": 0}


@pytest.mark.parametrize("commits", [True, False])
def test_uncertain_commit_waits_for_outstanding_publication(connect, source, monkeypatch, commits):
    """Reconciliation must wait for the actual transaction to commit or roll back."""
    from threading import Event
    from time import monotonic, sleep

    from signalforge.persistence import market_data, market_data_cli

    prepared = batch(source)
    entered = Event()
    release = Event()
    original = market_data.verify

    def held_verify(conn, key):
        result = original(conn, key)
        entered.set()
        if not release.wait(15):
            raise RuntimeError("test publication was not released")
        if not commits:
            raise MarketDataError("fixture rollback")
        return result

    def lost_response(*args):
        raise psycopg.OperationalError("fictional lost response while original transaction settles")

    monkeypatch.setattr(market_data, "verify", held_verify)
    monkeypatch.setattr(market_data_cli, "publish", lost_response)
    url = make_url(os.environ["DATABASE_URL"])
    dsn = url.set(drivername="postgresql").render_as_string(hide_password=False)

    def ingest():
        with connect() as conn:
            return publish(conn, prepared)

    def reconcile():
        with connect() as conn:
            return market_data_cli._publish_reconciled(conn, dsn, prepared)

    with ThreadPoolExecutor(max_workers=2) as pool:
        publisher = pool.submit(ingest)
        try:
            assert entered.wait(10), "publisher never reached uncommitted verification"
            recovery = pool.submit(reconcile)
            # Observe a genuine PostgreSQL advisory lock wait; a fresh snapshot
            # alone would immediately (incorrectly) report no committed dataset.
            with connect() as conn:
                deadline = monotonic() + 3
                while not conn.execute(
                    "SELECT EXISTS (SELECT 1 FROM pg_locks WHERE "
                    "locktype='advisory' AND NOT granted) AS waiting"
                ).fetchone()["waiting"]:
                    assert not recovery.done(), (
                        "reconciliation concluded before publication resolved"
                    )
                    assert monotonic() < deadline, "reconciliation never acquired a waiting lock"
                    sleep(0.02)
            assert not recovery.done()
        finally:
            release.set()
        if commits:
            assert publisher.result(timeout=10) == "INGESTED"
            assert recovery.result(timeout=10) == "INGESTED_RECONCILED"
        else:
            with pytest.raises(MarketDataError, match="fixture rollback"):
                publisher.result(timeout=10)
            assert recovery.result(timeout=10) == "NOT_COMMITTED_RETRY"


def test_publication_rejects_outer_transactions(connect, source):
    prepared = batch(source)
    with connect() as conn:
        with conn.transaction(force_rollback=True):
            with pytest.raises(MarketDataError, match="idle autocommit"):
                publish(conn, prepared)
            assert conn.execute("SELECT count(*) AS n FROM market_instruments").fetchone() == {
                "n": 0
            }
        conn.autocommit = False
        with pytest.raises(MarketDataError, match="idle autocommit"):
            publish(conn, prepared)
        conn.autocommit = True
        assert publish(conn, prepared) == "INGESTED"
    with connect() as fresh, fresh.transaction():
        assert verify(fresh, prepared.parent["storage_key"])[1] == source.bars


@pytest.mark.parametrize("parquet", [False, True])
def test_nonfictional_metadata_denied_before_bar_access(
    connect, source, tmp_path, monkeypatch, capsys, parquet
):
    from signalforge.persistence.market_data import require_fictional_manifest
    from signalforge.research.historical_dataset_store import HistoricalDatasetStoreError

    nonfictional = replace(source, manifest=replace(source.manifest, acquisition_adapter="actual"))
    store = LocalHistoricalDatasetStore(tmp_path, parquet_min_rows=1 if parquet else 100000)
    key = store.save(nonfictional, detached_manifest=True)
    payload_path = tmp_path / str(key) / "bars.parquet" if parquet else tmp_path / f"{key}.json"
    original_read = Path.read_bytes

    def fail_payload(path):
        if path == payload_path:
            pytest.fail("nonfictional payload opened before admission")
        return original_read(path)

    monkeypatch.setattr(Path, "read_bytes", fail_payload)
    with pytest.raises(HistoricalDatasetStoreError, match="unavailable or invalid") as error:
        store.load_with_lineage(key, admit_manifest=require_fictional_manifest)
    assert isinstance(error.value.__cause__, MarketDataError)
    args = [
        "ingest",
        "--fictional",
        "--store-dir",
        str(tmp_path),
        "--dataset-id",
        str(key),
        "--exchange",
        "NSE",
        "--symbol",
        "TEST",
        "--instrument-kind",
        "EQUITY",
    ]
    assert main(args) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "FAILED"
    with connect() as conn:
        assert conn.execute("SELECT count(*) AS n FROM market_datasets").fetchone() == {"n": 0}


def test_legacy_requires_bound_detached_manifest_before_payload(source, tmp_path, monkeypatch):
    from signalforge.persistence.market_data import require_fictional_manifest
    from signalforge.research.historical_dataset_store import HistoricalDatasetStoreError

    store = LocalHistoricalDatasetStore(tmp_path)
    key = store.save(source)
    payload_path = tmp_path / f"{key}.json"
    assert store.load(key) == source  # Existing readers remain compatible.
    original_read = Path.read_bytes

    def fail_payload(path):
        if path == payload_path:
            pytest.fail("unadmitted legacy payload opened")
        return original_read(path)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", fail_payload)
        with pytest.raises(HistoricalDatasetStoreError):
            store.load_with_lineage(key, admit_manifest=require_fictional_manifest)
    assert store.save(source, detached_manifest=True) == key
    admission_path = tmp_path / f"{key}.manifest.json"
    admission = json.loads(admission_path.read_text())
    admission["source_manifest_sha256"] = "0" * 64
    admission_path.write_text(json.dumps(admission))
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", fail_payload)
        with pytest.raises(HistoricalDatasetStoreError, match="Detached legacy admission differs"):
            store.load_with_lineage(key, admit_manifest=require_fictional_manifest)


def test_legacy_admission_mismatch_denied_before_bar_materialisation(source, tmp_path, monkeypatch):
    from signalforge.persistence.market_data import require_fictional_manifest
    from signalforge.research import historical_dataset_store as storage

    nonfictional = replace(source, manifest=replace(source.manifest, acquisition_adapter="actual"))
    store = LocalHistoricalDatasetStore(tmp_path)
    key = store.save(nonfictional, detached_manifest=True)
    admission_path = tmp_path / f"{key}.manifest.json"
    admission = json.loads(admission_path.read_text())
    admission["manifest"]["acquisition_adapter"] = "repository-fixture"
    admission_path.write_text(json.dumps(admission))
    monkeypatch.setattr(
        storage,
        "parse_historical_bar_fixture_json",
        lambda *args, **kwargs: pytest.fail("bar payload materialised before matching metadata"),
    )
    with pytest.raises(
        storage.HistoricalDatasetStoreError, match="Embedded legacy manifest differs"
    ):
        store.load_with_lineage(key, admit_manifest=require_fictional_manifest)


def test_uncertain_commit_lock_timeout_remains_unknown(connect, source, monkeypatch):
    from signalforge.persistence import market_data_cli
    from signalforge.persistence.market_data import lock_publication_identity

    prepared = batch(source)

    def lost_response(*args):
        raise psycopg.OperationalError("fictional lost response")

    monkeypatch.setattr(market_data_cli, "publish", lost_response)
    dsn = (
        make_url(os.environ["DATABASE_URL"])
        .set(drivername="postgresql")
        .render_as_string(hide_password=False)
    )
    with connect() as unresolved, unresolved.transaction(force_rollback=True):
        lock_publication_identity(unresolved, prepared)
        with connect() as caller:
            assert market_data_cli._publish_reconciled(caller, dsn, prepared) == (
                "COMMIT_UNKNOWN_RETRY_VERIFY"
            )
    with connect() as fresh:
        assert fresh.execute("SELECT count(*) AS n FROM market_datasets").fetchone() == {"n": 0}
