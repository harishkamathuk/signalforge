# Historical market data storage CLI

SF495 adds a PostgreSQL backend for existing canonical historical datasets. The
three tables are `market_instruments`, `market_datasets` and `market_candles`.
The existing JSON and Parquet stores retain their current readers and identities.
SF496 extends the CLI with an explicit bounded `--authentic` mode targeting a
dedicated local PostgreSQL database, separated from the disposable test database.

## Batch workflow

1. Stage a fictional canonical dataset in a fresh directory with
   `LocalHistoricalDatasetStore(stage_dir, parquet_min_rows=1).save(dataset)`.
   Gated ingestion requires Parquet so the separately checksummed manifest
   can be checked for fictional provenance before opening the bars. Legacy
   JSON embeds its manifest after the bars and is rejected before opening,
   even with a detached sidecar. Ordinary JSON readers remain unchanged.
   Original provider captures remain in their custody location. Acquisition
   and authentic ingestion require separate approval.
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

## Bounded authentic local workflow (SF496)

Authentic ingestion is strictly gated and owner-run on a trusted local machine.
It requires:

- A dedicated local PostgreSQL database (never `signalforge_test` and never the
  research database) marked with:

  ```sql
  COMMENT ON DATABASE <local_market_data_db> IS 'signalforge:local-market-data:v1';
  ```

- A staged canonical Parquet dataset outside `.signalforge-data` (symlinks and
  legacy JSON are rejected before payload access).
- Explicit `--authentic`, `--window START END` (UTC, minute-aligned, half-open;
  no full-year authentic publication), `--metadata-qualification-status
  UNQUALIFIED_HISTORICAL_METADATA`, `--price-unit`, and `--volume-unit`.

```bash
python -m signalforge.persistence.market_data_cli ingest \
  --authentic --store-dir /path/to/staged-dir --dataset-id "$DATASET_ID" \
  --exchange <EXCHANGE> --symbol <SYMBOL> --instrument-kind <KIND> \
  --price-unit <PRICE_UNIT> --volume-unit <VOLUME_UNIT> \
  --metadata-qualification-status UNQUALIFIED_HISTORICAL_METADATA \
  --window <START_ISO_UTC> <END_ISO_UTC>
python -m signalforge.persistence.market_data_cli verify --authentic --storage-key "$STORAGE_KEY"
python -m signalforge.persistence.market_data_cli list --authentic
```

Authentic datasets always preserve `execution_valid=false`,
`UNQUALIFIED_HISTORICAL_METADATA`, and source `RAW_DIAGNOSTIC` limitations.
Original provider files remain untouched; cutover and source retirement require
separate owner approval.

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
