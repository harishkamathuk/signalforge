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
from signalforge.explorer import research_api as api_mod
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
    read_study_economics,
)
from signalforge.persistence.research_inventory import (
    Projection,
    _inventory,
    _publish_projection,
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
from signalforge.persistence.research_provenance import StudyProvenance
from tests.unit.persistence.test_sf491_economics import (
    _build_producer_generated_v3_report,
    make_fictional_v3_report,
)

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


def test_sf491_alembic_0015_downgrade_guard_and_round_trip(tmp_path: Path) -> None:
    engine = _disposable_engine()
    study_id = secrets.token_hex(32)
    qualification_id = secrets.token_hex(32)
    rows, _ = _sample_projection()
    cfg = Config(str(ROOT / "alembic.ini"))
    try:
        command.upgrade(cfg, "head")
        tables_head = set(sa.inspect(engine).get_table_names())
        assert "research_study_economics_reports" in tables_head
        assert "research_study_economics_lanes" in tables_head

        # Populated economics tables must refuse downgrade (REV-05).
        with engine.begin() as conn:
            import_fictional_projection(conn, study_id, qualification_id, rows)
        report = make_fictional_v3_report(study_id=study_id)
        report_bytes = json.dumps(report, sort_keys=True, separators=(",", ":")).encode("utf-8")
        report_path = tmp_path / "r.json"
        receipt_path = tmp_path / "rc.json"
        report_path.write_bytes(report_bytes)
        receipt_path.write_text(
            json.dumps({"report_sha256": hashlib.sha256(report_bytes).hexdigest()}),
            encoding="utf-8",
        )
        import_v3_economics_files(
            engine,
            study_id=study_id,
            report_path=report_path,
            receipt_path=receipt_path,
            classification="FICTIONAL",
        )
        with pytest.raises(RuntimeError, match="Research economics evidence exists"):
            command.downgrade(cfg, "20261228_0014")

        # Empty tables downgrade and upgrade cleanly.
        _cleanup_study(engine, study_id, qualification_id)
        command.downgrade(cfg, "20261228_0014")
        tables_prev = set(sa.inspect(engine).get_table_names())
        assert "research_study_economics_reports" not in tables_prev
        assert "research_study_economics_lanes" not in tables_prev

        command.upgrade(cfg, "head")
        tables_restored = set(sa.inspect(engine).get_table_names())
        assert "research_study_economics_reports" in tables_restored
        assert "research_study_economics_lanes" in tables_restored
    finally:
        command.upgrade(cfg, "head")
        _cleanup_study(engine, study_id, qualification_id)
        engine.dispose()


def test_sf491_economics_import_api_fidelity_binding_revocation_and_concurrent_tamper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = _disposable_engine()
    study_id = secrets.token_hex(32)
    other_study_id = secrets.token_hex(32)
    qualification_id = secrets.token_hex(32)
    other_qualification_id = secrets.token_hex(32)
    rows, keys = _sample_projection()

    try:
        with engine.begin() as conn:
            import_fictional_projection(conn, study_id, qualification_id, rows)
            import_fictional_projection(conn, other_study_id, other_qualification_id, rows)
        api = ResearchAPI(engine, "sf491-study", fictional_id=study_id)

        # 1. Before economics import: truthful UNAVAILABLE / NOT_PERSISTED; inventory unchanged.
        status, body = api.request("/v1/studies/sf491-study/economics")
        assert status == 200
        payload = json.loads(body)
        assert payload["economics"] == {"status": "UNAVAILABLE", "reason_code": "NOT_PERSISTED"}

        inv_status, inv_body = api.request("/v1/studies/sf491-study/inventory")
        assert inv_status == 200
        assert json.loads(inv_body)["inventory"] == _inventory(rows, len(keys))

        # 2. REV-01: Report bound to other_study_id must fail closed when attached to study_id.
        wrong_report = make_fictional_v3_report(study_id=other_study_id)
        wrong_bytes = json.dumps(wrong_report, sort_keys=True, separators=(",", ":")).encode()
        wrong_bundle = parse_v3_economics_bundle(
            wrong_bytes,
            expected_report_sha256=hashlib.sha256(wrong_bytes).hexdigest(),
            receipt_sha256="a" * 64,
            classification="FICTIONAL",
        )
        with pytest.raises(ValueError, match="does not match destination fictional study_id"):
            with engine.begin() as conn:
                import_v3_economics(conn, study_id, wrong_bundle)

        # 3. Import matching report via report + receipt files on disk.
        report = make_fictional_v3_report(study_id=study_id)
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
        digest2 = import_v3_economics_files(
            engine,
            study_id=study_id,
            report_path=report_path,
            receipt_path=receipt_path,
            classification="FICTIONAL",
        )
        assert digest2 == digest1

        # 4. Conflicting payload on same study_id fails closed.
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

        # 5. API serves exact 14 present fields, t09b, 3 explicit absent markers, withheld R.
        status, body = api.request("/v1/studies/sf491-study/economics")
        assert status == 200
        econ = json.loads(body)["economics"]
        assert econ["schema"] == ECONOMICS_SCHEMA
        assert econ["status"] == "AVAILABLE"
        assert econ["execution_valid"] is False
        assert econ["t09b"] == "UNPROVEN_NOT_PASS"
        assert econ["certainty"] == "SCENARIO_CONDITIONED"
        assert econ["window_scope"] == "IS_ONLY"
        assert econ["oos"] == "SEALED"
        assert econ["per_trade_r"] == PER_TRADE_R_WITHHELD
        assert econ["report"]["report_sha256"] == report_sha
        assert econ["report"]["classification"] == "INCONCLUSIVE"
        assert len(econ["lanes"]) == 4
        for lane in econ["lanes"]:
            assert lane["maximum_cumulative_r_drawdown"] == {
                "value": "4.25",
                "basis": "MODELED_CLOSE_BUCKET_ORDER",
                "reason": None,
            }
            for absent_name in ABSENT_V3_FIELDS:
                assert lane[absent_name] == ABSENT_FROM_V3_MARKER

        assert api.request("/v1/studies/sf491-study/economics?foo=1")[0] == 400

        # 6. REV-02: Concurrent lane mutation between Transaction 1 and Transaction 2
        # (report payload_sha256 untouched) must fail closed with 503.
        with engine.connect() as conn:
            original_r_total = conn.scalar(
                sa.select(economics_lanes.c.gross_modeled_r_total_text).where(
                    economics_lanes.c.study_id == study_id,
                    economics_lanes.c.policy == "BTC_OHLC_PATH_V1",
                    economics_lanes.c.profile == "REFERENCE_RAW",
                )
            )
        assert original_r_total is not None and original_r_total != "999.00"

        calls = 0
        orig_read = read_study_economics

        def mutate_after_tx1(conn, sid, *, expected_classification):
            nonlocal calls
            calls += 1
            res = orig_read(conn, sid, expected_classification=expected_classification)
            if calls == 1:
                with engine.begin() as attacker:
                    attacker.execute(
                        sa.update(economics_lanes)
                        .where(
                            economics_lanes.c.study_id == study_id,
                            economics_lanes.c.policy == "BTC_OHLC_PATH_V1",
                            economics_lanes.c.profile == "REFERENCE_RAW",
                        )
                        .values(gross_modeled_r_total_text="999.00")
                    )
            return res

        monkeypatch.setattr(api_mod, "read_study_economics", mutate_after_tx1)
        conc_status, conc_body = api.request("/v1/studies/sf491-study/economics")
        assert calls == 2
        assert conc_status == 503
        assert json.loads(conc_body)["code"] == "EVIDENCE_UNAVAILABLE"
        monkeypatch.setattr(api_mod, "read_study_economics", orig_read)

        # Restore exact captured lane value and verify live qualification revocation returns 503.
        with engine.begin() as conn:
            conn.execute(
                sa.update(economics_lanes)
                .where(
                    economics_lanes.c.study_id == study_id,
                    economics_lanes.c.policy == "BTC_OHLC_PATH_V1",
                    economics_lanes.c.profile == "REFERENCE_RAW",
                )
                .values(gross_modeled_r_total_text=original_r_total)
            )
        assert api.request("/v1/studies/sf491-study/economics")[0] == 200

        with engine.begin() as conn:
            invalidate_qualification(conn, qualification_id)
        revoked_status, revoked_body = api.request("/v1/studies/sf491-study/economics")
        assert revoked_status == 503
        assert json.loads(revoked_body)["code"] == "EVIDENCE_UNAVAILABLE"
    finally:
        _cleanup_study(engine, study_id, qualification_id)
        _cleanup_study(engine, other_study_id, other_qualification_id)
        engine.dispose()


def test_sf491_authentic_study_rejects_mismatched_provenance_pins() -> None:
    """REV-01: Authentic study import rejects V3 report whose provenance pins differ."""
    engine = _disposable_engine()
    rows, _ = _sample_projection()
    provenance = StudyProvenance.model_validate(
        {
            "qualification_id": secrets.token_hex(32),
            "dataset_id": "sf491-auth-binding-test",
            "status_authority_sha256": "5" * 64,
            "source_content_hash": "c" * 64,
            "source_diagnostic_id": "d" * 64,
            "original_audit_sha256": "e" * 64,
            "matrix_sha256": "f" * 64,
            "strategy_id": "btc_momentum_baseline_v0",
            "strategy_version": "0.1.0-experimental",
            "config_hash": "a" * 64,
            "engine_calculation_version": "engine-v1",
            "producer_revision": "1" * 40,
            "verifier_revision": "1" * 40,
            "is_start": IS_START.isoformat(),
            "is_end": IS_END.isoformat(),
            "lanes": [
                {
                    "path": path,
                    "profile": profile,
                    "run_id": f"{index:064x}",
                    "result_sha256": "2" * 64,
                    "oracle_sha256": "3" * 64,
                    "custody_sha256": "4" * 64,
                }
                for index, (path, profile) in enumerate(sorted(LANES))
            ],
        }
    )
    sid, qid = provenance.study_id(), provenance.qualification_id
    try:
        with engine.begin() as conn:
            assert _publish_projection(conn, sid, qid, rows, provenance)

        # Mismatched matrix_sha256 must fail closed.
        bad_report = make_fictional_v3_report(study_id="sf308-auth-study")
        bad_report["provenance"] = {
            "strategy": {"id": "btc_momentum_baseline_v0", "version": "0.1.0-experimental"},
            "source_dataset_sha256": "c" * 64,
            "source_audit_sha256": "e" * 64,
            "matrix_sha256": "0" * 64,  # mismatch!
            "execution_revision": "1" * 40,
        }
        bad_bytes = json.dumps(bad_report, sort_keys=True, separators=(",", ":")).encode()
        bad_bundle = parse_v3_economics_bundle(
            bad_bytes,
            expected_report_sha256=hashlib.sha256(bad_bytes).hexdigest(),
            receipt_sha256="9" * 64,
            classification="AUTHENTIC",
        )
        with pytest.raises(ValueError, match="does not match destination authentic study"):
            with engine.begin() as conn:
                import_v3_economics(conn, sid, bad_bundle)

        # Matching provenance pins succeed cleanly.
        good_report = copy.deepcopy(bad_report)
        good_report["provenance"]["matrix_sha256"] = "f" * 64
        good_bytes = json.dumps(good_report, sort_keys=True, separators=(",", ":")).encode()
        good_bundle = parse_v3_economics_bundle(
            good_bytes,
            expected_report_sha256=hashlib.sha256(good_bytes).hexdigest(),
            receipt_sha256="9" * 64,
            classification="AUTHENTIC",
        )
        with engine.begin() as conn:
            digest = import_v3_economics(conn, sid, good_bundle)
        assert digest == good_bundle.payload_sha256
    finally:
        _cleanup_study(engine, sid, qid)
        engine.dispose()


def test_sf491_migration_0016_exponent_and_long_r_total_and_guarded_downgrade() -> None:
    """Option A (0016): -1E-7 & >84-char round-trip, compatible vs incompatible downgrade."""
    engine = _disposable_engine()
    cfg = Config(str(ROOT / "alembic.ini"))
    rows, _ = _sample_projection()
    sid_fixed = secrets.token_hex(32)
    qid_fixed = secrets.token_hex(32)
    sid_exp = secrets.token_hex(32)
    qid_exp = secrets.token_hex(32)
    sid_long = secrets.token_hex(32)
    qid_long = secrets.token_hex(32)
    long_r = "0." + ("1" * 90)

    def _import_producer_study(sid: str, qid: str, r_val: str) -> None:
        with engine.begin() as conn:
            import_fictional_projection(conn, sid, qid, rows)
            rep = _build_producer_generated_v3_report(
                [
                    {
                        "signal_interval_end": "2025-11-01T00:05:00Z",
                        "entry_bucket": "2025-11-01T00:06:00Z",
                        "exit_bucket": "2025-11-01T00:10:00Z",
                        "terminal_event_bucket": "2025-11-01T00:10:00Z",
                        "state": "CLOSED",
                        "reason": "STOP" if r_val.startswith("-") else "TARGET",
                        "r": r_val,
                        "holding_span_1m_buckets": 4,
                    }
                ],
                study_id=sid,
            )
            raw = json.dumps(rep, sort_keys=True, separators=(",", ":")).encode()
            bundle = parse_v3_economics_bundle(
                raw,
                expected_report_sha256=hashlib.sha256(raw).hexdigest(),
                receipt_sha256="f" * 64,
                classification="FICTIONAL",
            )
            import_v3_economics(conn, sid, bundle)

    try:
        command.upgrade(cfg, "head")

        # 1. Fixed-point <=84-char row allows compatible downgrade 0016 -> 0015 preserving data.
        _import_producer_study(sid_fixed, qid_fixed, "12.50")
        command.downgrade(cfg, "20261229_0015")
        api_fixed = ResearchAPI(engine, "sf491-fixed", fictional_id=sid_fixed)
        st, body = api_fixed.request("/v1/studies/sf491-fixed/economics")
        assert st == 200
        assert all(
            lane["gross_modeled_r_total"] == "12.50"
            for lane in json.loads(body)["economics"]["lanes"]
        )
        command.upgrade(cfg, "head")

        # 2. Exponent-notation "-1E-7" round-trips and refuses downgrade 0016 -> 0015.
        _import_producer_study(sid_exp, qid_exp, "-0.0000001")
        api_exp = ResearchAPI(engine, "sf491-exp", fictional_id=sid_exp)
        st, body = api_exp.request("/v1/studies/sf491-exp/economics")
        assert st == 200
        assert all(
            lane["gross_modeled_r_total"] == "-1E-7"
            for lane in json.loads(body)["economics"]["lanes"]
        )
        with pytest.raises(RuntimeError, match="Incompatible gross_modeled_r_total_text"):
            command.downgrade(cfg, "20261229_0015")
        # Data preserved intact after refused downgrade.
        st_after, body_after = api_exp.request("/v1/studies/sf491-exp/economics")
        assert st_after == 200
        assert all(
            lane["gross_modeled_r_total"] == "-1E-7"
            for lane in json.loads(body_after)["economics"]["lanes"]
        )
        _cleanup_study(engine, sid_exp, qid_exp)

        # 3. >84-char exact decimal round-trips and refuses downgrade 0016 -> 0015.
        _import_producer_study(sid_long, qid_long, long_r)
        api_long = ResearchAPI(engine, "sf491-long", fictional_id=sid_long)
        st, body = api_long.request("/v1/studies/sf491-long/economics")
        assert st == 200
        assert all(
            lane["gross_modeled_r_total"] == long_r
            for lane in json.loads(body)["economics"]["lanes"]
        )
        with pytest.raises(RuntimeError, match="Incompatible gross_modeled_r_total_text"):
            command.downgrade(cfg, "20261229_0015")
        st_after, body_after = api_long.request("/v1/studies/sf491-long/economics")
        assert st_after == 200
        assert all(
            lane["gross_modeled_r_total"] == long_r
            for lane in json.loads(body_after)["economics"]["lanes"]
        )
    finally:
        command.upgrade(cfg, "head")
        _cleanup_study(engine, sid_fixed, qid_fixed)
        _cleanup_study(engine, sid_exp, qid_exp)
        _cleanup_study(engine, sid_long, qid_long)
        engine.dispose()
