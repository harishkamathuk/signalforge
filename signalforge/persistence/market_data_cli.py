"""Explicit offline CLI for fictional canonical market data storage."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from decimal import localcontext
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from sqlalchemy.engine import make_url

from signalforge.domain.ids import DatasetId, InstrumentId
from signalforge.domain.instruments import Instrument
from signalforge.persistence.market_data import (
    _HASH_CONTEXT,
    Connection,
    MarketBatch,
    MarketDataError,
    lock_publication_identity,
    prepare_fictional_batch,
    publish,
    require_fictional_manifest,
    verify,
)
from signalforge.research.historical_dataset_store import LocalHistoricalDatasetStore


def _fictional_store(root: Path, dataset_id: str) -> LocalHistoricalDatasetStore:
    """Reject protected paths and links before opening any fixture components."""
    root = root.resolve(strict=True)
    if ".signalforge-data" in root.parts:
        raise MarketDataError("Protected source paths are outside this CLI's scope")
    if len(dataset_id) != 64 or any(c not in "0123456789abcdef" for c in dataset_id):
        raise MarketDataError("Invalid dataset ID")
    for path in (
        root / f"{dataset_id}.json",
        root / f"{dataset_id}.sha256",
        root / f"{dataset_id}.manifest.json",
        root / dataset_id,
    ):
        if path.is_symlink():
            raise MarketDataError("Linked source components are unsupported")
    directory = root / dataset_id
    if directory.is_dir():
        for name in (
            "manifest.json",
            "bars.parquet",
            "content-manifest.json",
            "content-manifest.sha256",
        ):
            if (directory / name).is_symlink():
                raise MarketDataError("Linked source components are unsupported")
    return LocalHistoricalDatasetStore(root)


def _require_disposable(conn: Connection) -> None:
    marker = conn.execute(
        "SELECT description FROM pg_shdescription WHERE "
        "objoid=(SELECT oid FROM pg_database WHERE datname=current_database()) "
        "AND classoid='pg_database'::regclass"
    ).fetchone()
    if marker != {"description": "signalforge:disposable-migration-tests:v1"}:
        raise MarketDataError("Disposable database marker missing")


def _publish_reconciled(conn: Connection, dsn: str, batch: MarketBatch) -> str:
    try:
        return publish(conn, batch)
    except psycopg.OperationalError:
        # A lost connection during commit does not establish rollback. Reopen the
        # checked database and verify every field against this same input.
        try:
            with psycopg.connect(dsn, row_factory=dict_row, autocommit=True) as fresh:
                _require_disposable(fresh)
                with fresh.transaction():
                    # A missing row is meaningful only after the original publisher
                    # releases the same transaction locks. Bound the wait; timeout
                    # leaves the commit outcome explicitly unknown.
                    fresh.execute("SET LOCAL lock_timeout = '5s'")
                    lock_publication_identity(fresh, batch)
                    key = batch.parent["storage_key"]
                    if (
                        fresh.execute(
                            "SELECT 1 FROM market_datasets WHERE storage_key=%s", (key,)
                        ).fetchone()
                        is None
                    ):
                        return "NOT_COMMITTED_RETRY"
                    parent, bars = verify(fresh, key)
                    if parent != batch.parent or bars != batch.bars:
                        raise MarketDataError("Reconciled dataset conflict")
                return "INGESTED_RECONCILED"
        except (psycopg.OperationalError, psycopg.errors.LockNotAvailable):
            return "COMMIT_UNKNOWN_RETRY_VERIFY"


def main(argv: list[str] | None = None) -> int:
    """Run an explicit fictional ingest, verification or catalog listing."""
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    ingest = subs.add_parser("ingest")
    ingest.add_argument("--store-dir", type=Path, required=True)
    ingest.add_argument("--dataset-id", required=True)
    ingest.add_argument("--exchange", required=True)
    ingest.add_argument("--symbol", required=True)
    ingest.add_argument("--instrument-kind", required=True)
    ingest.add_argument("--price-unit", default="UNKNOWN")
    ingest.add_argument("--volume-unit", default="UNKNOWN")
    ingest.add_argument("--fictional", action="store_true", required=True)
    ingest.add_argument("--window", nargs=2, type=datetime.fromisoformat)
    subs.add_parser("verify").add_argument("--storage-key", required=True)
    subs.add_parser("list")
    args = parser.parse_args(argv)
    try:
        url = make_url(os.environ["DATABASE_URL"])
        if url.database != "signalforge_test" or url.host not in {"127.0.0.1", "localhost"}:
            raise MarketDataError("Fictional CLI requires the disposable local test database")
        dsn = url.set(drivername="postgresql").render_as_string(hide_password=False)
        with psycopg.connect(dsn, row_factory=dict_row, autocommit=True) as conn:
            _require_disposable(conn)
            if args.command == "ingest":
                store = _fictional_store(args.store_dir, args.dataset_id)
                with localcontext(_HASH_CONTEXT):
                    dataset, lineage = store.load_with_lineage(
                        DatasetId(args.dataset_id), admit_manifest=require_fictional_manifest
                    )
                batch = prepare_fictional_batch(
                    dataset,
                    Instrument(
                        InstrumentId(str(dataset.manifest.instrument_id)),
                        args.exchange,
                        args.symbol,
                    ),
                    args.instrument_kind,
                    lineage,
                    price_unit=args.price_unit,
                    volume_unit=args.volume_unit,
                    window=tuple(args.window) if args.window else None,
                )
                output = {
                    "status": _publish_reconciled(conn, dsn, batch),
                    "storage_key": batch.parent["storage_key"],
                }
            elif args.command == "verify":
                with conn.transaction():
                    parent, _ = verify(conn, args.storage_key)
                output = {
                    "status": "VERIFIED",
                    "storage_key": args.storage_key,
                    "rows": parent["row_count"],
                }
            else:
                output = {
                    "instruments": conn.execute(
                        "SELECT instrument_id, exchange, symbol, instrument_kind, "
                        "metadata_qualification_status FROM market_instruments "
                        "WHERE metadata_qualification_status='FICTIONAL' ORDER BY instrument_id"
                    ).fetchall(),
                    "datasets": conn.execute(
                        "SELECT storage_key, instrument_id, kind, row_count, "
                        "coverage_start, coverage_end "
                        "FROM market_datasets WHERE classification='FICTIONAL' ORDER BY storage_key"
                    ).fetchall(),
                }
        print(json.dumps(output, default=str))
        if output.get("status") in ("NOT_COMMITTED_RETRY", "COMMIT_UNKNOWN_RETRY_VERIFY"):
            return 1
        return 0
    except (ValueError, ArithmeticError, OSError, KeyError, psycopg.Error) as exc:
        # Provider payloads and connection details must not be emitted in error output.
        print(json.dumps({"status": "FAILED", "error_type": type(exc).__name__}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
