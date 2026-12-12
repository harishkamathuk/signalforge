"""Create isolated research projection tables without altering runtime tables.

Revision ID: 20261212_0011
Revises: 20261101_0010
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261212_0011"
down_revision: str | None = "20261101_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the bounded first-study research schema."""
    op.create_table(
        "research_qualifications",
        sa.Column("qualification_id", sa.String(64), primary_key=True),
        sa.Column("valid", sa.Boolean, nullable=False),
        sa.CheckConstraint("qualification_id ~ '^[0-9a-f]{64}$'", name="ck_research_qual_id"),
    )
    op.create_table(
        "research_studies",
        sa.Column("study_id", sa.String(64), primary_key=True),
        sa.Column("qualification_id", sa.String(64),
                  sa.ForeignKey("research_qualifications.qualification_id"), nullable=False),
        sa.Column("projection_sha256", sa.String(64), nullable=False),
        sa.Column("decision_count", sa.Integer, nullable=False),
        sa.CheckConstraint("study_id ~ '^[0-9a-f]{64}$'", name="ck_research_study_id"),
        sa.CheckConstraint("projection_sha256 ~ '^[0-9a-f]{64}$'", name="ck_research_projection"),
        sa.CheckConstraint("decision_count >= 0", name="ck_research_decision_count"),
    )
    op.create_table(
        "research_decisions",
        sa.Column("study_id", sa.String(64), sa.ForeignKey("research_studies.study_id"),
                  primary_key=True),
        sa.Column("decision_end", sa.DateTime(timezone=True), primary_key=True),
        sa.CheckConstraint(
            "decision_end > TIMESTAMPTZ '2025-10-31 00:00:00+00' AND "
            "decision_end <= TIMESTAMPTZ '2026-07-01 00:00:00+00' AND "
            "mod(extract(epoch from decision_end), 300) = 0",
            name="ck_research_decision_is_grid",
        ),
    )
    op.create_table(
        "research_outcomes",
        sa.Column("study_id", sa.String(64), primary_key=True),
        sa.Column("decision_end", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("path", sa.String(32), primary_key=True),
        sa.Column("profile", sa.String(32), primary_key=True),
        sa.Column("category", sa.String(16), nullable=False),
        sa.ForeignKeyConstraint(
            ["study_id", "decision_end"],
            ["research_decisions.study_id", "research_decisions.decision_end"],
        ),
        sa.CheckConstraint("path IN ('BTC_OHLC_PATH_V1', 'BTC_OLHC_PATH_V1')",
                           name="ck_research_path"),
        sa.CheckConstraint("profile IN ('REFERENCE_RAW', 'ADVERSE_RAW')",
                           name="ck_research_profile"),
        sa.CheckConstraint(
            "category IN ('BLOCKED', 'TARGET', 'STOP', 'EXPIRED', 'CENSORED', 'UNSUPPORTED')",
            name="ck_research_category",
        ),
        sa.CheckConstraint(
            "decision_end < TIMESTAMPTZ '2026-07-01 00:00:00+00' OR "
            "category IN ('BLOCKED', 'CENSORED')",
            name="ck_research_split_category",
        ),
    )
    op.create_index("ix_research_outcome_filter", "research_outcomes",
                    ["study_id", "path", "profile", "category", "decision_end"])


def downgrade() -> None:
    """Refuse to discard persisted research during a schema downgrade."""
    connection = op.get_bind()
    # A transaction-wide snapshot established before lock acquisition could
    # miss a publisher that commits while we wait. Require a fresh statement
    # snapshot for the post-lock emptiness check.
    if connection.get_isolation_level() != "READ COMMITTED":
        raise RuntimeError("Research downgrade requires READ COMMITTED isolation")
    # Serialize against publication before inspecting emptiness. Parent-first
    # order matches the importer; locks survive until the migration commits.
    connection.execute(sa.text(
        "LOCK TABLE research_qualifications, research_studies, "
        "research_decisions, research_outcomes IN ACCESS EXCLUSIVE MODE"
    ))
    if connection.execute(sa.text(
        "SELECT EXISTS (SELECT 1 FROM research_qualifications)"
    )).scalar_one():
        raise RuntimeError("Research projection exists; back up and retire it explicitly")
    op.drop_table("research_outcomes")
    op.drop_table("research_decisions")
    op.drop_table("research_studies")
    op.drop_table("research_qualifications")
