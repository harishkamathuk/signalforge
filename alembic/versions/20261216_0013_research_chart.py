"""Add bounded SF367 chart projections, leaving admitted inventory unchanged.

Revision ID: 20261216_0013
Revises: 20261212_0012
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision: str = "20261216_0013"
down_revision: str | None = "20261212_0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create only the three approved additive tables."""
    op.create_table(
        "research_chart_candles",
        sa.Column("source_key", sa.CHAR(64), primary_key=True),
        sa.Column("bucket_start", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("classification", sa.String(16), nullable=False),
        sa.Column("price_unit", sa.String(18), nullable=False),
        sa.Column("price_basis", sa.String(17), nullable=False),
        sa.Column("volume_unit", sa.String(14), nullable=False),
        sa.Column("open", sa.Numeric(), nullable=False),
        sa.Column("open_text", sa.String(84), nullable=False),
        sa.Column("high", sa.Numeric(), nullable=False),
        sa.Column("high_text", sa.String(84), nullable=False),
        sa.Column("low", sa.Numeric(), nullable=False),
        sa.Column("low_text", sa.String(84), nullable=False),
        sa.Column("close", sa.Numeric(), nullable=False),
        sa.Column("close_text", sa.String(84), nullable=False),
        sa.Column("volume", sa.BigInteger, nullable=True),
        sa.CheckConstraint("source_key ~ '^[0-9a-f]{64}$'", name="ck_chart_source_key"),
        sa.CheckConstraint("classification IN ('FICTIONAL', 'AUTHENTIC')",
                           name="ck_chart_candle_classification"),
        sa.CheckConstraint(
            "price_unit IN ('USD', 'SOURCE_QUOTE_UNITS', 'UNAVAILABLE') AND "
            "price_basis = 'RAW_TRADED_SOURCE' AND "
            "volume_unit IN ('CONTRACT_COUNT', 'UNAVAILABLE')", name="ck_chart_candle_units",
        ),
        sa.CheckConstraint(
            "bucket_start >= TIMESTAMPTZ '2025-10-31 00:00:00+00' AND "
            "bucket_start < TIMESTAMPTZ '2026-07-01 00:00:00+00' AND "
            "mod(extract(epoch from bucket_start), 60) = 0", name="ck_chart_minute",
        ),
        sa.CheckConstraint(
            "open_text ~ '^[0-9]+([.][0-9]+)?$' AND "
            "open = CAST(open_text AS NUMERIC) AND open > 0",
            name="ck_chart_open_exact",
        ),
        sa.CheckConstraint(
            "high_text ~ '^[0-9]+([.][0-9]+)?$' AND "
            "high = CAST(high_text AS NUMERIC) AND high > 0",
            name="ck_chart_high_exact",
        ),
        sa.CheckConstraint(
            "low_text ~ '^[0-9]+([.][0-9]+)?$' AND "
            "low = CAST(low_text AS NUMERIC) AND low > 0",
            name="ck_chart_low_exact",
        ),
        sa.CheckConstraint(
            "close_text ~ '^[0-9]+([.][0-9]+)?$' AND "
            "close = CAST(close_text AS NUMERIC) AND close > 0",
            name="ck_chart_close_exact",
        ),
        sa.CheckConstraint("low <= least(open, close) AND high >= greatest(open, close)",
                           name="ck_chart_ohlc"),
        sa.CheckConstraint(
            "(volume_unit = 'UNAVAILABLE' AND volume IS NULL) OR "
            "(volume_unit = 'CONTRACT_COUNT' AND volume IS NOT NULL AND "
            "volume BETWEEN 0 AND 9007199254740991)", name="ck_chart_volume",
        ),
    )

    op.create_table(
        "research_charts",
        sa.Column("study_id", sa.String(64), primary_key=True),
        sa.Column("decision_end", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("source_key", sa.CHAR(64), nullable=False),
        sa.Column("classification", sa.String(16), nullable=False),
        sa.Column("context_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("context_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("candle_count", sa.SmallInteger, nullable=False),
        sa.Column("units", JSONB, nullable=False),
        sa.Column("decision", JSONB, nullable=False),
        sa.Column("binding", JSONB, nullable=False),
        sa.Column("chart_sha256", sa.CHAR(64), nullable=False),
        sa.ForeignKeyConstraint(
            ["study_id", "decision_end"],
            ["research_decisions.study_id", "research_decisions.decision_end"],
        ),
        sa.CheckConstraint(
            "source_key ~ '^[0-9a-f]{64}$' AND chart_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_chart_identity",
        ),
        sa.CheckConstraint("classification IN ('FICTIONAL', 'AUTHENTIC')",
                           name="ck_chart_classification"),
        sa.CheckConstraint(
            "candle_count BETWEEN 6 AND 120 AND "
            "context_start >= TIMESTAMPTZ '2025-10-31 00:00:00+00' AND "
            "context_end <= TIMESTAMPTZ '2026-07-01 00:00:00+00' AND "
            "context_start <= decision_end - INTERVAL '5 minutes' AND "
            "decision_end < context_end AND "
            "extract(epoch from context_end - context_start) = candle_count * 60 AND "
            "mod(extract(epoch from context_start), 60) = 0", name="ck_chart_context",
        ),
        sa.CheckConstraint(
            "octet_length(units::text) <= 16384 AND octet_length(decision::text) <= 16384 "
            "AND octet_length(binding::text) <= 16384", name="ck_chart_json_bounds",
        ),
    )

    op.create_table(
        "research_chart_lanes",
        sa.Column("study_id", sa.String(64), primary_key=True),
        sa.Column("decision_end", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("path", sa.String(32), primary_key=True),
        sa.Column("profile", sa.String(32), primary_key=True),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("lane", JSONB, nullable=False),
        sa.ForeignKeyConstraint(
            ["study_id", "decision_end"],
            ["research_charts.study_id", "research_charts.decision_end"],
        ),
        sa.ForeignKeyConstraint(
            ["study_id", "decision_end", "path", "profile"],
            ["research_outcomes.study_id", "research_outcomes.decision_end",
             "research_outcomes.path", "research_outcomes.profile"],
        ),
        sa.CheckConstraint("category IN ('BLOCKED', 'TARGET', 'STOP', 'EXPIRED')",
                           name="ck_chart_lane_category"),
        sa.CheckConstraint("octet_length(lane::text) <= 16384", name="ck_chart_lane_bounds"),
    )


def downgrade() -> None:
    """Never discard a chart, partial chart or orphaned candle on downgrade."""
    connection = op.get_bind()
    if connection.get_isolation_level() != "READ COMMITTED":
        raise RuntimeError("Chart downgrade requires READ COMMITTED isolation")
    # Lock referenced research tables before chart tables. Dropping chart FKs
    # can require parent locks; taking child locks first can block behind a
    # publisher that still needs the chart tables. Match the earlier research
    # migrations and retain these locks through the transactional downgrade.
    connection.execute(sa.text(
        "LOCK TABLE research_qualifications, research_studies, "
        "research_decisions, research_outcomes IN ACCESS EXCLUSIVE MODE"
    ))
    connection.execute(sa.text(
        "LOCK TABLE research_chart_candles, research_charts, research_chart_lanes "
        "IN ACCESS EXCLUSIVE MODE"
    ))
    for table in ("research_chart_candles", "research_charts", "research_chart_lanes"):
        if connection.scalar(sa.text(f"SELECT EXISTS (SELECT 1 FROM {table})")):
            raise RuntimeError("Research chart evidence exists; retire it explicitly")
    op.drop_table("research_chart_lanes")
    op.drop_table("research_charts")
    op.drop_table("research_chart_candles")
