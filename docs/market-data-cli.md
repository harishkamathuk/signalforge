# Fictional historical market data storage

SF495 adds a PostgreSQL backend for existing canonical historical datasets. The
three tables are `market_instruments`, `market_datasets` and `market_candles`.
The existing JSON and Parquet stores retain their current readers and identities.
This increment uses fictional fixtures in the disposable local test database only.

## Batch workflow

1. Place an existing fictional canonical dataset in a staging directory using
   `LocalHistoricalDatasetStore`. For a fictional legacy JSON fixture, explicitly
   stage its detached admission metadata at save time with
   `store.save(dataset, detached_manifest=True)`. Ordinary legacy readers and
   existing JSON bytes are unchanged. Gated loading refuses a legacy store with
   missing or inconsistent detached metadata before opening its combined payload.
   Parquet admission uses the existing separately checksummed manifest. Both
   paths verify source identity and component digests; fictional metadata must
   pass admission before any bar reads. Original provider captures remain in
   their custody location; acquisition and authentic ingestion require separate approval.
2. Set `DATABASE_URL` to the disposable `signalforge_test` PostgreSQL database
   described in the [persistence guide](persistence-development.md). Apply the
   migration chain only to that disposable database.
3. Ingest explicitly with the dataset ID and catalog identity.

    ```bash
    python -m signalforge.persistence.market_data_cli ingest \
      --fictional --store-dir /tmp/fictional-store --dataset-id "$DATASET_ID" \
      --exchange NSE --symbol TEST --instrument-kind EQUITY
    python -m signalforge.persistence.market_data_cli verify --storage-key "$DATASET_ID"
    python -m signalforge.persistence.market_data_cli list
    ```

    An optional `--window START END` produces a separate fictional bounded
    identity. Both bounds are timezone-aware, minute-aligned and half-open. Its
    scoped grid, counts and original source ID are retained; it is not a full
    canonical dataset. Price and volume units default to `UNKNOWN` unless
    provided explicitly for the fictional source.

4. Query the committed candles with ordinary SQL.

    ```sql
    SELECT bucket_start, open, high, low, close, volume
    FROM market_candles
    WHERE storage_key = '<verified storage key>'
    ORDER BY bucket_start
    LIMIT 100;
    ```

COPY staging, instrument catalog insertion, dataset insertion and verification
run in one transaction. Exact retries return `ALREADY_INGESTED`; contradictory
catalog or payload evidence fails. After interruption or an uncertain commit,
reconnect and verify the original storage key while synchronising on the same
publication locks. An outstanding transaction must resolve before absence can
be reported; if the recovery lock wait times out, the outcome remains unknown.
The publication function owns a top-level transaction and requires an idle
connection with autocommit enabled, refusing an outer transaction or savepoint
before starting work. The CLI never moves stage files. A future separately
approved archive operation must verify the committed database and original source hashes before moving any
eligible files; immutable evidence and current readers must be preserved.

The hash compatibility envelope uses the existing canonical encoding, explicit
28-digit Decimal context and an Inexact trap. A value that would round while
hashing is rejected. Numeric columns preserve exact values and accompanying text
retains canonical Decimal representation including scientific notation. The
underlying source token spelling remains in original source evidence.

## Fictional benchmark

With the disposable test database prepared, run the script from the repository
root. Prepare once, then run independently at least three times with the printed
ID. The script compares verified full reads, range queries, ingest/verification,
heap and total database storage, Parquet bytes and process peak RSS. First reads
are observed first reads, not controlled cold-cache measurements.

```bash
python -m scripts.sf495_market_benchmark prepare /tmp/sf495-fictional-bench
python -m scripts.sf495_market_benchmark run /tmp/sf495-fictional-bench --dataset-id "$DATASET_ID"
```

Genuine use, access to protected data, change of canonical working store and
retirement of existing files remain separately gated. Existing research roles,
chart storage and research readers retain their established boundaries.
