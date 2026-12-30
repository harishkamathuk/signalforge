"""Add SF-491 V3 IS research economics report and per-lane tables.

Revision ID: 20261229_0015
Revises: 20261228_0014
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision: str = "20261229_0015"
down_revision: str | None = "20261228_0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DECIMAL_TEXT_RE = r"^[+-]?[0-9]+([.][0-9]+)?$"


def upgrade() -> None:
    """Create additive SF-491 study-level and per-lane IS economics tables."""
    op.create_table(
        "research_study_economics_reports",
        sa.Column(
            "study_id",
            sa.String(64),
            sa.ForeignKey("research_studies.study_id"),
            primary_key=True,
        ),
        sa.Column("classification", sa.String(16), nullable=False),
        sa.Column("report_schema", sa.String(64), nullable=False),
        sa.Column("report_sha256", sa.CHAR(64), nullable=False),
        sa.Column("receipt_sha256", sa.CHAR(64), nullable=False),
        sa.Column("execution_valid", sa.Boolean, nullable=False),
        sa.Column("t09b_status", sa.String(32), nullable=False),
        sa.Column("certainty", sa.String(32), nullable=False),
        sa.Column("window_scope", sa.String(16), nullable=False),
        sa.Column("oos_status", sa.String(16), nullable=False),
        sa.Column("economic_basis", sa.Text, nullable=False),
        sa.Column("four_set_classification", JSONB, nullable=False),
        sa.Column("assumption_sensitivity", JSONB, nullable=False),
        sa.Column("provenance", JSONB, nullable=False),
        sa.Column("absent_fields", JSONB, nullable=False),
        sa.Column("payload_sha256", sa.CHAR(64), nullable=False),
        sa.CheckConstraint(
            "classification IN ('FICTIONAL', 'AUTHENTIC')",
            name="ck_econ_report_classification",
        ),
        sa.CheckConstraint(
            "report_schema = 'sf308-private-owner-is-gross-r-v3'",
            name="ck_econ_report_schema",
        ),
        sa.CheckConstraint(
            "report_sha256 ~ '^[0-9a-f]{64}$' AND "
            "receipt_sha256 ~ '^[0-9a-f]{64}$' AND "
            "payload_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_econ_report_digests",
        ),
        sa.CheckConstraint(
            "execution_valid IS FALSE AND "
            "t09b_status = 'UNPROVEN_NOT_PASS' AND "
            "certainty = 'SCENARIO_CONDITIONED' AND "
            "window_scope = 'IS_ONLY' AND "
            "oos_status = 'SEALED' AND "
            "btrim(economic_basis) <> ''",
            name="ck_econ_report_scientific_bounds",
        ),
    )

    op.create_table(
        "research_study_economics_lanes",
        sa.Column(
            "study_id",
            sa.String(64),
            sa.ForeignKey("research_study_economics_reports.study_id"),
            primary_key=True,
        ),
        sa.Column("policy", sa.String(32), primary_key=True),
        sa.Column("profile", sa.String(32), primary_key=True),
        sa.Column("lane_key", sa.String(64), nullable=False),
        sa.Column("actionable_d", sa.Integer, nullable=False),
        sa.Column("created_a", sa.Integer, nullable=False),
        sa.Column("blocked_b", sa.Integer, nullable=False),
        sa.Column("qualified_is_closed_q", sa.Integer, nullable=False),
        sa.Column("excluded_unresolved_x", sa.Integer, nullable=False),
        sa.Column("gross_modeled_r_total_text", sa.String(84), nullable=False),
        sa.Column("gross_modeled_r_mean_per_q", JSONB, nullable=False),
        sa.Column("win_rate", JSONB, nullable=False),
        sa.Column("profit_factor_r", JSONB, nullable=False),
        sa.Column("frequency_per_1000_expected_5m_decisions", JSONB, nullable=False),
        sa.Column("holding_duration_1m_buckets", JSONB, nullable=False),
        sa.Column("cutoff_lifecycle", JSONB, nullable=False),
        sa.Column("maximum_cumulative_r_drawdown", JSONB, nullable=False),
        sa.Column("modeled_exit_reason_counts", JSONB, nullable=False),
        sa.Column("lane_sha256", sa.CHAR(64), nullable=False),
        sa.CheckConstraint(
            "policy IN ('BTC_OHLC_PATH_V1', 'BTC_OLHC_PATH_V1')",
            name="ck_econ_lane_policy",
        ),
        sa.CheckConstraint(
            "profile IN ('REFERENCE_RAW', 'ADVERSE_RAW')",
            name="ck_econ_lane_profile",
        ),
        sa.CheckConstraint(
            "actionable_d >= 0 AND created_a >= 0 AND blocked_b >= 0 AND "
            "qualified_is_closed_q >= 0 AND excluded_unresolved_x >= 0 AND "
            "created_a + blocked_b = actionable_d AND "
            "created_a = qualified_is_closed_q + excluded_unresolved_x",
            name="ck_econ_lane_counts",
        ),
        sa.CheckConstraint(
            f"gross_modeled_r_total_text ~ '{_DECIMAL_TEXT_RE}'",
            name="ck_econ_lane_r_total_text",
        ),
        sa.CheckConstraint(
            "lane_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_econ_lane_digest",
        ),
    )


def downgrade() -> None:
    """Refuse downgrade if any retained SF-491 economics evidence exists (REV-05)."""
    connection = op.get_bind()
    if connection.get_isolation_level() != "READ COMMITTED":
        raise RuntimeError("Research economics downgrade requires READ COMMITTED isolation")
    # Lock referenced research parent tables before child economics tables, matching
    # 20261216_0013_research_chart.py so FK drops never deadlock concurrent publishers.
    connection.execute(
        sa.text(
            "LOCK TABLE research_qualifications, research_studies, "
            "research_decisions, research_outcomes IN ACCESS EXCLUSIVE MODE"
        )
    )
    connection.execute(
        sa.text(
            "LOCK TABLE research_study_economics_reports, research_study_economics_lanes "
            "IN ACCESS EXCLUSIVE MODE"
        )
    )
    for table in ("research_study_economics_reports", "research_study_economics_lanes"):
        if connection.scalar(sa.text(f"SELECT EXISTS (SELECT 1 FROM {table})")):
            raise RuntimeError("Research economics evidence exists; explicit retirement required")
    op.drop_table("research_study_economics_lanes")
    op.drop_table("research_study_economics_reports")
