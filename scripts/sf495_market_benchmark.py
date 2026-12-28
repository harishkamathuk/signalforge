"""Repeatable fictional year-scale PostgreSQL/Parquet comparison for SF495."""

from __future__ import annotations

import argparse
import json
import os
import resource
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import perf_counter
from typing import Any

import psycopg
import pyarrow.parquet as pq
from psycopg.rows import dict_row
from sqlalchemy.engine import make_url

from signalforge.domain.instruments import Instrument
from signalforge.domain.time import CandleInterval
from signalforge.persistence.market_data import (
    prepare_fictional_batch,
    publish,
    require_fictional_manifest,
    verify,
)
from signalforge.research.historical_bars import load_historical_bar_fixture
from signalforge.research.historical_dataset_store import LocalHistoricalDatasetStore
from signalforge.research.historical_grid import HistoricalBarGrid

ROWS = 525_600
START = datetime(2020, 1, 1, tzinfo=UTC)
END = START + timedelta(minutes=ROWS)


def prepare(root: Path) -> None:
    """Write a year of invented continuous observations using the canonical store."""
    fixture = load_historical_bar_fixture(
        Path("examples/research/historical-bars-one-session.json")
    )
    bars = []
    for index in range(ROWS):
        start = START + timedelta(minutes=index)
        prototype = fixture.bars[index % len(fixture.bars)]
        bars.append(
            replace(
                prototype,
                interval=CandleInterval(start, start + timedelta(minutes=1)),
                provider_timestamp_raw=start.isoformat(),
                provider_timestamp_interpreted=start,
            )
        )
    manifest = replace(
        fixture.manifest,
        requested_start=START,
        requested_end=END,
        returned_start=START,
        returned_end=END,
        expected_session_dates=(),
        grid=HistoricalBarGrid("fictional-continuous", "1", (CandleInterval(START, END),)),
        raw_row_count=ROWS,
        canonical_row_count=ROWS,
        missing_interval_count=0,
    )
    dataset = replace(fixture, manifest=manifest, bars=tuple(bars))
    key = LocalHistoricalDatasetStore(root).save(dataset)
    print(
        json.dumps(
            {
                "dataset_id": str(key),
                "rows": ROWS,
                "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            }
        ),
        flush=True,
    )


def run(root: Path, key: str) -> None:
    """Measure equivalent full canonical reads and raw range queries on disposable storage."""
    from signalforge.domain.ids import DatasetId

    url = make_url(os.environ["DATABASE_URL"])
    assert url.database == "signalforge_test" and url.host in {"127.0.0.1", "localhost"}
    assert os.environ.get("SIGNALFORGE_DESTRUCTIVE_MIGRATION_TESTS") == "1"
    dsn = url.set(drivername="postgresql").render_as_string(hide_password=False)
    report: dict[str, Any] = {"rows": ROWS}
    store = LocalHistoricalDatasetStore(root)
    start = perf_counter()
    dataset, lineage = store.load_with_lineage(
        DatasetId(key), admit_manifest=require_fictional_manifest
    )
    report["parquet_full_first_s"] = perf_counter() - start
    assert len(dataset.bars) == ROWS
    start = perf_counter()
    batch = prepare_fictional_batch(
        dataset, Instrument(dataset.manifest.instrument_id, "NSE", "TEST"), "EQUITY", lineage
    )
    report["prepare_s"] = perf_counter() - start
    with psycopg.connect(dsn, row_factory=dict_row, autocommit=True) as conn:
        conn.execute("SET TIME ZONE 'UTC'")
        assert conn.execute(
            "SELECT description FROM pg_shdescription WHERE objoid="
            "(SELECT oid FROM pg_database WHERE datname=current_database()) AND "
            "classoid='pg_database'::regclass"
        ).fetchone() == {"description": "signalforge:disposable-migration-tests:v1"}
        # The benchmark owns its fictional dataset only. Do not truncate shared tables.
        with conn.transaction():
            conn.execute("DELETE FROM market_candles WHERE storage_key=%s", (key,))
            conn.execute("DELETE FROM market_datasets WHERE storage_key=%s", (key,))
        start = perf_counter()
        assert publish(conn, batch) == "INGESTED"
        report["postgres_ingest_verify_s"] = perf_counter() - start
        del batch, dataset
        for label in ("first", "warm"):
            start = perf_counter()
            with conn.transaction():
                parent, bars = verify(conn, key)
            assert parent["canonical_dataset_id"] == key and len(bars) == ROWS
            report[f"postgres_full_{label}_s"] = perf_counter() - start
            del bars
        for days in (1, 30):
            end = START + timedelta(days=days)
            start = perf_counter()
            rows = conn.execute(
                "SELECT bucket_start,open,high,low,close,volume FROM market_candles "
                "WHERE storage_key=%s AND bucket_start >= %s AND bucket_start < %s "
                "ORDER BY bucket_start",
                (key, START, end),
            ).fetchall()
            report[f"postgres_{days}d_s"] = perf_counter() - start
            start = perf_counter()
            table = pq.read_table(
                root / key / "bars.parquet",
                columns=["bucket_start", "open", "high", "low", "close", "volume"],
                filters=[("bucket_start", ">=", START), ("bucket_start", "<", end)],
            )
            assert table.to_pylist() == rows
            report[f"parquet_{days}d_s"] = perf_counter() - start
        report["postgres_storage_bytes"] = conn.execute(
            "SELECT sum(pg_total_relation_size(oid)) AS bytes FROM pg_class "
            "WHERE relname IN ('market_instruments','market_datasets','market_candles') "
            "AND relkind='r'"
        ).fetchone()["bytes"]
        report["postgres_heap_bytes"] = conn.execute(
            "SELECT sum(pg_relation_size(oid)) AS bytes FROM pg_class "
            "WHERE relname IN ('market_instruments','market_datasets','market_candles') "
            "AND relkind='r'"
        ).fetchone()["bytes"]
        with conn.transaction():
            conn.execute("DELETE FROM market_candles WHERE storage_key=%s", (key,))
            conn.execute("DELETE FROM market_datasets WHERE storage_key=%s", (key,))
            conn.execute(
                "DELETE FROM market_instruments WHERE instrument_id='NSE:TEST' AND "
                "NOT EXISTS (SELECT 1 FROM market_datasets WHERE instrument_id='NSE:TEST')"
            )
        for table_name in ("market_candles", "market_datasets", "market_instruments"):
            conn.execute(f"VACUUM FULL {table_name}")
    start = perf_counter()
    assert (
        len(
            store.load_with_lineage(DatasetId(key), admit_manifest=require_fictional_manifest)[
                0
            ].bars
        )
        == ROWS
    )
    report["parquet_full_warm_s"] = perf_counter() - start
    report["parquet_storage_bytes"] = sum(path.stat().st_size for path in (root / key).iterdir())
    report["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(json.dumps(report, default=str), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "run"])
    parser.add_argument("root", type=Path)
    parser.add_argument("--dataset-id")
    args = parser.parse_args()
    if args.mode == "prepare":
        prepare(args.root)
    else:
        assert args.dataset_id
        run(args.root, args.dataset_id)
