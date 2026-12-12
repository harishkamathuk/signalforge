"""Bind authenticated research provenance without altering operational tables.

Revision ID: 20261212_0012
Revises: 20261212_0011
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261212_0012"
down_revision: str | None = "20261212_0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add optional provenance; old fictional rows remain distinguishable."""
    op.add_column("research_studies", sa.Column(
        "classification", sa.String(16), nullable=False, server_default="FICTIONAL",
    ))
    op.add_column("research_studies", sa.Column("provenance", sa.Text, nullable=True))
    op.add_column("research_studies", sa.Column("provenance_sha256", sa.String(64), nullable=True))
    op.create_check_constraint(
        "ck_research_provenance_pair", "research_studies",
        "(classification = 'FICTIONAL' AND provenance IS NULL AND provenance_sha256 IS NULL) OR "
        "(classification = 'AUTHENTIC' AND provenance IS NOT NULL AND "
        "provenance_sha256 IS NOT NULL AND "
        "provenance_sha256 ~ '^[0-9a-f]{64}$' AND octet_length(provenance) <= 16384)",
    )


def downgrade() -> None:
    """Refuse to discard any authentic provenance, including invalidated studies."""
    connection = op.get_bind()
    if connection.get_isolation_level() != "READ COMMITTED":
        raise RuntimeError("Research downgrade requires READ COMMITTED isolation")
    # Lock before checking so a concurrent publication cannot lose provenance.
    connection.execute(sa.text(
        "LOCK TABLE research_qualifications, research_studies, "
        "research_decisions, research_outcomes IN ACCESS EXCLUSIVE MODE"
    ))
    if connection.scalar(sa.text(
        "SELECT EXISTS (SELECT 1 FROM research_studies WHERE classification <> 'FICTIONAL')"
    )):
        raise RuntimeError("Research provenance exists; retire it explicitly")
    op.drop_constraint("ck_research_provenance_pair", "research_studies", type_="check")
    op.drop_column("research_studies", "provenance_sha256")
    op.drop_column("research_studies", "provenance")
    op.drop_column("research_studies", "classification")
