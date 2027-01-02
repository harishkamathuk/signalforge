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
from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable
from signalforge.explorer.research_api import ResearchAPI
from signalforge.explorer.scope import LANES
from signalforge.persistence.research_chart import (
    projection,
    publish_chart,
    publish_fictional_chart,
)
from signalforge.persistence.research_inventory import (
    _publish_projection,
    import_fictional_projection,
    invalidate_qualification,
)
from signalforge.persistence.research_lane_economics import (
    NO_ELIGIBLE_CANDIDATE,
    SOURCE_FIELD,
    SOURCE_SCHEMA,
    UNCHARTED_EARLIEST_CANDIDATE,
    LaneEconomicsDisclosureAuthority,
    compute_overlay_sha256,
    extract_lane_economics_from_source_bytes,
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
            auth = LaneEconomicsDisclosureAuthority(
                authority_id="D-ECON-1-R1",
                study_id=study_id,
                qualification_id=qid,
                scope_kind="REPRESENTATIVE_SELECTION",
                allowed_decisions=frozenset({key}),
            )
            assert (
                publish_decision_lane_economics(conn, study_id, key, overlays, authority=auth)
                is True
            )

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

            rep_auth = LaneEconomicsDisclosureAuthority(
                authority_id="D-ECON-1-R1",
                study_id=study_id,
                qualification_id=qid,
                scope_kind="REPRESENTATIVE_SELECTION",
                allowed_decisions=selected.selected_decisions(),
            )

            # REV01: Publishing a decision outside representative scope is denied.
            ov_unpop = _overlays_for_view(
                view_unpopulated,
                study_id=study_id,
                qualification_id=qid,
                classification="FICTIONAL",
                r_by_lane={pair: "2.00" for pair in LANES},
            )
            with pytest.raises(ValueError, match="outside authorised representative"):
                publish_decision_lane_economics(
                    conn, study_id, k_unpop, ov_unpop, authority=rep_auth
                )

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
                conn, study_id, {k_mixed: ov_mixed, k_closed: ov_closed}, authority=rep_auth
            )
            assert set(res1.inserted_decisions) == {k_mixed, k_closed}
            assert res1.idempotent_decisions == ()

            # Idempotent re-import skips both without error.
            res2 = publish_study_lane_economics_batch(
                conn, study_id, {k_mixed: ov_mixed, k_closed: ov_closed}, authority=rep_auth
            )
            assert res2.inserted_decisions == ()
            assert set(res2.idempotent_decisions) == {k_mixed, k_closed}

            # REV04: Idempotent retry MUST reject tampered payload even if digest unchanged.
            conn.execute(
                sa.update(chart_lane_economics)
                .where(
                    chart_lane_economics.c.study_id == study_id,
                    chart_lane_economics.c.decision_end
                    == sa.func.cast(k_mixed, sa.DateTime(timezone=True)),
                    chart_lane_economics.c.path == "BTC_OHLC_PATH_V1",
                    chart_lane_economics.c.profile == "REFERENCE_RAW",
                )
                .values(r_text="8.88")
            )
            with pytest.raises(ValueError, match="integrity or payload mismatch on retry"):
                publish_decision_lane_economics(
                    conn, study_id, k_mixed, ov_mixed, authority=rep_auth
                )
            # Restore exact r_text.
            conn.execute(
                sa.update(chart_lane_economics)
                .where(
                    chart_lane_economics.c.study_id == study_id,
                    chart_lane_economics.c.decision_end
                    == sa.func.cast(k_mixed, sa.DateTime(timezone=True)),
                    chart_lane_economics.c.path == "BTC_OHLC_PATH_V1",
                    chart_lane_economics.c.profile == "REFERENCE_RAW",
                )
                .values(r_text="1.50")
            )

            # REV04: Non-vacuous atomic batch rollback — FIRST chronological item (k_mixed_first)
            # succeeds, SECOND chronological item (k_closed) conflicts and triggers rollback.
            # Delete k_mixed first so k_mixed (< k_closed) inserts before k_closed fails.
            conn.execute(
                sa.delete(chart_lane_economics).where(
                    chart_lane_economics.c.study_id == study_id,
                    chart_lane_economics.c.decision_end
                    == sa.func.cast(k_mixed, sa.DateTime(timezone=True)),
                )
            )
            conflict_closed = _overlays_for_view(
                view_four_closed,
                study_id=study_id,
                qualification_id=qid,
                classification="FICTIONAL",
                r_by_lane={
                    ("BTC_OHLC_PATH_V1", "REFERENCE_RAW"): "9.99",
                    ("BTC_OLHC_PATH_V1", "REFERENCE_RAW"): "0",
                    ("BTC_OHLC_PATH_V1", "ADVERSE_RAW"): "-1E-7",
                    ("BTC_OLHC_PATH_V1", "ADVERSE_RAW"): "-1.00",
                },
            )
            assert k_mixed < k_closed
            with pytest.raises(ValueError, match="integrity or payload mismatch on retry"):
                publish_study_lane_economics_batch(
                    conn,
                    study_id,
                    {k_mixed: ov_mixed, k_closed: conflict_closed},
                    authority=rep_auth,
                )
            # Atomic rollback: earlier successful insert k_mixed MUST have 0 rows.
            assert (
                conn.scalar(
                    sa.select(sa.func.count())
                    .select_from(chart_lane_economics)
                    .where(
                        chart_lane_economics.c.study_id == study_id,
                        chart_lane_economics.c.decision_end
                        == sa.func.cast(k_mixed, sa.DateTime(timezone=True)),
                    )
                )
                == 0
            )
            # Re-insert k_mixed cleanly for API tests below.
            assert (
                publish_decision_lane_economics(
                    conn, study_id, k_mixed, ov_mixed, authority=rep_auth
                )
                is True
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

        # Live /v2/.../chart API checks with explicit disclosure authority (REV01).
        auth_state = {"active": True}
        live_auth = LaneEconomicsDisclosureAuthority(
            authority_id="D-ECON-1-R1",
            study_id=study_id,
            qualification_id=qid,
            scope_kind="REPRESENTATIVE_SELECTION",
            allowed_decisions=frozenset({k_mixed, k_closed}),
            is_active_check=lambda: auth_state["active"],
        )

        # REV01: Without disclosure authority, populated overlay fails closed (503).
        api_no_auth = ResearchAPI(engine, "sf514-study", fictional_id=study_id)
        assert api_no_auth.request(f"/v2/studies/sf514-study/decisions/{k_mixed}/chart")[0] == 503
        # Unpopulated charted decision still returns 200 with WITHHELD / NOT_APPROVED.
        assert api_no_auth.request(f"/v2/studies/sf514-study/decisions/{k_unpop}/chart")[0] == 200

        api = ResearchAPI(
            engine,
            "sf514-study",
            fictional_id=study_id,
            lane_economics_authority=live_auth,
        )
        st, body = api.request(f"/v2/studies/sf514-study/decisions/{k_mixed}/chart")
        assert st == 200
        # REV06: Measured response budget strictly within 256 KiB.
        assert len(body) <= 256 * 1024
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

        # Unsupported (all-CENSORED) decision preserves UNAVAILABLE / UNSUPPORTED (REV-ECON-R1-06).
        st_nc, body_nc = api.request(f"/v2/studies/sf514-study/decisions/{k_no_chart}/chart")
        assert st_nc == 200
        assert json.loads(body_nc)["chart"] == {
            "status": "UNAVAILABLE",
            "reason_code": "UNSUPPORTED",
        }

        # REV05: Disclosure authority revoked BETWEEN Transaction 1 and Transaction 2 -> 503.
        snap_calls = {"n": 0}

        def revoke_on_second_snapshot() -> LaneEconomicsDisclosureAuthority:
            snap_calls["n"] += 1
            return LaneEconomicsDisclosureAuthority(
                authority_id="D-ECON-1-R1",
                study_id=study_id,
                qualification_id=qid,
                scope_kind="REPRESENTATIVE_SELECTION",
                allowed_decisions=frozenset({k_mixed, k_closed}),
                active=(snap_calls["n"] == 1),
            )

        api_revoking = ResearchAPI(
            engine,
            "sf514-study",
            fictional_id=study_id,
            lane_economics_authority=revoke_on_second_snapshot,
        )
        rv_st, rv_body = api_revoking.request(f"/v2/studies/sf514-study/decisions/{k_mixed}/chart")
        assert snap_calls["n"] == 2
        assert rv_st == 503
        assert json.loads(rv_body)["code"] == "EVIDENCE_UNAVAILABLE"

        # REV05: Consistent-digest wrong lifecycle (EXPIRED -> SAVED) -> 503.
        # Capture actual persisted row identity & digest before mutation so bad_digest is
        # cryptographically self-consistent and restoration is exact.
        with engine.begin() as conn:
            orig_expired_row = conn.execute(
                sa.select(
                    chart_lane_economics.c.opportunity_id,
                    chart_lane_economics.c.result_sha256,
                    chart_lane_economics.c.r_status,
                    chart_lane_economics.c.r_reason_code,
                    chart_lane_economics.c.r_text,
                    chart_lane_economics.c.overlay_sha256,
                ).where(
                    chart_lane_economics.c.study_id == study_id,
                    chart_lane_economics.c.decision_end
                    == sa.func.cast(k_mixed, sa.DateTime(timezone=True)),
                    chart_lane_economics.c.path == "BTC_OHLC_PATH_V1",
                    chart_lane_economics.c.profile == "ADVERSE_RAW",
                )
            ).one()
        bad_digest = compute_overlay_sha256(
            study_id=study_id,
            qualification_id=qid,
            classification="FICTIONAL",
            decision_end=k_mixed,
            path="BTC_OHLC_PATH_V1",
            profile="ADVERSE_RAW",
            source_schema=SOURCE_SCHEMA,
            source_field=SOURCE_FIELD,
            opportunity_id=orig_expired_row.opportunity_id,
            result_sha256=orig_expired_row.result_sha256,
            r_status="SAVED",
            r_reason_code=None,
            r_text="3.25",
        )
        with engine.begin() as conn:
            conn.execute(
                sa.update(chart_lane_economics)
                .where(
                    chart_lane_economics.c.study_id == study_id,
                    chart_lane_economics.c.decision_end
                    == sa.func.cast(k_mixed, sa.DateTime(timezone=True)),
                    chart_lane_economics.c.path == "BTC_OHLC_PATH_V1",
                    chart_lane_economics.c.profile == "ADVERSE_RAW",
                )
                .values(
                    r_status="SAVED",
                    r_reason_code=None,
                    r_text="3.25",
                    overlay_sha256=bad_digest,
                )
            )
        cd_st, cd_body = api.request(f"/v2/studies/sf514-study/decisions/{k_mixed}/chart")
        assert cd_st == 503
        assert json.loads(cd_body)["code"] == "EVIDENCE_UNAVAILABLE"
        # Restore exact captured EXPIRED row.
        with engine.begin() as conn:
            conn.execute(
                sa.update(chart_lane_economics)
                .where(
                    chart_lane_economics.c.study_id == study_id,
                    chart_lane_economics.c.decision_end
                    == sa.func.cast(k_mixed, sa.DateTime(timezone=True)),
                    chart_lane_economics.c.path == "BTC_OHLC_PATH_V1",
                    chart_lane_economics.c.profile == "ADVERSE_RAW",
                )
                .values(
                    r_status=orig_expired_row.r_status,
                    r_reason_code=orig_expired_row.r_reason_code,
                    r_text=orig_expired_row.r_text,
                    overlay_sha256=orig_expired_row.overlay_sha256,
                )
            )
        assert api.request(f"/v2/studies/sf514-study/decisions/{k_mixed}/chart")[0] == 200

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


def test_sf514_no_eligible_candidate_uncharted_no_substitution_and_authentic_pin_mismatch() -> None:
    """REV01 & REV02: NO_ELIGIBLE_CANDIDATE, no silent substitution, authentic pin mismatch."""
    import hashlib
    from decimal import Decimal

    from signalforge.config.identity import canonical_config_json

    engine = _disposable_engine()
    lane_source_bytes: dict[tuple[str, str], bytes] = {}
    lane_digests: dict[tuple[str, str], str] = {}
    view_closed = _shifted_view(FIXTURE_VIEW, 30, all_closed=True)
    k_earlier_uncharted = (IS_START + timedelta(minutes=5)).isoformat()
    k_charted_closed = view_closed["decision"]["signal_interval_end"]
    sig_start = view_closed["decision"]["signal_interval_start"]

    for path, profile in sorted(LANES):
        lane = view_closed["lanes"][profile][path]
        doc: dict[str, object] = {
            "scenario_result_id": "e" * 64,
            "manifest": {
                "strategy": {"strategy_id": "btc_momentum_baseline_v0"},
                "session_and_window": {
                    "is_start": IS_START.isoformat(),
                    "oos_start": IS_END.isoformat(),
                },
            },
            "result": {
                "schema_version": SOURCE_SCHEMA,
                "execution_valid": False,
                "certainty": "SCENARIO_CONDITIONED",
                "outcomes": [
                    {
                        "opportunity_id": f"auth-opp-{path}-{profile}",
                        "signal_interval_start": sig_start,
                        "signal_interval_end": k_charted_closed,
                        "state": lane["state"],
                        "reason": lane["reason"],
                        "entry_bucket": lane["entry_bucket"],
                        "exit_bucket": lane["exit_bucket"],
                        "terminal_event_bucket": lane["terminal_event_bucket"],
                        "r": Decimal("1.25") if path == "BTC_OHLC_PATH_V1" else Decimal("-1.00"),
                    }
                ],
            },
        }
        raw = (canonical_config_json(doc) + "\n").encode("utf-8")
        lane_source_bytes[(path, profile)] = raw
        lane_digests[(path, profile)] = hashlib.sha256(raw).hexdigest()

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
                    "result_sha256": lane_digests[(path, profile)],
                    "oracle_sha256": "3" * 64,
                    "custody_sha256": "4" * 64,
                }
                for index, (path, profile) in enumerate(sorted(LANES))
            ],
        }
    )
    sid, qid = provenance.study_id(), provenance.qualification_id
    # First test: earlier uncharted matching decision -> explicit UNCHARTED_EARLIEST_CANDIDATE
    # (never silently substitutes later charted decision).
    rows_with_uncharted = tuple(
        sorted(
            [
                *[
                    (k_earlier_uncharted, p, f, "TARGET" if p == "BTC_OHLC_PATH_V1" else "STOP")
                    for p, f in LANES
                ],
                *[
                    (k_charted_closed, p, f, "TARGET" if p == "BTC_OHLC_PATH_V1" else "STOP")
                    for p, f in LANES
                ],
            ]
        )
    )
    sid_uncharted = secrets.token_hex(32)
    qid_uncharted = secrets.token_hex(32)
    rows_charted_only = tuple(
        sorted(
            [
                (k_charted_closed, p, f, "TARGET" if p == "BTC_OHLC_PATH_V1" else "STOP")
                for p, f in LANES
            ]
        )
    )
    try:
        with engine.begin() as conn:
            import_fictional_projection(conn, sid_uncharted, qid_uncharted, rows_with_uncharted)
            publish_fictional_chart(conn, sid_uncharted, view_closed)
            sel_uncharted = select_representative_candidates(conn, sid_uncharted)
            assert sel_uncharted.earliest_four_closed == UNCHARTED_EARLIEST_CANDIDATE
            assert sel_uncharted.earliest_mixed_closed == NO_ELIGIBLE_CANDIDATE

        with engine.begin() as conn:
            assert _publish_projection(conn, sid, qid, rows_charted_only, provenance)
            proj = projection(
                sid, "AUTHENTIC", "a" * 64, {"schema": "sf367-chart-authentic-v1"}, view_closed
            )
            assert publish_chart(conn, sid, proj) is True

            sel = select_representative_candidates(conn, sid)
            assert sel.earliest_four_closed == k_charted_closed
            assert sel.earliest_mixed_closed == NO_ELIGIBLE_CANDIDATE

            auth_rep = LaneEconomicsDisclosureAuthority(
                authority_id="D-ECON-1-R1",
                study_id=sid,
                qualification_id=qid,
                scope_kind="REPRESENTATIVE_SELECTION",
                allowed_decisions=sel.selected_decisions(),
            )

            # REV02: Authentic publication WITHOUT verified source bytes is rejected fail-closed.
            verified_overlays = tuple(
                extract_lane_economics_from_source_bytes(
                    lane_source_bytes[(path, profile)],
                    expected_result_sha256=lane_digests[(path, profile)],
                    study_id=sid,
                    qualification_id=qid,
                    classification="AUTHENTIC",
                    decision_end=k_charted_closed,
                    path=path,
                    profile=profile,
                )[0]
                for path, profile in sorted(LANES)
            )
            with pytest.raises(
                ValueError, match="requires verified scenario-result-v2 source bytes"
            ):
                publish_decision_lane_economics(
                    conn, sid, k_charted_closed, verified_overlays, authority=auth_rep
                )

            # REV02: Self-consistent fabricated overlay carrying CORRECT StudyProvenance pins
            # and valid recomputed digest is rejected because it contradicts verified source bytes.
            fabricated_overlays = _overlays_for_view(
                view_closed,
                study_id=sid,
                qualification_id=qid,
                classification="AUTHENTIC",
                r_by_lane={pair: "9.99" for pair in LANES},
                result_sha_by_lane=lane_digests,
            )
            with pytest.raises(ValueError, match="does not match verified source bytes"):
                publish_decision_lane_economics(
                    conn,
                    sid,
                    k_charted_closed,
                    fabricated_overlays,
                    authority=auth_rep,
                    lane_source_bytes=lane_source_bytes,
                )

            # REV02: Mismatched result_sha256 pin is rejected before persistence.
            bad_pin_overlays = _overlays_for_view(
                view_closed,
                study_id=sid,
                qualification_id=qid,
                classification="AUTHENTIC",
                r_by_lane={pair: "1.25" for pair in LANES},
                result_sha_by_lane={pair: "9" * 64 for pair in LANES},
            )
            with pytest.raises(ValueError, match="Authentic result_sha256 mismatch"):
                publish_decision_lane_economics(
                    conn,
                    sid,
                    k_charted_closed,
                    bad_pin_overlays,
                    authority=auth_rep,
                    lane_source_bytes=lane_source_bytes,
                )

            # REV02: Verified source-byte extraction + mandatory source bytes publishes.
            assert (
                publish_decision_lane_economics(
                    conn,
                    sid,
                    k_charted_closed,
                    verified_overlays,
                    authority=auth_rep,
                    lane_source_bytes=lane_source_bytes,
                )
                is True
            )

            # REV02 & REV05: Readback rejects consistent-digest row with mismatched authentic pin.
            wrong_pins = dict(lane_digests)
            wrong_pins[("BTC_OHLC_PATH_V1", "REFERENCE_RAW")] = "0" * 64
            with pytest.raises(AdapterUnavailable):
                read_decision_lane_economics(
                    conn,
                    sid,
                    k_charted_closed,
                    expected_qid=qid,
                    expected_classification="AUTHENTIC",
                    expected_lane_categories={
                        (p, f): ("TARGET" if p == "BTC_OHLC_PATH_V1" else "STOP")
                        for p, f in LANES
                    },
                    expected_authentic_pins=wrong_pins,
                    authority=auth_rep,
                )
    finally:
        _cleanup_study(engine, sid, qid)
        _cleanup_study(engine, sid_uncharted, qid_uncharted)
        engine.dispose()


def test_sf514_bounded_selection_renewal_budget_at_representative_cardinality() -> None:
    """REV06: Dual-transaction chart renewal with bounded SQL selection stays within budget."""
    import time

    engine = _disposable_engine()
    study_id = secrets.token_hex(32)
    qid = secrets.token_hex(32)
    view_closed = _shifted_view(FIXTURE_VIEW, 0, all_closed=True)
    k_rep = view_closed["decision"]["signal_interval_end"]

    # Populate 500 representative fictional IS decisions (2,000 research_outcomes rows),
    # with all 499 additional decisions strictly AFTER k_rep within IS.
    row_list: list[tuple[str, str, str, str]] = [
        (k_rep, p, f, "TARGET" if p == "BTC_OHLC_PATH_V1" else "STOP") for p, f in LANES
    ]
    from signalforge.explorer.scope import utc

    base_dt = utc(k_rep)
    for idx in range(1, 500):
        dt_iso = (base_dt + timedelta(minutes=5 * idx)).isoformat()
        for p, f in LANES:
            row_list.append((dt_iso, p, f, "TARGET" if p == "BTC_OHLC_PATH_V1" else "STOP"))
    rows = tuple(sorted(row_list))

    try:
        with engine.begin() as conn:
            import_fictional_projection(conn, study_id, qid, rows)
            publish_fictional_chart(conn, study_id, view_closed)
            sel = select_representative_candidates(conn, study_id)
            assert sel.earliest_four_closed == k_rep
            auth = LaneEconomicsDisclosureAuthority(
                authority_id="D-ECON-1-R1",
                study_id=study_id,
                qualification_id=qid,
                scope_kind="REPRESENTATIVE_SELECTION",
                allowed_decisions=sel.selected_decisions(),
            )
            overlays = _overlays_for_view(
                view_closed,
                study_id=study_id,
                qualification_id=qid,
                classification="FICTIONAL",
                r_by_lane={pair: "1.50" for pair in LANES},
            )
            assert (
                publish_decision_lane_economics(conn, study_id, k_rep, overlays, authority=auth)
                is True
            )

        api = ResearchAPI(
            engine,
            "sf514-perf",
            fictional_id=study_id,
            lane_economics_authority=auth,
        )
        timings_ms: list[float] = []
        payload_bytes = 0
        for _ in range(5):
            t0 = time.perf_counter()
            st, body = api.request(f"/v2/studies/sf514-perf/decisions/{k_rep}/chart")
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            assert st == 200
            payload_bytes = len(body)
            assert payload_bytes <= 256 * 1024
            lanes = json.loads(body)["chart"]["view"]["lanes"]
            for p, f in LANES:
                assert lanes[f][p]["r"] == {"status": "SAVED", "value": "1.50"}
            timings_ms.append(elapsed_ms)

        # Renewal budget: each dual-transaction readback must stay well under 250ms
        # (Atlas renewal lease is 15,000ms; bounded SQL selection avoids full-table scans).
        assert max(timings_ms) < 250.0, f"Renewal latency exceeded budget: {timings_ms}"
    finally:
        _cleanup_study(engine, study_id, qid)
        engine.dispose()
