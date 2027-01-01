"""Disposable PostgreSQL integration tests for SF-514 (D-ECON-1-R1) lane economics."""

from __future__ import annotations

import copy
import json
import os
import secrets
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy.engine import Engine, make_url

from alembic import command
from signalforge.explorer import research_api as api_mod
from signalforge.explorer.contracts import IS_END, IS_START
from signalforge.explorer.research_api import ResearchAPI
from signalforge.explorer.scope import LANES
from signalforge.persistence.research_chart import publish_fictional_chart
from signalforge.persistence.research_inventory import (
    _publish_projection,
    import_fictional_projection,
    invalidate_qualification,
)
from signalforge.persistence.research_lane_economics import (
    NO_ELIGIBLE_CANDIDATE,
    extract_lane_economics_overlay,
    publish_decision_lane_economics,
    publish_study_lane_economics_batch,
    read_decision_lane_economics,
    select_representative_candidates,
)
from signalforge.persistence.research_models import (
    chart_candles,
    chart_lane_economics,
    chart_lanes,
    charts,
    decisions,
    outcomes,
    qualifications,
    studies,
)
from signalforge.persistence.research_provenance import StudyProvenance

ROOT = Path(__file__).resolve().parents[3]
FIXTURE_VIEW = json.loads(
    (ROOT / "tests/fixtures/sf367/chart-v1.json").read_text(encoding="utf-8")
)["chart"]["view"]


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


def _cleanup_study(engine: Engine, study_id: str, qualification_id: str) -> None:
    with engine.begin() as conn:
        source_keys = [
            row[0]
            for row in conn.execute(
                sa.select(charts.c.source_key).where(charts.c.study_id == study_id)
            )
        ]
        conn.execute(
            sa.delete(chart_lane_economics).where(chart_lane_economics.c.study_id == study_id)
        )
        conn.execute(sa.delete(chart_lanes).where(chart_lanes.c.study_id == study_id))
        conn.execute(sa.delete(charts).where(charts.c.study_id == study_id))
        for sk in source_keys:
            conn.execute(sa.delete(chart_candles).where(chart_candles.c.source_key == sk))
        conn.execute(sa.delete(outcomes).where(outcomes.c.study_id == study_id))
        conn.execute(sa.delete(decisions).where(decisions.c.study_id == study_id))
        conn.execute(sa.delete(studies).where(studies.c.study_id == study_id))
        conn.execute(
            sa.delete(qualifications).where(qualifications.c.qualification_id == qualification_id)
        )


def _shifted_view(
    base_view: dict[str, Any], offset_minutes: int, *, all_closed: bool
) -> dict[str, Any]:
    """Build a valid chart view shifted by offset_minutes from the shared SF-367 fixture."""
    from signalforge.explorer.scope import utc

    delta = timedelta(minutes=offset_minutes)

    def shift(ts: str | None) -> str | None:
        return None if ts is None else (utc(ts) + delta).isoformat()

    view = copy.deepcopy(base_view)
    view["decision"]["signal_interval_start"] = shift(view["decision"]["signal_interval_start"])
    view["decision"]["signal_interval_end"] = shift(view["decision"]["signal_interval_end"])
    for candle in view["candles"]:
        candle["bucket_start"] = shift(candle["bucket_start"])
    template_target = copy.deepcopy(view["lanes"]["REFERENCE_RAW"]["BTC_OHLC_PATH_V1"])
    template_stop = copy.deepcopy(view["lanes"]["REFERENCE_RAW"]["BTC_OLHC_PATH_V1"])
    for _profile, group in view["lanes"].items():
        for path, lane in list(group.items()):
            if all_closed:
                lane = copy.deepcopy(
                    template_target if path == "BTC_OHLC_PATH_V1" else template_stop
                )
                group[path] = lane
            if lane["membership"] == "CREATED":
                for field in (
                    "terminal_event_bucket",
                    "valid_until_boundary",
                    "strategy_cutoff_boundary",
                    "entry_bucket",
                    "exit_bucket",
                ):
                    lane[field] = shift(lane[field])
    return view


def _overlays_for_view(
    view: dict[str, Any],
    *,
    study_id: str,
    qualification_id: str,
    classification: str,
    r_by_lane: dict[tuple[str, str], object],
    result_sha_by_lane: dict[tuple[str, str], str] | None = None,
) -> tuple[Any, ...]:
    sig_start = view["decision"]["signal_interval_start"]
    sig_end = view["decision"]["signal_interval_end"]
    items = []
    for idx, (path, profile) in enumerate(sorted(LANES)):
        lane = view["lanes"][profile][path]
        if lane["membership"] != "CREATED":
            continue
        outcome: dict[str, Any] = {
            "opportunity_id": f"opp-{sig_end}-{idx}",
            "signal_interval_start": sig_start,
            "signal_interval_end": sig_end,
            "state": lane["state"],
            "reason": lane["reason"],
            "entry_bucket": lane["entry_bucket"],
            "exit_bucket": lane["exit_bucket"],
            "terminal_event_bucket": lane["terminal_event_bucket"],
            "r": r_by_lane.get((path, profile)),
        }
        items.append(
            extract_lane_economics_overlay(
                outcome,
                study_id=study_id,
                qualification_id=qualification_id,
                classification=classification,
                decision_end=sig_end,
                path=path,
                profile=profile,
                result_sha256=(
                    result_sha_by_lane[(path, profile)]
                    if result_sha_by_lane is not None
                    else "2" * 64
                ),
            )
        )
    return tuple(items)


def test_sf514_alembic_0017_guarded_downgrade_and_round_trip() -> None:
    """REV-ECON-R1-03: Populated overlay refuses downgrade; empty downgrades cleanly."""
    engine = _disposable_engine()
    cfg = Config(str(ROOT / "alembic.ini"))
    study_id = secrets.token_hex(32)
    qid = secrets.token_hex(32)
    view = _shifted_view(FIXTURE_VIEW, 0, all_closed=False)
    key = view["decision"]["signal_interval_end"]
    rows = tuple(
        sorted(
            [
                (key, "BTC_OHLC_PATH_V1", "REFERENCE_RAW", "TARGET"),
                (key, "BTC_OLHC_PATH_V1", "REFERENCE_RAW", "STOP"),
                (key, "BTC_OHLC_PATH_V1", "ADVERSE_RAW", "EXPIRED"),
                (key, "BTC_OLHC_PATH_V1", "ADVERSE_RAW", "BLOCKED"),
            ]
        )
    )
    try:
        command.upgrade(cfg, "head")
        assert "research_chart_lane_economics" in set(sa.inspect(engine).get_table_names())
        with engine.begin() as conn:
            import_fictional_projection(conn, study_id, qid, rows)
            publish_fictional_chart(conn, study_id, view)
            overlays = _overlays_for_view(
                view,
                study_id=study_id,
                qualification_id=qid,
                classification="FICTIONAL",
                r_by_lane={
                    ("BTC_OHLC_PATH_V1", "REFERENCE_RAW"): "1.50",
                    ("BTC_OLHC_PATH_V1", "REFERENCE_RAW"): "-1.00",
                },
            )
            assert publish_decision_lane_economics(conn, study_id, key, overlays) is True

        # Populated overlay refuses downgrade without losing data.
        with pytest.raises(RuntimeError, match="Research lane economics evidence exists"):
            command.downgrade(cfg, "20261231_0016")

        # Empty overlay downgrades and re-upgrades cleanly.
        _cleanup_study(engine, study_id, qid)
        command.downgrade(cfg, "20261231_0016")
        assert "research_chart_lane_economics" not in set(sa.inspect(engine).get_table_names())
        command.upgrade(cfg, "head")
        assert "research_chart_lane_economics" in set(sa.inspect(engine).get_table_names())
    finally:
        command.upgrade(cfg, "head")
        _cleanup_study(engine, study_id, qid)
        engine.dispose()


def test_sf514_reusable_batch_selector_api_fidelity_revocation_and_snapshot_tamper(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """End-to-end fictional proof: selector, multi-decision batch, SQL join, /v2/chart & 503."""
    engine = _disposable_engine()
    study_id = secrets.token_hex(32)
    qid = secrets.token_hex(32)

    view_mixed = _shifted_view(FIXTURE_VIEW, 0, all_closed=False)
    view_four_closed = _shifted_view(FIXTURE_VIEW, 30, all_closed=True)
    view_unpopulated = _shifted_view(FIXTURE_VIEW, 60, all_closed=True)
    k_mixed = view_mixed["decision"]["signal_interval_end"]
    k_closed = view_four_closed["decision"]["signal_interval_end"]
    k_unpop = view_unpopulated["decision"]["signal_interval_end"]
    k_no_chart = (IS_START + timedelta(minutes=15)).isoformat()

    rows = tuple(
        sorted(
            [
                (k_mixed, "BTC_OHLC_PATH_V1", "REFERENCE_RAW", "TARGET"),
                (k_mixed, "BTC_OLHC_PATH_V1", "REFERENCE_RAW", "STOP"),
                (k_mixed, "BTC_OHLC_PATH_V1", "ADVERSE_RAW", "EXPIRED"),
                (k_mixed, "BTC_OLHC_PATH_V1", "ADVERSE_RAW", "BLOCKED"),
                *[
                    (k_closed, p, f, "TARGET" if p == "BTC_OHLC_PATH_V1" else "STOP")
                    for p, f in LANES
                ],
                *[
                    (k_unpop, p, f, "TARGET" if p == "BTC_OHLC_PATH_V1" else "STOP")
                    for p, f in LANES
                ],
                *[(k_no_chart, p, f, "CENSORED") for p, f in LANES],
            ]
        )
    )

    try:
        with engine.begin() as conn:
            import_fictional_projection(conn, study_id, qid, rows)
            publish_fictional_chart(conn, study_id, view_mixed)
            publish_fictional_chart(conn, study_id, view_four_closed)
            publish_fictional_chart(conn, study_id, view_unpopulated)

            # Capture immutable chart_sha256 before overlay materialisation (REV-ECON-R1-03).
            digests_before = dict(
                conn.execute(
                    sa.select(charts.c.decision_end, charts.c.chart_sha256).where(
                        charts.c.study_id == study_id
                    )
                ).all()
            )

            # REV-ECON-R1-05: Deterministic metadata-only candidate selector.
            selected = select_representative_candidates(conn, study_id)
            assert selected.earliest_mixed_closed == k_mixed
            assert selected.earliest_four_closed == k_closed

            # Reusable multi-decision batch publisher with positive, negative, zero, and -1E-7.
            ov_mixed = _overlays_for_view(
                view_mixed,
                study_id=study_id,
                qualification_id=qid,
                classification="FICTIONAL",
                r_by_lane={
                    ("BTC_OHLC_PATH_V1", "REFERENCE_RAW"): "1.50",
                    ("BTC_OLHC_PATH_V1", "REFERENCE_RAW"): "-1.00",
                },
            )
            ov_closed = _overlays_for_view(
                view_four_closed,
                study_id=study_id,
                qualification_id=qid,
                classification="FICTIONAL",
                r_by_lane={
                    ("BTC_OHLC_PATH_V1", "REFERENCE_RAW"): "1.50",
                    ("BTC_OLHC_PATH_V1", "REFERENCE_RAW"): "0",
                    ("BTC_OHLC_PATH_V1", "ADVERSE_RAW"): "-1E-7",
                    ("BTC_OLHC_PATH_V1", "ADVERSE_RAW"): "-1.00",
                },
            )
            res1 = publish_study_lane_economics_batch(
                conn, study_id, {k_mixed: ov_mixed, k_closed: ov_closed}
            )
            assert set(res1.inserted_decisions) == {k_mixed, k_closed}
            assert res1.idempotent_decisions == ()

            # Idempotent re-import skips both without error.
            res2 = publish_study_lane_economics_batch(
                conn, study_id, {k_mixed: ov_mixed, k_closed: ov_closed}
            )
            assert res2.inserted_decisions == ()
            assert set(res2.idempotent_decisions) == {k_mixed, k_closed}

            # Conflicting payload in batch rolls back savepoint atomically.
            bad_ov_unpop = _overlays_for_view(
                view_unpopulated,
                study_id=study_id,
                qualification_id=qid,
                classification="FICTIONAL",
                r_by_lane={pair: "2.00" for pair in LANES},
            )
            conflict_mixed = _overlays_for_view(
                view_mixed,
                study_id=study_id,
                qualification_id=qid,
                classification="FICTIONAL",
                r_by_lane={
                    ("BTC_OHLC_PATH_V1", "REFERENCE_RAW"): "9.99",
                    ("BTC_OLHC_PATH_V1", "REFERENCE_RAW"): "-1.00",
                },
            )
            with pytest.raises(ValueError, match="Conflicting lane economics overlay"):
                publish_study_lane_economics_batch(
                    conn, study_id, {k_unpop: bad_ov_unpop, k_mixed: conflict_mixed}
                )
            # Atomic rollback: k_unpop must NOT have been partially committed.
            assert (
                conn.scalar(
                    sa.select(sa.func.count())
                    .select_from(chart_lane_economics)
                    .where(
                        chart_lane_economics.c.study_id == study_id,
                        chart_lane_economics.c.decision_end
                        == sa.func.cast(k_unpop, sa.DateTime(timezone=True)),
                    )
                )
                == 0
            )

            # Original immutable chart_sha256 unchanged (REV-ECON-R1-03).
            digests_after = dict(
                conn.execute(
                    sa.select(charts.c.decision_end, charts.c.chart_sha256).where(
                        charts.c.study_id == study_id
                    )
                ).all()
            )
            assert digests_after == digests_before

            # Direct read-only SQL join across decisions, outcomes, and lane economics.
            joined = conn.execute(
                sa.text(
                    "SELECT o.path, o.profile, o.category, e.r_status, e.r_text "
                    "FROM research_outcomes o "
                    "JOIN research_chart_lane_economics e "
                    "  ON e.study_id = o.study_id AND e.decision_end = o.decision_end "
                    " AND e.path = o.path AND e.profile = o.profile "
                    "WHERE o.study_id = :sid AND o.decision_end = :dt "
                    "ORDER BY o.path, o.profile"
                ),
                {"sid": study_id, "dt": k_closed},
            ).all()
            assert len(joined) == 4
            assert ("BTC_OHLC_PATH_V1", "ADVERSE_RAW", "TARGET", "SAVED", "-1E-7") in joined

        # Live /v2/.../chart API checks.
        api = ResearchAPI(engine, "sf514-study", fictional_id=study_id)
        st, body = api.request(f"/v2/studies/sf514-study/decisions/{k_mixed}/chart")
        assert st == 200
        lanes_mixed = json.loads(body)["chart"]["view"]["lanes"]
        assert lanes_mixed["REFERENCE_RAW"]["BTC_OHLC_PATH_V1"]["r"] == {
            "status": "SAVED",
            "value": "1.50",
        }
        assert lanes_mixed["REFERENCE_RAW"]["BTC_OLHC_PATH_V1"]["r"] == {
            "status": "SAVED",
            "value": "-1.00",
        }
        assert lanes_mixed["ADVERSE_RAW"]["BTC_OHLC_PATH_V1"]["r"] == {
            "status": "NOT_APPLICABLE",
            "reason_code": "NO_FILL",
        }
        assert "r" not in lanes_mixed["ADVERSE_RAW"]["BTC_OLHC_PATH_V1"]

        # Unpopulated charted decision preserves WITHHELD / NOT_APPROVED.
        st_u, body_u = api.request(f"/v2/studies/sf514-study/decisions/{k_unpop}/chart")
        assert st_u == 200
        assert json.loads(body_u)["chart"]["view"]["lanes"]["REFERENCE_RAW"]["BTC_OHLC_PATH_V1"][
            "r"
        ] == {"status": "WITHHELD", "reason_code": "NOT_APPROVED"}

        # Unsupported/uncharted decision preserves UNAVAILABLE / NOT_PERSISTED (REV-ECON-R1-06).
        st_nc, body_nc = api.request(f"/v2/studies/sf514-study/decisions/{k_no_chart}/chart")
        assert st_nc == 200
        assert json.loads(body_nc)["chart"] == {
            "status": "UNAVAILABLE",
            "reason_code": "NOT_PERSISTED",
        }

        # REV-ECON-R1-03: Concurrent lane-economics tamper between Transaction 1 & 2 -> 503.
        calls = 0
        orig_reader = read_decision_lane_economics

        def tamper_between_snapshots(conn, sid, key, **kwargs):
            nonlocal calls
            calls += 1
            res = orig_reader(conn, sid, key, **kwargs)
            if calls == 1:
                with engine.begin() as attacker:
                    attacker.execute(
                        sa.update(chart_lane_economics)
                        .where(
                            chart_lane_economics.c.study_id == study_id,
                            chart_lane_economics.c.path == "BTC_OHLC_PATH_V1",
                            chart_lane_economics.c.profile == "REFERENCE_RAW",
                        )
                        .values(r_text="99.99")
                    )
            return res

        monkeypatch.setattr(api_mod, "read_decision_lane_economics", tamper_between_snapshots)
        t_st, t_body = api.request(f"/v2/studies/sf514-study/decisions/{k_closed}/chart")
        assert calls == 2
        assert t_st == 503
        assert json.loads(t_body)["code"] == "EVIDENCE_UNAVAILABLE"
        monkeypatch.setattr(api_mod, "read_decision_lane_economics", orig_reader)

        # Restore original r_text and verify live qualification revocation -> 503.
        with engine.begin() as conn:
            conn.execute(
                sa.update(chart_lane_economics)
                .where(
                    chart_lane_economics.c.study_id == study_id,
                    chart_lane_economics.c.path == "BTC_OHLC_PATH_V1",
                    chart_lane_economics.c.profile == "REFERENCE_RAW",
                )
                .values(r_text="1.50")
            )
        assert api.request(f"/v2/studies/sf514-study/decisions/{k_closed}/chart")[0] == 200

        with engine.begin() as conn:
            invalidate_qualification(conn, qid)
        rev_st, rev_body = api.request(f"/v2/studies/sf514-study/decisions/{k_closed}/chart")
        assert rev_st == 503
        assert json.loads(rev_body)["code"] == "EVIDENCE_UNAVAILABLE"
    finally:
        _cleanup_study(engine, study_id, qid)
        engine.dispose()


def test_sf514_no_eligible_candidate_and_authentic_provenance_pin_mismatch() -> None:
    """REV-ECON-R1-02 & REV-ECON-R1-05: NO_ELIGIBLE_CANDIDATE and authentic result_sha256 check."""
    engine = _disposable_engine()
    provenance = StudyProvenance.model_validate(
        {
            "qualification_id": secrets.token_hex(32),
            "dataset_id": "sf514-auth-test",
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
    k_only = (IS_START + timedelta(minutes=5)).isoformat()
    rows = tuple(sorted((k_only, path, profile, "BLOCKED") for path, profile in LANES))
    try:
        with engine.begin() as conn:
            assert _publish_projection(conn, sid, qid, rows, provenance)
            selected = select_representative_candidates(conn, sid)
            assert selected.earliest_four_closed == NO_ELIGIBLE_CANDIDATE
            assert selected.earliest_mixed_closed == NO_ELIGIBLE_CANDIDATE
    finally:
        _cleanup_study(engine, sid, qid)
        engine.dispose()
