from __future__ import annotations

import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from threading import Event
from time import monotonic, sleep

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session

from alembic import command
from signalforge.domain.decision_facts import StrategyDecisionFact
from signalforge.domain.ids import ConfigId, InstrumentId, RunId
from signalforge.domain.indicators import IndicatorRequirements, RsiRequirement
from signalforge.domain.market import CandleQuality, CompletedCandle
from signalforge.domain.money import Price
from signalforge.domain.provenance import RunIdentity, StrategyIdentity
from signalforge.domain.time import CandleInterval
from signalforge.explorer.contracts import IS_END, IS_START
from signalforge.explorer.scope import LANES
from signalforge.persistence.mappers import indicator_checkpoint_record_from_state
from signalforge.persistence.models import (
    PRICE_PRECISION,
    PRICE_SCALE,
    Base,
    IndicatorCheckpointRecord,
)
from signalforge.persistence.repositories import (
    PostgresIndicatorCheckpointRepository,
    PostgresRunProvenanceRepository,
    PostgresStrategyDecisionRepository,
)
from signalforge.persistence.research_inventory import (
    _publish_projection,
    import_fictional_projection,
    invalidate_qualification,
    read_inventory,
)
from signalforge.persistence.research_models import decisions, outcomes, qualifications, studies
from signalforge.persistence.research_provenance import StudyProvenance
from signalforge.runtime.indicators import V1_INDICATOR_REQUIREMENTS, IndicatorEngine

EXPECTED_TABLES = {
    "armed_setups",
    "entry_intents",
    "exits",
    "fills",
    "indicator_checkpoints",
    "lifecycle_state",
    "market_input_checkpoints",
    "positions",
    "position_open_outcomes",
    "prepared_indicator_checkpoints",
    "run_prepared_indicator_checkpoints",
    "runs",
    "signals",
    "state_transitions",
    "strategy_configs",
    "strategy_evaluations",
    "trades",
    "trigger_events",
}


@pytest.fixture(scope="module")
def postgres_engine() -> Iterator[Engine]:
    database_url = os.environ.get("DATABASE_URL")
    if database_url is None:
        pytest.skip("DATABASE_URL is required for PostgreSQL migration integration tests")

    url = make_url(database_url)
    # This module intentionally downgrades to base and deletes tables/data.
    # Never allow it to target a workstation or production database.
    if (
        os.environ.get("SIGNALFORGE_DESTRUCTIVE_MIGRATION_TESTS") != "1"
        or url.database != "signalforge_test"
        or url.host not in ("localhost", "127.0.0.1")
    ):
        pytest.fail(
            "Destructive migration tests require the explicit test-only opt-in, "
            "localhost, and the isolated signalforge_test database"
        )
    engine = sa.create_engine(database_url)
    try:
        # Database-owned opt-in is set only by the CI provisioning step.
        # The test runner must never create or repair this marker.
        with engine.connect() as connection:
            marker = connection.execute(
                sa.text(
                    "SELECT description FROM pg_shdescription "
                    "WHERE objoid = (SELECT oid FROM pg_database "
                    "WHERE datname = current_database()) AND classoid = 'pg_database'::regclass"
                )
            ).scalar_one_or_none()
            actual = connection.execute(
                sa.text("SELECT current_database(), current_user")
            ).one()
        if actual[0] != "signalforge_test" or actual[1] != "signalforge":
            pytest.fail("Destructive tests rejected: unexpected database identity or role")
        if marker != "signalforge:disposable-migration-tests:v1":
            pytest.fail("Destructive tests rejected: database is missing disposable marker")
        yield engine
    finally:
        engine.dispose()


def test_orm_metadata_declares_exact_canonical_table_set() -> None:
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_alembic_head_creates_canonical_runtime_schema(postgres_engine: Engine) -> None:
    inspector = sa.inspect(postgres_engine)
    assert EXPECTED_TABLES <= set(inspector.get_table_names())

    signal_pk = inspector.get_pk_constraint("signals")
    assert signal_pk["constrained_columns"] == ["signal_id"]

    evaluation_pk = inspector.get_pk_constraint("strategy_evaluations")
    assert evaluation_pk["constrained_columns"] == [
        "run_id",
        "instrument_id",
        "interval_start",
        "interval_end",
    ]

    signal_columns = {column["name"]: column for column in inspector.get_columns("signals")}
    signal_close_type = signal_columns["signal_close"]["type"]
    assert isinstance(signal_close_type, sa.Numeric)
    assert signal_close_type.precision == PRICE_PRECISION
    assert signal_close_type.scale == PRICE_SCALE

    exit_columns = {column["name"]: column for column in inspector.get_columns("exits")}
    realised_r_type = exit_columns["realised_r"]["type"]
    assert isinstance(realised_r_type, sa.Numeric)
    assert realised_r_type.precision is None
    assert realised_r_type.scale is None

    created_at_type = signal_columns["created_at"]["type"]
    assert isinstance(created_at_type, sa.DateTime)
    assert created_at_type.timezone is True
    run_columns = {column["name"]: column for column in inspector.get_columns("runs")}
    assert run_columns["market_session_policy_id"]["nullable"] is False
    assert run_columns["market_session_policy_version"]["nullable"] is False

    outcome_columns = {
        column["name"]: column for column in inspector.get_columns("position_open_outcomes")
    }
    assert {"signal_id", "decided_at"} <= set(outcome_columns)
    decided_at_type = outcome_columns["decided_at"]["type"]
    assert isinstance(decided_at_type, sa.DateTime)
    assert decided_at_type.timezone is True
    outcome_fks = {
        constraint["name"]: constraint
        for constraint in inspector.get_foreign_keys("position_open_outcomes")
    }
    assert (
        outcome_fks["fk_position_open_outcomes_fill_id_fills"]["options"]["ondelete"] == "RESTRICT"
    )
    assert outcome_fks["fk_position_open_outcomes_signal_id_signals"]["referred_table"] == "signals"


def test_schema_enforces_core_lifecycle_constraints(postgres_engine: Engine) -> None:
    inspector = sa.inspect(postgres_engine)
    trade_checks = {constraint["name"] for constraint in inspector.get_check_constraints("trades")}
    armed_checks = {
        constraint["name"] for constraint in inspector.get_check_constraints("armed_setups")
    }
    assert "ck_trade_close_metadata" in trade_checks
    assert "ck_trade_risk_positive" in trade_checks
    assert "ck_armed_terminal_metadata" in armed_checks
    assert "ck_armed_trigger_order" in armed_checks


def test_initial_migration_is_reversible_and_reproducible(postgres_engine: Engine) -> None:
    config = Config("alembic.ini")
    _clear_downgrade_blockers(postgres_engine)
    command.downgrade(config, "base")
    assert not (EXPECTED_TABLES & set(sa.inspect(postgres_engine).get_table_names()))
    command.upgrade(config, "head")
    assert EXPECTED_TABLES <= set(sa.inspect(postgres_engine).get_table_names())



def test_sf073_upgrades_cleanly_from_previous_head(postgres_engine: Engine) -> None:
    """Prove SF-073 prepared-state tables appear on the real 0007 -> 0008 path."""

    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    command.downgrade(config, "20261004_0007")
    tables = set(sa.inspect(postgres_engine).get_table_names())
    assert "prepared_indicator_checkpoints" not in tables
    assert "run_prepared_indicator_checkpoints" not in tables

    command.upgrade(config, "head")

    tables = set(sa.inspect(postgres_engine).get_table_names())
    assert "prepared_indicator_checkpoints" in tables
    assert "run_prepared_indicator_checkpoints" in tables


def test_sf067_upgrades_cleanly_from_previous_head(postgres_engine: Engine) -> None:
    """Prove the SF-067 table appears on the real 0006 -> 0007 migration path."""

    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    command.downgrade(config, "20261003_0006")
    assert "market_input_checkpoints" not in set(
        sa.inspect(postgres_engine).get_table_names()
    )

    command.upgrade(config, "head")

    assert "market_input_checkpoints" in set(
        sa.inspect(postgres_engine).get_table_names()
    )


def _sf063_run(run_id: str, *, engine_version: str = "engine-v1") -> RunIdentity:
    return RunIdentity(
        run_id=RunId(run_id),
        strategy=StrategyIdentity("intraday_momentum_v1", "1.0.0"),
        config_id=ConfigId("b" * 64),
        config_hash="b" * 64,
        engine_calculation_version=engine_version,
    )


def _sf063_candle(instrument_id: InstrumentId, offset: int) -> CompletedCandle:
    start = datetime(2026, 9, 30, 3, 45, tzinfo=UTC) + timedelta(minutes=5 * offset)
    close = Decimal("100.123456789012345678") + Decimal(offset) / Decimal("1000")
    return CompletedCandle(
        instrument_id=instrument_id,
        interval=CandleInterval.five_minutes(start),
        quality=CandleQuality.VALID,
        open=Price(close),
        high=Price(close + Decimal("0.5")),
        low=Price(close - Decimal("0.5")),
        close=Price(close),
        volume=100 + offset,
        source="sf063-migration-test",
        source_event_count=1,
    )


def _clear_downgrade_blockers(postgres_engine: Engine) -> None:
    """Remove test data that deliberately blocks lossy migration downgrades."""

    tables = set(sa.inspect(postgres_engine).get_table_names())
    with postgres_engine.begin() as connection:
        if "strategy_evaluations" in tables:
            connection.execute(sa.text("DELETE FROM strategy_evaluations"))
        if "indicator_checkpoints" in tables:
            connection.execute(sa.text("DELETE FROM indicator_checkpoints"))


def _reset_migrations(config: Config, postgres_engine: Engine) -> None:
    """Destructively recreate the test schema without weakening downgrade guards."""

    _clear_downgrade_blockers(postgres_engine)
    command.downgrade(config, "base")
    command.upgrade(config, "head")


def test_sf063_upgrade_preserves_0004_v1_checkpoint_and_resume(
    postgres_engine: Engine,
) -> None:
    """Prove a real pre-SF-063 checkpoint survives 0004 -> 0005 and resumes exactly."""

    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    command.downgrade(config, "20260902_0004")
    instrument_id = InstrumentId("NSE:SF063LEGACY")
    run = _sf063_run("sf063-legacy-run")
    source = IndicatorEngine(
        instrument_id,
        run.engine_calculation_version,
        requirements=V1_INDICATOR_REQUIREMENTS,
    )
    for offset in range(40):
        source.update(_sf063_candle(instrument_id, offset))
    state = source.state
    record = indicator_checkpoint_record_from_state(run, state)

    legacy_columns = tuple(
        column.name
        for column in IndicatorCheckpointRecord.__table__.columns
        if column.name not in {"requirements_manifest", "state_payload"}
    )
    column_sql = ", ".join(legacy_columns)
    value_sql = ", ".join(f":{name}" for name in legacy_columns)
    params = {name: getattr(record, name) for name in legacy_columns}

    try:
        with postgres_engine.begin() as connection:
            connection.execute(
                sa.text(
                    "INSERT INTO strategy_configs "
                    "(config_id, strategy_id, strategy_version, config_hash) "
                    "VALUES (:config_id, :strategy_id, :strategy_version, :config_hash)"
                ),
                {
                    "config_id": str(run.config_id),
                    "strategy_id": run.strategy.strategy_id,
                    "strategy_version": run.strategy.strategy_version,
                    "config_hash": run.config_hash,
                },
            )
            connection.execute(
                sa.text(
                    "INSERT INTO runs (run_id, config_id, engine_calculation_version) "
                    "VALUES (:run_id, :config_id, :engine_version)"
                ),
                {
                    "run_id": str(run.run_id),
                    "config_id": str(run.config_id),
                    "engine_version": run.engine_calculation_version,
                },
            )
            connection.execute(
                sa.text(
                    f"INSERT INTO indicator_checkpoints ({column_sql}) "
                    f"VALUES ({value_sql})"
                ),
                params,
            )

        command.upgrade(config, "head")

        with Session(postgres_engine) as session:
            recovered = PostgresIndicatorCheckpointRepository(session).get(
                run.run_id,
                instrument_id,
            )
        assert recovered == state

        next_candle = _sf063_candle(instrument_id, 40)
        expected = source.update(next_candle)
        resumed = IndicatorEngine(
            instrument_id,
            run.engine_calculation_version,
            requirements=V1_INDICATOR_REQUIREMENTS,
            state=recovered,
        )
        actual = resumed.update(next_candle)
        assert actual == expected
        assert resumed.state == source.state
    finally:
        _reset_migrations(config, postgres_engine)


@pytest.mark.parametrize("advance", (False, True))
def test_sf063_downgrade_blocks_generic_only_checkpoint(
    postgres_engine: Engine,
    advance: bool,
) -> None:
    """Do not silently discard empty or populated generic-only state on downgrade."""

    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    run = _sf063_run(f"sf063-rsi-downgrade-{advance}")
    instrument_id = InstrumentId(f"NSE:SF063RSI{int(advance)}")
    engine = IndicatorEngine(
        instrument_id,
        run.engine_calculation_version,
        requirements=IndicatorRequirements.of(RsiRequirement(14)),
    )
    if advance:
        engine.update(_sf063_candle(instrument_id, 0))

    try:
        with Session(postgres_engine) as session:
            PostgresRunProvenanceRepository(session).add(run)
            PostgresIndicatorCheckpointRepository(session).upsert(run, engine.state)
            session.commit()

        with pytest.raises(RuntimeError, match="generic indicator checkpoints"):
            command.downgrade(config, "20260902_0004")
    finally:
        with postgres_engine.begin() as connection:
            connection.execute(sa.text("DELETE FROM indicator_checkpoints"))
        _reset_migrations(config, postgres_engine)


def test_sf063_v1_checkpoint_can_downgrade_to_0004(postgres_engine: Engine) -> None:
    """V1 checkpoints retain the historical columns required by the downgrade."""

    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    run = _sf063_run("sf063-v1-downgrade")
    instrument_id = InstrumentId("NSE:SF063V1")
    engine = IndicatorEngine(
        instrument_id,
        run.engine_calculation_version,
        requirements=V1_INDICATOR_REQUIREMENTS,
    )
    engine.update(_sf063_candle(instrument_id, 0))

    try:
        with Session(postgres_engine) as session:
            PostgresRunProvenanceRepository(session).add(run)
            PostgresIndicatorCheckpointRepository(session).upsert(run, engine.state)
            session.commit()

        command.downgrade(config, "20260902_0004")
        checkpoint_columns = sa.inspect(postgres_engine).get_columns("indicator_checkpoints")
        assert "requirements_manifest" not in {
            column["name"] for column in checkpoint_columns
        }
        command.upgrade(config, "head")
    finally:
        _reset_migrations(config, postgres_engine)



def _sf066_decision(kind: str, *, run_suffix: str) -> tuple[RunIdentity, StrategyDecisionFact]:
    strategy_id = (
        "intraday_momentum_v1"
        if kind == "intraday_momentum_v1.evaluation.v1"
        else "rsi_mean_reversion_v1"
    )
    run = RunIdentity(
        run_id=RunId(f"sf066-{run_suffix}"),
        strategy=StrategyIdentity(strategy_id, "1.0.0"),
        config_id=ConfigId(("c" if strategy_id.startswith("intraday") else "d") * 64),
        config_hash=("c" if strategy_id.startswith("intraday") else "d") * 64,
        engine_calculation_version="engine-v1",
    )
    diagnostics = (
        {
            "adx_passed": True,
            "macd_signal_positive": None,
            "momentum_passed": True,
            "rsi_passed": True,
            "setup_passed": True,
            "trend_passed": True,
        }
        if strategy_id.startswith("intraday")
        else {"rsi14": "29.5", "rsi_ready": True}
    )
    fact = StrategyDecisionFact.create(
        instrument_id=InstrumentId("NSE:SF066"),
        interval=CandleInterval.five_minutes(datetime(2026, 10, 3, 4, 30, tzinfo=UTC)),
        strategy=run.strategy,
        decision_kind=kind,
        qualified=True,
        actionable=True,
        reasons=("qualified", "actionable")
        if strategy_id.startswith("intraday")
        else ("rsi_below_threshold",),
        diagnostics=diagnostics,
    )
    return run, fact


def test_sf066_upgrade_preserves_legacy_v1_evaluation(postgres_engine: Engine) -> None:
    """Upgrade a genuine 0005 V1 row into the generic decision representation."""

    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    command.downgrade(config, "20260930_0005")
    run, expected = _sf066_decision(
        "intraday_momentum_v1.evaluation.v1",
        run_suffix="legacy-upgrade",
    )
    try:
        with postgres_engine.begin() as connection:
            connection.execute(
                sa.text(
                    "INSERT INTO strategy_configs "
                    "(config_id, strategy_id, strategy_version, config_hash) "
                    "VALUES (:config_id, :strategy_id, :strategy_version, :config_hash)"
                ),
                {
                    "config_id": str(run.config_id),
                    "strategy_id": run.strategy.strategy_id,
                    "strategy_version": run.strategy.strategy_version,
                    "config_hash": run.config_hash,
                },
            )
            connection.execute(
                sa.text(
                    "INSERT INTO runs (run_id, config_id, engine_calculation_version) "
                    "VALUES (:run_id, :config_id, :version)"
                ),
                {
                    "run_id": str(run.run_id),
                    "config_id": str(run.config_id),
                    "version": run.engine_calculation_version,
                },
            )
            connection.execute(
                sa.text(
                    "INSERT INTO strategy_evaluations "
                    "(run_id, instrument_id, interval_start, interval_end, "
                    "trend_passed, momentum_passed, rsi_passed, adx_passed, "
                    "macd_signal_positive, setup_passed, qualified, actionable, reasons) "
                    "VALUES (:run_id, :instrument_id, :start, :end, true, true, true, "
                    "true, NULL, true, true, true, CAST(:reasons AS jsonb))"
                ),
                {
                    "run_id": str(run.run_id),
                    "instrument_id": str(expected.instrument_id),
                    "start": expected.interval.start,
                    "end": expected.interval.end,
                    "reasons": '["qualified","actionable"]',
                },
            )

        command.upgrade(config, "head")
        with Session(postgres_engine) as session:
            restored = PostgresStrategyDecisionRepository(session).get(
                run.run_id,
                expected.instrument_id,
                expected.interval,
            )
        assert restored == expected
    finally:
        _reset_migrations(config, postgres_engine)


def test_sf066_reference_decision_blocks_lossy_downgrade(postgres_engine: Engine) -> None:
    """Reject downgrade when a reference decision cannot fit the legacy V1 schema."""

    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    run, fact = _sf066_decision(
        "rsi_mean_reversion_v1.evaluation.v1",
        run_suffix="reference-downgrade",
    )
    try:
        with Session(postgres_engine) as session:
            PostgresRunProvenanceRepository(session).add(run)
            PostgresStrategyDecisionRepository(session).append(run.run_id, fact)
            session.commit()

        with pytest.raises(RuntimeError, match="non-V1 strategy decision facts"):
            command.downgrade(config, "20260930_0005")
    finally:
        with postgres_engine.begin() as connection:
            connection.execute(sa.text("DELETE FROM strategy_evaluations"))
        _reset_migrations(config, postgres_engine)


def test_sf066_generic_v1_decision_downgrades_losslessly(postgres_engine: Engine) -> None:
    """Translate a new generic V1 decision back to the historical V1 columns."""

    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    run, fact = _sf066_decision(
        "intraday_momentum_v1.evaluation.v1",
        run_suffix="v1-downgrade",
    )
    try:
        with Session(postgres_engine) as session:
            PostgresRunProvenanceRepository(session).add(run)
            PostgresStrategyDecisionRepository(session).append(run.run_id, fact)
            session.commit()

        command.downgrade(config, "20260930_0005")
        with postgres_engine.connect() as connection:
            row = connection.execute(
                sa.text(
                    "SELECT trend_passed, momentum_passed, rsi_passed, adx_passed, "
                    "macd_signal_positive, setup_passed "
                    "FROM strategy_evaluations WHERE run_id = :run_id"
                ),
                {"run_id": str(run.run_id)},
            ).mappings().one()
        assert dict(row) == {
            "trend_passed": True,
            "momentum_passed": True,
            "rsi_passed": True,
            "adx_passed": True,
            "macd_signal_positive": None,
            "setup_passed": True,
        }
        command.upgrade(config, "head")
    finally:
        _reset_migrations(config, postgres_engine)



def test_sf089_upgrade_backfills_existing_runs_with_nse_policy(
    postgres_engine: Engine,
) -> None:
    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    command.downgrade(config, "20261006_0008")
    try:
        with postgres_engine.begin() as connection:
            connection.execute(
                sa.text(
                    "INSERT INTO strategy_configs "
                    "(config_id, strategy_id, strategy_version, config_hash) "
                    "VALUES (:config_id, :strategy_id, :strategy_version, :config_hash)"
                ),
                {
                    "config_id": "e" * 64,
                    "strategy_id": "intraday_momentum_v1",
                    "strategy_version": "1.0.0",
                    "config_hash": "e" * 64,
                },
            )
            connection.execute(
                sa.text(
                    "INSERT INTO runs (run_id, config_id, engine_calculation_version) "
                    "VALUES (:run_id, :config_id, :version)"
                ),
                {
                    "run_id": "sf089-pre-policy-run",
                    "config_id": "e" * 64,
                    "version": "engine-v1",
                },
            )

        command.upgrade(config, "head")

        with postgres_engine.connect() as connection:
            row = connection.execute(
                sa.text(
                    "SELECT market_session_policy_id, market_session_policy_version "
                    "FROM runs WHERE run_id = :run_id"
                ),
                {"run_id": "sf089-pre-policy-run"},
            ).mappings().one()

        assert dict(row) == {
            "market_session_policy_id": "nse_intraday",
            "market_session_policy_version": "1.0.0",
        }
    finally:
        _reset_migrations(config, postgres_engine)


def test_sf095_indicator_checkpoint_schema_matches_metadata(postgres_engine: Engine) -> None:
    """The migrated schema matches the canonical checkpoint width and checks."""
    from sqlalchemy import String

    inspector = sa.inspect(postgres_engine)
    columns = {item["name"]: item for item in inspector.get_columns("indicator_checkpoints")}
    column_type = columns["continuity_state"]["type"]
    assert isinstance(column_type, String)
    assert column_type.length == 64

    checks = {
        item["name"]: item["sqltext"]
        for item in inspector.get_check_constraints("indicator_checkpoints")
    }
    assert "ck_indicator_interval_presence" in checks
    assert "completed_candle_count" in checks["ck_indicator_interval_presence"]
    assert "last_interval_start" in checks["ck_indicator_interval_presence"]
    assert "last_interval_end" in checks["ck_indicator_interval_presence"]

    metadata_checks = {
        constraint.name
        for constraint in IndicatorCheckpointRecord.__table__.constraints
        if isinstance(constraint, sa.CheckConstraint)
    }
    assert "ck_indicator_interval_presence" in metadata_checks


def test_sf095_existing_rows_survive_width_upgrade(postgres_engine: Engine) -> None:
    """Migrating from 0009 does not rewrite or discard existing run/trade records."""
    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    command.downgrade(config, "20261101_0009")
    try:
        with postgres_engine.begin() as connection:
            connection.execute(
                sa.text(
                    "INSERT INTO strategy_configs "
                    "(config_id, strategy_id, strategy_version, config_hash) "
                    "VALUES (:config, :strategy, :version, :hash)"
                ),
                {
                    "config": "sf095-preservation-config",
                    "strategy": "intraday_momentum_v1",
                    "version": "1.0.0",
                    "hash": "f" * 64,
                },
            )
            connection.execute(
                sa.text(
                    "INSERT INTO runs "
                    "(run_id, config_id, engine_calculation_version, "
                    "market_session_policy_id, market_session_policy_version) "
                    "VALUES (:run, :config, 'engine-v1', 'nse_intraday', '1.0.0')"
                ),
                {"run": "sf095-preservation-run", "config": "sf095-preservation-config"},
            )

        # A real pre-upgrade checkpoint must survive the width change intact.
        # Write this row at 0009, where continuity_state is VARCHAR(32).
        with postgres_engine.begin() as connection:
            connection.execute(
                sa.text(
                    "INSERT INTO indicator_checkpoints "
                    "(run_id, instrument_id, calculation_version, continuity_state, "
                    "completed_candle_count) "
                    "VALUES ('sf095-preservation-run', 'NSE:SF095', 'engine-v1', "
                    "'healthy', 0)"
                )
            )
            before_checkpoint = dict(
                connection.execute(
                    sa.text(
                        "SELECT * FROM indicator_checkpoints "
                        "WHERE run_id = 'sf095-preservation-run'"
                    )
                ).mappings().one()
            )

        # Persist a representative, FK-complete open trade at revision 0009.
        # Its immutable signal/trigger/intent/fill chain must remain unchanged.
        with postgres_engine.begin() as connection:
            tables = Base.metadata.tables
            stamp = datetime(2026, 10, 1, 4, 0, tzinfo=UTC)
            finish = stamp + timedelta(minutes=5)
            common = {
                "run_id": "sf095-preservation-run",
                "instrument_id": "NSE:SF095",
            }
            connection.execute(
                sa.insert(tables["signals"]).values(
                    signal_id="sf095-preservation-signal",
                    **common,
                    interval_start=stamp,
                    interval_end=finish,
                    signal_close=Decimal("100"),
                    signal_low=Decimal("99"),
                    created_at=finish,
                )
            )
            connection.execute(
                sa.insert(tables["trigger_events"]).values(
                    trigger_event_id="sf095-preservation-trigger",
                    signal_id="sf095-preservation-signal",
                    **common,
                    reference_price=Decimal("100"),
                    observed_price=Decimal("100.10"),
                    observed_at=finish,
                )
            )
            connection.execute(
                sa.insert(tables["entry_intents"]).values(
                    entry_intent_id="sf095-preservation-intent",
                    trigger_event_id="sf095-preservation-trigger",
                    signal_id="sf095-preservation-signal",
                    **common,
                    reference_price=Decimal("100.10"),
                    quantity=1,
                    execution_mode="paper",
                    created_at=finish,
                )
            )
            connection.execute(
                sa.insert(tables["fills"]).values(
                    fill_id="sf095-preservation-fill",
                    entry_intent_id="sf095-preservation-intent",
                    trigger_event_id="sf095-preservation-trigger",
                    signal_id="sf095-preservation-signal",
                    **common,
                    reference_price=Decimal("100.10"),
                    fill_price=Decimal("100.10"),
                    quantity=1,
                    execution_mode="paper",
                    filled_at=finish,
                )
            )
            connection.execute(
                sa.insert(tables["trades"]).values(
                    trade_id="sf095-preservation-trade",
                    entry_fill_id="sf095-preservation-fill",
                    signal_id="sf095-preservation-signal",
                    **common,
                    entry_price=Decimal("100.10"),
                    stop_price=Decimal("99"),
                    raw_target_price=Decimal("101.75"),
                    tradable_target_price=Decimal("101.80"),
                    risk_per_share=Decimal("1.10"),
                    quantity=1,
                    opened_at=finish,
                    state="open",
                )
            )
            before_trade = dict(
                connection.execute(
                    sa.text("SELECT * FROM trades WHERE trade_id = 'sf095-preservation-trade'")
                ).mappings().one()
            )

        command.upgrade(config, "head")
        with postgres_engine.connect() as connection:
            restored_trade = dict(
                connection.execute(
                    sa.text("SELECT * FROM trades WHERE trade_id = 'sf095-preservation-trade'")
                ).mappings().one()
            )
            assert restored_trade == before_trade
            restored_checkpoint = dict(
                connection.execute(
                    sa.text(
                        "SELECT * FROM indicator_checkpoints "
                        "WHERE run_id = 'sf095-preservation-run'"
                    )
                ).mappings().one()
            )
            assert restored_checkpoint == before_checkpoint
            row = connection.execute(
                sa.text(
                    "SELECT run_id, market_session_policy_id "
                    "FROM runs WHERE run_id = 'sf095-preservation-run'"
                )
            ).one()
            assert tuple(row) == ("sf095-preservation-run", "nse_intraday")

        command.check(config)
    finally:
        _reset_migrations(config, postgres_engine)


def test_sf095_interval_presence_check_rejects_invalid_records(
    postgres_engine: Engine,
) -> None:
    """Exercise the database CHECK rather than simply inspecting its SQL."""
    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    try:
        with postgres_engine.begin() as connection:
            connection.execute(
                sa.text(
                    "INSERT INTO strategy_configs "
                    "(config_id, strategy_id, strategy_version, config_hash) "
                    "VALUES ('sf095-check-config', 'intraday_momentum_v1', "
                    "'1.0.0', :hash)"
                ),
                {"hash": "a" * 64},
            )
            connection.execute(
                sa.text(
                    "INSERT INTO runs "
                    "(run_id, config_id, engine_calculation_version, "
                    "market_session_policy_id, market_session_policy_version) "
                    "VALUES ('sf095-check-run', 'sf095-check-config', "
                    "'engine-v1', 'nse_intraday', '1.0.0')"
                )
            )
            statement = sa.text(
                "INSERT INTO indicator_checkpoints "
                "(run_id, instrument_id, calculation_version, continuity_state, "
                "completed_candle_count, last_interval_start, last_interval_end) "
                "VALUES ('sf095-check-run', :instrument, 'engine-v1', "
                "'healthy', :count, :start, :end)"
            )
            start = datetime(2026, 10, 1, 4, 0, tzinfo=UTC)
            end = start + timedelta(minutes=5)
            for instrument, count, begin, finish in (
                ("NSE:VALID0", 0, None, None),
                ("NSE:VALID1", 1, start, end),
            ):
                connection.execute(
                    statement,
                    {"instrument": instrument, "count": count,
                     "start": begin, "end": finish},
                )
            for instrument, count, begin, finish in (
                ("NSE:INVALID0", 0, start, end),
                ("NSE:INVALID1", 1, None, None),
                ("NSE:INVALID2", 1, start, start),
                ("NSE:INVALID3", 1, end, start),
            ):
                with pytest.raises(sa.exc.IntegrityError):
                    with connection.begin_nested():
                        connection.execute(
                            statement,
                            {"instrument": instrument, "count": count,
                             "start": begin, "end": finish},
                        )
    finally:
        _reset_migrations(config, postgres_engine)


def test_sf335_research_schema_upgrade_and_downgrade(postgres_engine: Engine) -> None:
    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    research = {
        "research_qualifications", "research_studies", "research_decisions",
        "research_outcomes",
    }
    assert research <= set(sa.inspect(postgres_engine).get_table_names())
    command.downgrade(config, "20261101_0010")
    assert not research & set(sa.inspect(postgres_engine).get_table_names())
    assert EXPECTED_TABLES <= set(sa.inspect(postgres_engine).get_table_names())
    command.upgrade(config, "head")
    assert research <= set(sa.inspect(postgres_engine).get_table_names())


def test_sf335_populated_research_refuses_downgrade(postgres_engine: Engine) -> None:
    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    # Committed fictional marker is necessary: Alembic uses another connection.
    with postgres_engine.begin() as connection:
        connection.execute(sa.text(
            "INSERT INTO research_qualifications (qualification_id, valid) VALUES (:id, true)"
        ), {"id": "f" * 64})
    try:
        with pytest.raises(RuntimeError, match="Research projection exists"):
            command.downgrade(config, "20261101_0010")
        with postgres_engine.connect() as connection:
            assert connection.scalar(sa.text("SELECT version_num FROM alembic_version")) == (
                "20261216_0013"
            )
            assert connection.scalar(sa.text(
                "SELECT count(*) FROM research_qualifications WHERE qualification_id = :id"
            ), {"id": "f" * 64}) == 1
    finally:
        with postgres_engine.begin() as connection:
            connection.execute(sa.text(
                "DELETE FROM research_qualifications WHERE qualification_id = :id"
            ), {"id": "f" * 64})


def test_sf364_concurrent_publication_refuses_downgrade(postgres_engine: Engine) -> None:
    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    study_id, qualification_id = "d" * 64, "e" * 64
    key = (IS_START + timedelta(minutes=5)).isoformat()
    rows = tuple(sorted((key, path, profile, "STOP") for path, profile in LANES))
    started = Event()
    migration_pid: list[int] = []

    def capture_pid(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("LOCK TABLE research_qualifications"):
            migration_pid.append(conn.connection.driver_connection.info.backend_pid)
            # Bound the test even if lock ordering regresses.
            cursor.execute("SET LOCAL lock_timeout = '20s'")
            started.set()

    def downgrade():
        command.downgrade(config, "20261101_0010")

    # Alembic creates its own engine. Observe its actual backend waiting on
    # the publisher through pg_blocking_pids, not a timing-based sleep.
    # The event listener applies to all Connection instances, including Alembic.
    sa.event.listen(Engine, "before_cursor_execute", capture_pid)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            with postgres_engine.connect() as publisher:
                tx = publisher.begin()
                try:
                    publisher_pid = publisher.scalar(sa.text("SELECT pg_backend_pid()"))
                    assert import_fictional_projection(
                        publisher, study_id, qualification_id, rows,
                    )
                    future = pool.submit(downgrade)
                    assert started.wait(timeout=10), "downgrade did not reach lock"
                    deadline = monotonic() + 10
                    with postgres_engine.connect() as observer:
                        while True:
                            blocked = observer.scalar(sa.text(
                                "SELECT :publisher = ANY(pg_blocking_pids(:migration))"
                            ), {"publisher": publisher_pid, "migration": migration_pid[0]})
                            if blocked:
                                break
                            assert not future.done(), "downgrade finished before publication"
                            assert monotonic() < deadline, "downgrade did not wait for publisher"
                            sleep(0.02)
                    tx.commit()
                finally:
                    if tx.is_active:
                        tx.rollback()
            with pytest.raises(RuntimeError, match="Research projection exists"):
                future.result(timeout=15)
        with postgres_engine.connect() as reader:
            assert reader.scalar(sa.text("SELECT version_num FROM alembic_version")) == (
                "20261216_0013"
            )
            assert read_inventory(reader, study_id)["unique_actionable"] == 1
            assert reader.scalar(sa.select(sa.func.count()).select_from(outcomes).where(
                outcomes.c.study_id == study_id,
            )) == 4
    finally:
        sa.event.remove(Engine, "before_cursor_execute", capture_pid)
        # Only remove this test's fictional rows, in child-first order.
        with postgres_engine.begin() as cleanup:
            if sa.inspect(cleanup).has_table("research_qualifications"):
                for table in (outcomes, decisions, studies):
                    cleanup.execute(table.delete().where(table.c.study_id == study_id))
                cleanup.execute(qualifications.delete().where(
                    qualifications.c.qualification_id == qualification_id,
                ))
        # Keep later tests isolated even if the regression destroys the schema.
        command.upgrade(config, "head")


def test_sf364_downgrade_rejects_transaction_wide_snapshot(
    postgres_engine: Engine,
) -> None:
    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    # Set isolation on the actual Alembic connection before its first SQL.
    # Do not change the database defaults or other test connections.
    def on_connect(conn):
        conn.execution_options(isolation_level="REPEATABLE READ")

    sa.event.listen(Engine, "engine_connect", on_connect)
    try:
        with pytest.raises(RuntimeError, match="requires READ COMMITTED"):
            command.downgrade(config, "20261101_0010")
    finally:
        sa.event.remove(Engine, "engine_connect", on_connect)
    with postgres_engine.connect() as reader:
        assert reader.scalar(sa.text("SELECT version_num FROM alembic_version")) == (
            "20261216_0013"
        )


def test_sf365_invalidated_authentic_study_refuses_provenance_downgrade(
    postgres_engine: Engine,
) -> None:
    """A committed invalidated study must retain all provenance and rows."""
    config = Config("alembic.ini")
    _reset_migrations(config, postgres_engine)
    provenance = StudyProvenance.model_validate({
        "qualification_id": "b" * 64, "dataset_id": "fictional-migration-test",
        "status_authority_sha256": "5" * 64,
        "source_content_hash": "c" * 64, "source_diagnostic_id": "d" * 64,
        "original_audit_sha256": "e" * 64, "matrix_sha256": "f" * 64,
        "strategy_id": "btc_momentum_baseline_v0", "strategy_version": "0.1.0-experimental",
        "config_hash": "a" * 64, "engine_calculation_version": "engine-v1",
        "producer_revision": "1" * 40, "verifier_revision": "1" * 40,
        "is_start": IS_START.isoformat(), "is_end": IS_END.isoformat(),
        "lanes": [
            {"path": path, "profile": profile, "run_id": f"{index:064x}",
             "result_sha256": "2" * 64, "oracle_sha256": "3" * 64,
             "custody_sha256": "4" * 64}
            for index, (path, profile) in enumerate(sorted(LANES))
        ],
    })
    sid, qid = provenance.study_id(), provenance.qualification_id
    key = (IS_START + timedelta(minutes=5)).isoformat()
    rows = tuple(sorted((key, path, profile, "STOP") for path, profile in LANES))

    def snapshot(connection):
        return {
            table.name: [dict(row) for row in connection.execute(
                sa.select(table).where(
                    table.c.qualification_id == qid if table is qualifications
                    else table.c.study_id == sid,
                ).order_by(*table.primary_key.columns)
            ).mappings()]
            for table in (qualifications, studies, decisions, outcomes)
        }

    try:
        with postgres_engine.begin() as connection:
            assert _publish_projection(connection, sid, qid, rows, provenance)
            invalidate_qualification(connection, qid)
        with postgres_engine.connect() as reader:
            before = snapshot(reader)
            assert before[studies.name][0]["classification"] == "AUTHENTIC"
            assert before[studies.name][0]["provenance"] == provenance.canonical()
            assert before[qualifications.name][0]["valid"] is False
            assert [len(before[t.name]) for t in (
                qualifications, studies, decisions, outcomes,
            )] == [1, 1, 1, 4]
        with pytest.raises(RuntimeError, match="Research provenance exists"):
            command.downgrade(config, "20261212_0011")
        with postgres_engine.connect() as reader:
            assert reader.scalar(sa.text("SELECT version_num FROM alembic_version")) == (
                "20261216_0013"
            )
            assert snapshot(reader) == before
    finally:
        # Restore schema before cleanup even if a broken downgrade succeeds.
        command.upgrade(config, "head")
        with postgres_engine.begin() as cleanup:
            for table in (outcomes, decisions, studies):
                cleanup.execute(table.delete().where(table.c.study_id == sid))
            cleanup.execute(qualifications.delete().where(
                qualifications.c.qualification_id == qid,
            ))
