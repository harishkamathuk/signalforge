"""Private research projection metadata, separate from authoritative runtime state."""

import sqlalchemy as sa

metadata = sa.MetaData()

qualifications = sa.Table(
    "research_qualifications", metadata,
    sa.Column("qualification_id", sa.String(64), primary_key=True),
    sa.Column("valid", sa.Boolean, nullable=False),
    sa.CheckConstraint("qualification_id ~ '^[0-9a-f]{64}$'", name="ck_research_qual_id"),
)

studies = sa.Table(
    "research_studies", metadata,
    sa.Column("study_id", sa.String(64), primary_key=True),
    sa.Column("qualification_id", sa.String(64),
              sa.ForeignKey("research_qualifications.qualification_id"), nullable=False),
    sa.Column("projection_sha256", sa.String(64), nullable=False),
    sa.Column("decision_count", sa.Integer, nullable=False),
    sa.Column("provenance", sa.Text, nullable=True),
    sa.Column("provenance_sha256", sa.String(64), nullable=True),
    sa.CheckConstraint(
        "(provenance IS NULL AND provenance_sha256 IS NULL) OR "
        "(provenance IS NOT NULL AND provenance_sha256 IS NOT NULL AND "
        "provenance_sha256 ~ '^[0-9a-f]{64}
    sa.CheckConstraint("study_id ~ '^[0-9a-f]{64}$'", name="ck_research_study_id"),
    sa.CheckConstraint("projection_sha256 ~ '^[0-9a-f]{64}$'", name="ck_research_projection"),
    sa.CheckConstraint("decision_count >= 0", name="ck_research_decision_count"),
)

decisions = sa.Table(
    "research_decisions", metadata,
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

outcomes = sa.Table(
    "research_outcomes", metadata,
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

sa.Index("ix_research_outcome_filter", outcomes.c.study_id, outcomes.c.path,
         outcomes.c.profile, outcomes.c.category, outcomes.c.decision_end)
 AND octet_length(provenance) <= 16384)",
        name="ck_research_provenance_pair",
    ),
    sa.CheckConstraint("study_id ~ '^[0-9a-f]{64}$'", name="ck_research_study_id"),
    sa.CheckConstraint("projection_sha256 ~ '^[0-9a-f]{64}$'", name="ck_research_projection"),
    sa.CheckConstraint("decision_count >= 0", name="ck_research_decision_count"),
)

decisions = sa.Table(
    "research_decisions", metadata,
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

outcomes = sa.Table(
    "research_outcomes", metadata,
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

sa.Index("ix_research_outcome_filter", outcomes.c.study_id, outcomes.c.path,
         outcomes.c.profile, outcomes.c.category, outcomes.c.decision_end)
