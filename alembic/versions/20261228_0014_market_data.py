"""Add immutable market data catalog.

Revision ID: 20261228_0014
Revises: 20261216_0013
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

metadata = sa.MetaData()

instruments = sa.Table(
    "market_instruments",
    metadata,
    sa.Column("instrument_id", sa.String(128), primary_key=True),
    sa.Column("exchange", sa.String(64), nullable=False),
    sa.Column("symbol", sa.String(64), nullable=False),
    sa.Column("instrument_kind", sa.String(32), nullable=False),
    sa.Column("metadata_qualification_status", sa.String(64), nullable=False),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    ),
    sa.UniqueConstraint("exchange", "symbol", name="uq_market_exchange_symbol"),
    sa.CheckConstraint(
        "instrument_kind IN ('EQUITY','PERPETUAL','INDEX','FUTURE','OPTION','OTHER','UNKNOWN')",
        name="ck_market_instrument_kind",
    ),
    sa.CheckConstraint(
        "metadata_qualification_status IN ('UNQUALIFIED_HISTORICAL_METADATA',"
        "'PARTIAL','QUALIFIED','FICTIONAL')",
        name="ck_market_instrument_status",
    ),
    sa.CheckConstraint(
        "btrim(instrument_id) <> '' AND btrim(exchange) <> '' AND btrim(symbol) <> ''",
        name="ck_market_instrument_names",
    ),
)

datasets = sa.Table(
    "market_datasets",
    metadata,
    sa.Column("storage_key", sa.CHAR(64), primary_key=True),
    sa.Column("kind", sa.Text, nullable=False),
    sa.Column("source_dataset_id", sa.CHAR(64), nullable=False),
    sa.Column("canonical_dataset_id", sa.CHAR(64)),
    sa.Column(
        "instrument_id",
        sa.String(128),
        sa.ForeignKey("market_instruments.instrument_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    sa.Column("interval_minutes", sa.SmallInteger, nullable=False),
    sa.Column("coverage_start", sa.DateTime(timezone=True), nullable=False),
    sa.Column("coverage_end", sa.DateTime(timezone=True), nullable=False),
    sa.Column("row_count", sa.BigInteger, nullable=False),
    sa.Column("manifest", JSONB, nullable=False),
    sa.Column("lineage", JSONB, nullable=False),
    sa.Column("source_manifest_sha256", sa.CHAR(64), nullable=False),
    sa.Column("payload_sha256", sa.CHAR(64), nullable=False),
    sa.Column("classification", sa.Text, nullable=False),
    sa.Column("qualification_status", sa.Text, nullable=False),
    sa.Column("price_unit", sa.Text, nullable=False),
    sa.Column("volume_unit", sa.Text, nullable=False),
    sa.Column("execution_valid", sa.Boolean, nullable=False),
    sa.Column(
        "ingested_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    ),
    sa.CheckConstraint(
        "storage_key ~ '^[0-9a-f]{64}$' AND source_dataset_id ~ '^[0-9a-f]{64}$' "
        "AND source_manifest_sha256 ~ '^[0-9a-f]{64}$' "
        "AND payload_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_market_digests",
    ),
    sa.CheckConstraint(
        "(kind = 'FULL' AND canonical_dataset_id IS NOT NULL "
        "AND storage_key = canonical_dataset_id AND storage_key = source_dataset_id) "
        "OR (kind = 'BOUNDED' AND canonical_dataset_id IS NULL "
        "AND storage_key <> source_dataset_id)",
        name="ck_market_identity",
    ),
    sa.CheckConstraint("interval_minutes > 0 AND row_count > 0", name="ck_market_shape"),
    sa.CheckConstraint(
        "isfinite(coverage_start) AND isfinite(coverage_end) AND "
        "coverage_start < coverage_end AND "
        "mod(extract(epoch from coverage_start),60)=0 AND "
        "mod(extract(epoch from coverage_end),60)=0",
        name="ck_market_coverage",
    ),
    sa.CheckConstraint(
        "jsonb_typeof(manifest)='object' AND jsonb_typeof(lineage)='object'",
        name="ck_market_objects",
    ),
    sa.CheckConstraint("classification IN ('FICTIONAL','AUTHENTIC')", name="ck_market_class"),
    sa.CheckConstraint(
        "qualification_status IN ('FICTIONAL','UNKNOWN','PARTIAL','QUALIFIED',"
        "'UNQUALIFIED_HISTORICAL_METADATA','EXECUTION_VALID') AND "
        "(NOT execution_valid OR qualification_status='EXECUTION_VALID')",
        name="ck_market_qualification",
    ),
    sa.CheckConstraint(
        "btrim(price_unit) <> '' AND btrim(volume_unit) <> ''", name="ck_market_units"
    ),
    sa.Index("ix_market_catalog", "instrument_id", "interval_minutes", "coverage_start"),
)

_PRICE_PATTERN = r"^[+]?[0-9]+(\.[0-9]+)?([Ee][+-]?[0-9]+)?$"

candles = sa.Table(
    "market_candles",
    metadata,
    sa.Column(
        "storage_key",
        sa.CHAR(64),
        sa.ForeignKey("market_datasets.storage_key", ondelete="RESTRICT"),
        primary_key=True,
    ),
    sa.Column("bucket_start", sa.DateTime(timezone=True), primary_key=True),
    *(
        column
        for name in ("open", "high", "low", "close")
        for column in (
            sa.Column(name, sa.Numeric(), nullable=False),
            sa.Column(f"{name}_text", sa.Text, nullable=False),
        )
    ),
    sa.Column("volume", sa.BigInteger, nullable=False),
    sa.Column("quality", sa.Text, nullable=False),
    sa.Column("source_record_count", sa.BigInteger, nullable=False),
    sa.Column("provider_timestamp_raw", sa.Text),
    sa.Column("provider_timestamp_interpreted", sa.DateTime(timezone=True)),
    *(
        sa.CheckConstraint(
            f"{name}_text ~ '{_PRICE_PATTERN}' AND "
            f"{name} = CAST({name}_text AS NUMERIC) AND {name} > 0",
            name=f"ck_market_{name}_exact",
        )
        for name in ("open", "high", "low", "close")
    ),
    sa.CheckConstraint(
        "low <= least(open,close) AND high >= greatest(open,close)", name="ck_market_ohlc"
    ),
    sa.CheckConstraint(
        "quality='valid' AND volume>=0 AND source_record_count>0", name="ck_market_bar"
    ),
    sa.CheckConstraint(
        "isfinite(bucket_start) AND mod(extract(epoch from bucket_start),60)=0 "
        "AND (provider_timestamp_interpreted IS NULL OR "
        "isfinite(provider_timestamp_interpreted))",
        name="ck_market_minute",
    ),
)

revision = "20261228_0014"
down_revision = "20261216_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the three market-data tables using frozen migration metadata."""
    metadata.create_all(op.get_bind(), checkfirst=False)


def downgrade() -> None:
    """Deny retirement of any stored market evidence."""
    conn = op.get_bind()
    if conn.get_isolation_level() != "READ COMMITTED":
        raise RuntimeError("Market data downgrade requires READ COMMITTED")
    conn.execute(
        sa.text(
            "LOCK TABLE market_instruments, market_datasets, "
            "market_candles IN ACCESS EXCLUSIVE MODE"
        )
    )
    for table in (instruments, datasets, candles):
        if conn.scalar(sa.select(sa.exists(sa.select(1).select_from(table)))):
            raise RuntimeError("Market data exists; explicit retirement required")
    metadata.drop_all(conn, checkfirst=False)
