"""Widen SF-491 gross_modeled_r_total_text to TEXT with exponent decimal check.

Revision ID: 20261231_0016
Revises: 20261229_0015
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261231_0016"
down_revision: str | None = "20261229_0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_FIXED_DECIMAL_RE = r"^[+-]?[0-9]+([.][0-9]+)?$"
_FINITE_DECIMAL_RE = r"^[+-]?[0-9]+([.][0-9]+)?([Ee][+-]?[0-9]+)?$"


def upgrade() -> None:
    """Widen gross_modeled_r_total_text to TEXT and permit finite exponent notation."""
    op.drop_constraint(
        "ck_econ_lane_r_total_text",
        "research_study_economics_lanes",
        type_="check",
    )
    op.alter_column(
        "research_study_economics_lanes",
        "gross_modeled_r_total_text",
        existing_type=sa.String(84),
        type_=sa.Text(),
        existing_nullable=False,
        nullable=False,
    )
    op.create_check_constraint(
        "ck_econ_lane_r_total_text",
        "research_study_economics_lanes",
        f"gross_modeled_r_total_text ~ '{_FINITE_DECIMAL_RE}'",
    )


def downgrade() -> None:
    """Refuse downgrade if any row is incompatible with 0015 VARCHAR(84) fixed-point."""
    connection = op.get_bind()
    if connection.get_isolation_level() != "READ COMMITTED":
        raise RuntimeError("Research economics downgrade requires READ COMMITTED isolation")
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
    has_incompatible = connection.scalar(
        sa.text(
            "SELECT EXISTS ("
            "SELECT 1 FROM research_study_economics_lanes "
            "WHERE char_length(gross_modeled_r_total_text) > 84 "
            f"OR gross_modeled_r_total_text !~ '{_FIXED_DECIMAL_RE}'"
            ")"
        )
    )
    if has_incompatible:
        raise RuntimeError(
            "Incompatible gross_modeled_r_total_text rows exist; explicit retirement required"
        )
    op.drop_constraint(
        "ck_econ_lane_r_total_text",
        "research_study_economics_lanes",
        type_="check",
    )
    op.alter_column(
        "research_study_economics_lanes",
        "gross_modeled_r_total_text",
        existing_type=sa.Text(),
        type_=sa.String(84),
        existing_nullable=False,
        nullable=False,
    )
    op.create_check_constraint(
        "ck_econ_lane_r_total_text",
        "research_study_economics_lanes",
        f"gross_modeled_r_total_text ~ '{_FIXED_DECIMAL_RE}'",
    )
