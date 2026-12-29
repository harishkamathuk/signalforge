"""Disposable PostgreSQL integration tests for SF-491 V3 economics & ResearchAPI."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import secrets
from datetime import timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy.engine import Engine, make_url

from alembic import command
from signalforge.explorer.contracts import IS_END, IS_START
from signalforge.explorer.research_api import ResearchAPI
from signalforge.explorer.scope import LANES
from signalforge.persistence.research_economics import (
    ABSENT_FROM_V3_MARKER,
    ABSENT_V3_FIELDS,
    ECONOMICS_SCHEMA,
    PER_TRADE_R_WITHHELD,
    import_v3_economics,
    import_v3_economics_files,
    parse_v3_economics_bundle,
)
from signalforge.persistence.research_inventory import (
    Projection,
    _inventory,
    import_fictional_projection,
    invalidate_qualification,
)
from signalforge.persistence.research_models import (
    decisions,
    economics_lanes,
    economics_reports,
    outcomes,
    qualifications,
    studies,
)
from tests.unit.persistence.test_sf491_economics import make_fictional_v3_report

ROOT = Path(__file__).resolve().parents[3]


def _disposable_engine() -> Engine:
    url = os.environ.get("DATABASE_URL")
    if url is None:
        pytest.skip("DATABASE_URL required for PostgreSQL integration")
    parsed = make_url(url)
    assert parsed.database == "signalforge_test"
    assert parsed.host in ("localhost", "127.0.0.1")
    assert os.environ.get("SIGNALFORGE_DESTRUCTIVE_MIGRATION_TESTS") == "1"
    engine = sa.create_engine(url)
    with engine.begin() as conn:
        assert conn.execute(sa.text("SELECT current_database(), current_user")).one() == (
            "signalforge_test",
            "signalforge",
        )
        assert (
            conn.scalar(
                sa.text(
                    "SELECT description FROM pg_shdescription WHERE objoid = "
                    "(SELECT oid FROM pg_database WHERE datname = current_database()) "
                    "AND classoid = 'pg_database'::regclass"
                )
            )
            == "signalforge:disposable-migration-tests:v1"
        )
    return engine


def _sample_projection() -> tuple[Projection, list[str]]:
    keys = [
        (IS_START + timedelta(minutes=5)).isoformat(),
        (IS_START + timedelta(minutes=10)).isoformat(),
        IS_END.isoformat(),
    ]
    rows: list[tuple[str, str, str, str]] = []
    for path, profile in sorted(LANES):
        rows.append((keys[0], path, profile, "TARGET"))
        rows.append((keys[1], path, profile, "BLOCKED"))
        rows.append((keys[2], path, profile, "CENSORED"))
    return tuple(sorted(rows)), keys


def _cleanup_study(engine: Engine, study_id: str, qualification_id: str) -> None:
    with engine.begin() as conn:
        conn.execute(sa.delete(economics_lanes).where(economics_lanes.c.study_id == study_id))
        conn.execute(sa.delete(economics_reports).where(economics_reports.c.study_id == study_id))
        conn.execute(sa.delete(outcomes).where(outcomes.c.study_id == study_id))
        conn.execute(sa.delete(decisions).where(decisions.c.study_id == study_id))
        conn.execute(sa.delete(studies).where(studies.c.study_id == study_id))
        conn.execute(
            sa.delete(qualifications).where(qualifications.c.qualification_id == qualification_id)
        )


def test_sf491_alembic_0015_downgrade_and_upgrade_round_trip() -> None:
    engine = _disposable_engine()
    try:
        cfg = Config(str(ROOT / "alembic.ini"))
        command.upgrade(cfg, "head")
        tables_head = set(sa.inspect(engine).get_table_names())
        assert "research_study_economics_reports" in tables_head
        assert "research_study_economics_lanes" in tables_head

        command.downgrade(cfg, "20261228_0014")
        tables_prev = set(sa.inspect(engine).get_table_names())
        assert "research_study_economics_reports" not in tables_prev
        assert "research_study_economics_lanes" not in tables_prev

        command.upgrade(cfg, "head")
        tables_restored = set(sa.inspect(engine).get_table_names())
        assert "research_study_economics_reports" in tables_restored
        assert "research_study_economics_lanes" in tables_restored
    finally:
        engine.dispose()


def test_sf491_economics_import_api_fidelity_revocation_and_tamper(tmp_path: Path) -> None:
    engine = _disposable_engine()
    study_id = secrets.token_hex(32)
    qualification_id = secrets.token_hex(32)
    rows, keys = _sample_projection()

    try:
        import_fictional_projection(engine, study_id, qualification_id, rows)
        api = ResearchAPI(engine, "sf491-study", fictional_id=study_id)

        # 1. Before economics import: truthful UNAVAILABLE / NOT_PERSISTED; inventory unchanged.
        status, body = api.request("/v1/studies/sf491-study/economics")
        assert status == 200
        payload = json.loads(body)
        assert payload["economics"] == {"status": "UNAVAILABLE", "reason_code": "NOT_PERSISTED"}

        inv_status, inv_body = api.request("/v1/studies/sf491-study/inventory")
        assert inv_status == 200
        assert json.loads(inv_body)["inventory"] == _inventory(rows, len(keys))

        # 2. Import via report + receipt files on disk (exact Trusted LOCAL import path).
        report = make_fictional_v3_report()
        report_bytes = json.dumps(report, sort_keys=True, separators=(",", ":")).encode("utf-8")
        report_sha = hashlib.sha256(report_bytes).hexdigest()
        report_path = tmp_path / "v3_report.json"
        receipt_path = tmp_path / "v3_receipt.json"
        report_path.write_bytes(report_bytes)
        receipt_path.write_text(json.dumps({"report_sha256": report_sha}), encoding="utf-8")

        digest1 = import_v3_economics_files(
            engine,
            study_id=study_id,
            report_path=report_path,
            receipt_path=receipt_path,
            classification="FICTIONAL",
        )
        # Idempotent re-import of identical bundle succeeds with identical digest.
        digest2 = import_v3_economics_files(
            engine,
            study_id=study_id,
            report_path=report_path,
            receipt_path=receipt_path,
            classification="FICTIONAL",
        )
        assert digest2 == digest1

        # 3. Conflicting payload on same study_id fails closed.
        mutated = copy.deepcopy(report)
        next(iter(mutated["scenario_sets"].values()))["gross_modeled_r_total"] = "99.99"
        mut_bytes = json.dumps(mutated, sort_keys=True, separators=(",", ":")).encode("utf-8")
        mut_bundle = parse_v3_economics_bundle(
            mut_bytes,
            expected_report_sha256=hashlib.sha256(mut_bytes).hexdigest(),
            receipt_sha256="d" * 64,
            classification="FICTIONAL",
        )
        with pytest.raises(ValueError, match="Conflicting V3 economics payload"):
            with engine.begin() as conn:
                import_v3_economics(conn, study_id, mut_bundle)

        # 4. API serves exact 14 present fields, 3 explicit absent markers, withheld per-trade R.
        status, body = api.request("/v1/studies/sf491-study/economics")
        assert status == 200
        econ = json.loads(body)["economics"]
        assert econ["schema"] == ECONOMICS_SCHEMA
        assert econ["status"] == "AVAILABLE"
        assert econ["execution_valid"] is False
        assert econ["certainty"] == "SCENARIO_CONDITIONED"
        assert econ["window_scope"] == "IS_ONLY"
        assert econ["oos"] == "SEALED"
        assert econ["per_trade_r"] == PER_TRADE_R_WITHHELD
        assert econ["report"]["report_sha256"] == report_sha
        assert len(econ["lanes"]) == 4
        for lane in econ["lanes"]:
            for absent_name in ABSENT_V3_FIELDS:
                assert lane[absent_name] == ABSENT_FROM_V3_MARKER

        # Query parameters rejected with 400 INVALID_QUERY.
        q_status, _ = api.request("/v1/studies/sf491-study/economics?foo=1")
        assert q_status == 400

        # 5. Live DB tamper on a lane row fails closed with 503 EVIDENCE_UNAVAILABLE.
        with engine.begin() as conn:
            conn.execute(
                sa.update(economics_lanes)
                .where(
                    economics_lanes.c.study_id == study_id,
                    economics_lanes.c.policy == "BTC_OHLC_PATH_V1",
                    economics_lanes.c.profile == "REFERENCE_RAW",
                )
                .values(gross_modeled_r_total_text="999.00")
            )
        tamper_status, tamper_body = api.request("/v1/studies/sf491-study/economics")
        assert tamper_status == 503
        assert json.loads(tamper_body)["code"] == "EVIDENCE_UNAVAILABLE"

        # Restore lane value and verify live qualification revocation also returns 503.
        with engine.begin() as conn:
            conn.execute(
                sa.update(economics_lanes)
                .where(
                    economics_lanes.c.study_id == study_id,
                    economics_lanes.c.policy == "BTC_OHLC_PATH_V1",
                    economics_lanes.c.profile == "REFERENCE_RAW",
                )
                .values(gross_modeled_r_total_text="12.50")
            )
        assert api.request("/v1/studies/sf491-study/economics")[0] == 200

        invalidate_qualification(engine, qualification_id)
        revoked_status, revoked_body = api.request("/v1/studies/sf491-study/economics")
        assert revoked_status == 503
        assert json.loads(revoked_body)["code"] == "EVIDENCE_UNAVAILABLE"
    finally:
        _cleanup_study(engine, study_id, qualification_id)
        engine.dispose()
