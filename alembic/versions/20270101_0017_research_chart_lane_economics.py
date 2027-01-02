"""Add SF-514 additive chart lane economics overlay table (D-ECON-1-R1).

Revision ID: 20270101_0017
Revises: 20261231_0016
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20270101_0017"
down_revision: str | None = "20261231_0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FINITE_DECIMAL_RE = r"^[+-]?[0-9]+([.][0-9]+)?([Ee][+-]?[0-9]+)?$"


def upgrade() -> None:
    """Create additive SF-514 lane economics overlay without mutating chart tables."""
    op.create_table(
        "research_chart_lane_economics",
        sa.Column("study_id", sa.String(64), primary_key=True),
        sa.Column("decision_end", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("path", sa.String(32), primary_key=True),
        sa.Column("profile", sa.String(32), primary_key=True),
        sa.Column(
            "qualification_id",
            sa.String(64),
            sa.ForeignKey("research_qualifications.qualification_id"),
            nullable=False,
        ),
        sa.Column("classification", sa.String(16), nullable=False),
        sa.Column("source_schema", sa.String(64), nullable=False),
        sa.Column("source_field", sa.String(16), nullable=False),
        sa.Column("opportunity_id", sa.String(128), nullable=False),
        sa.Column("result_sha256", sa.CHAR(64), nullable=False),
        sa.Column("r_status", sa.String(16), nullable=False),
        sa.Column("r_reason_code", sa.String(32), nullable=True),
        sa.Column("r_text", sa.Text(), nullable=True),
        sa.Column("overlay_sha256", sa.CHAR(64), nullable=False),
        sa.ForeignKeyConstraint(
            ["study_id", "decision_end", "path", "profile"],
            [
                "research_chart_lanes.study_id",
                "research_chart_lanes.decision_end",
                "research_chart_lanes.path",
                "research_chart_lanes.profile",
            ],
        ),
        sa.CheckConstraint(
            "classification IN ('FICTIONAL', 'AUTHENTIC')",
            name="ck_lane_econ_classification",
        ),
        sa.CheckConstraint(
            "source_schema = 'scenario-result-v2' AND source_field = 'r'",
            name="ck_lane_econ_source_contract",
        ),
        sa.CheckConstraint(
            "btrim(opportunity_id) <> '' AND "
            "result_sha256 ~ '^[0-9a-f]{64}$' AND "
            "overlay_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_lane_econ_provenance",
        ),
        sa.CheckConstraint(
            f"(r_status = 'SAVED' AND r_reason_code IS NULL AND r_text IS NOT NULL AND "
            f"r_text ~ '{_FINITE_DECIMAL_RE}') OR "
            "(r_status = 'NOT_APPLICABLE' AND r_reason_code IN ('NO_FILL', 'NOT_CREATED') "
            "AND r_text IS NULL) OR "
            "(r_status = 'WITHHELD' AND r_reason_code IN ('NOT_APPROVED', 'BOUNDARY_CENSORED') "
            "AND r_text IS NULL) OR "
            "(r_status = 'UNAVAILABLE' AND "
            "r_reason_code IN ('NOT_PERSISTED', 'NOT_RECORDED', 'UNSUPPORTED') "
            "AND r_text IS NULL)",
            name="ck_lane_econ_state_value",
        ),
    )


def downgrade() -> None:
    """Refuse downgrade if any retained SF-514 lane economics overlay rows exist."""
    connection = op.get_bind()
    if connection.get_isolation_level() != "READ COMMITTED":
        raise RuntimeError("Lane economics downgrade requires READ COMMITTED isolation")
    connection.execute(
        sa.text(
            "LOCK TABLE research_qualifications, research_studies, "
            "research_decisions, research_outcomes IN ACCESS EXCLUSIVE MODE"
        )
    )
    connection.execute(
        sa.text(
            "LOCK TABLE research_chart_candles, research_charts, research_chart_lanes, "
            "research_chart_lane_economics IN ACCESS EXCLUSIVE MODE"
        )
    )
    if connection.scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM research_chart_lane_economics)")
    ):
        raise RuntimeError("Research lane economics evidence exists; explicit retirement required")
    op.drop_table("research_chart_lane_economics")
