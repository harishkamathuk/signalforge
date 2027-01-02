"""Private research projection metadata, separate from authoritative runtime state."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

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
    sa.Column("classification", sa.String(16), nullable=False, server_default="FICTIONAL"),
    sa.Column("provenance", sa.Text, nullable=True),
    sa.Column("provenance_sha256", sa.String(64), nullable=True),
    sa.CheckConstraint(
        "(classification = 'FICTIONAL' AND provenance IS NULL AND provenance_sha256 IS NULL) OR "
        "(classification = 'AUTHENTIC' AND provenance IS NOT NULL AND "
        "provenance_sha256 IS NOT NULL AND "
        "provenance_sha256 ~ '^[0-9a-f]{64}$' AND octet_length(provenance) <= 16384)",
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

# SF367: exact lexemes accompany unrounded numeric coordinates. These are
# bounded, immutable inspection projections, not a market-data ingestion API.
chart_candles = sa.Table(
    "research_chart_candles", metadata,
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

charts = sa.Table(
    "research_charts", metadata,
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
        "context_start <= decision_end - INTERVAL '5 minutes' AND decision_end < context_end AND "
        "extract(epoch from context_end - context_start) = candle_count * 60 AND "
        "mod(extract(epoch from context_start), 60) = 0", name="ck_chart_context",
    ),
    sa.CheckConstraint(
        "octet_length(units::text) <= 16384 AND octet_length(decision::text) <= 16384 "
        "AND octet_length(binding::text) <= 16384", name="ck_chart_json_bounds",
    ),
)

chart_lanes = sa.Table(
    "research_chart_lanes", metadata,
    sa.Column("study_id", sa.String(64), primary_key=True),
    sa.Column("decision_end", sa.DateTime(timezone=True), primary_key=True),
    sa.Column("path", sa.String(32), primary_key=True),
    sa.Column("profile", sa.String(32), primary_key=True),
    sa.Column("category", sa.String(16), nullable=False),
    sa.Column("lane", JSONB, nullable=False),
    sa.ForeignKeyConstraint(
        ["study_id", "decision_end"], ["research_charts.study_id", "research_charts.decision_end"],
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

# SF-491: verified V3 IS-only aggregate economics (report-level + 4 separate lanes).
economics_reports = sa.Table(
    "research_study_economics_reports", metadata,
    sa.Column(
        "study_id", sa.String(64), sa.ForeignKey("research_studies.study_id"), primary_key=True,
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

economics_lanes = sa.Table(
    "research_study_economics_lanes", metadata,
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
    sa.Column("gross_modeled_r_total_text", sa.Text, nullable=False),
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
        "gross_modeled_r_total_text ~ '^[+-]?[0-9]+([.][0-9]+)?([Ee][+-]?[0-9]+)?$'",
        name="ck_econ_lane_r_total_text",
    ),
    sa.CheckConstraint(
        "lane_sha256 ~ '^[0-9a-f]{64}$'",
        name="ck_econ_lane_digest",
    ),
)

# SF-514 (D-ECON-1-R1): additive, independently digest-bound decision-level lane R overlay.
chart_lane_economics = sa.Table(
    "research_chart_lane_economics", metadata,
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
    sa.Column("r_text", sa.Text, nullable=True),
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
        "(r_status = 'SAVED' AND r_reason_code IS NULL AND r_text IS NOT NULL AND "
        "r_text ~ '^[+-]?[0-9]+([.][0-9]+)?([Ee][+-]?[0-9]+)?$') OR "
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
