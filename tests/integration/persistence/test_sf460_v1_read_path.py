"""Real-PostgreSQL equivalence, negative tamper, and TOCTOU tests for SF-460."""

from __future__ import annotations

import json
import os
import secrets
import shutil
from datetime import timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Engine, make_url

from signalforge.explorer import research_api as api_mod
from signalforge.explorer.artifact import ArtifactStore, Registration, metadata, read_private
from signalforge.explorer.contracts import IS_END, IS_START, AdapterUnavailable
from signalforge.explorer.inventory_import import authority_identity
from signalforge.explorer.research_api import ResearchAPI
from signalforge.explorer.scope import LANES, utc
from signalforge.persistence.research_inventory import (
    Projection,
    _decision_lanes_sql,
    _digest,
    _inventory,
    _inventory_sql,
    _load,
    _publish_projection,
    _verify_projection_sql,
    import_fictional_projection,
)
from signalforge.persistence.research_models import decisions, outcomes, qualifications, studies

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
            "signalforge_test", "signalforge",
        )
        assert conn.scalar(sa.text(
            "SELECT description FROM pg_shdescription WHERE objoid = "
            "(SELECT oid FROM pg_database WHERE datname = current_database()) "
            "AND classoid = 'pg_database'::regclass"
        )) == "signalforge:disposable-migration-tests:v1"
    return engine


def _sample_rows() -> tuple[Projection, list[str]]:
    keys = [
        (IS_START + timedelta(minutes=5)).isoformat(),
        (IS_START + timedelta(minutes=10)).isoformat(),
        (IS_START + timedelta(minutes=15)).isoformat(),
        IS_END.isoformat(),
    ]
    rows_list: list[tuple[str, str, str, str]] = []
    for path, profile in sorted(LANES):
        rows_list.append(
            (keys[0], path, profile, "TARGET" if path == "BTC_OHLC_PATH_V1" else "STOP")
        )
        rows_list.append(
            (keys[1], path, profile, "BLOCKED" if profile == "ADVERSE_RAW" else "EXPIRED")
        )
        rows_list.append(
            (keys[2], path, profile, "UNSUPPORTED" if path == "BTC_OHLC_PATH_V1" else "CENSORED")
        )
        rows_list.append(
            (keys[3], path, profile, "CENSORED" if profile == "REFERENCE_RAW" else "BLOCKED")
        )
    return tuple(sorted(rows_list)), keys


@pytest.fixture
def sf460_study():
    engine = _disposable_engine()
    sid, qid = secrets.token_hex(32), secrets.token_hex(32)
    rows, keys = _sample_rows()
    try:
        with engine.begin() as conn:
            assert import_fictional_projection(conn, sid, qid, rows)
        yield engine, sid, qid, rows, keys
    finally:
        with engine.begin() as conn:
            for table in (outcomes, decisions, studies):
                conn.execute(table.delete().where(table.c.study_id == sid))
            conn.execute(qualifications.delete().where(qualifications.c.qualification_id == qid))
        engine.dispose()


def test_sf460_sql_verifier_and_slim_load_match_python_populated_and_empty(sf460_study) -> None:
    engine, sid, qid, rows, keys = sf460_study
    with engine.connect() as conn:
        loaded_rows, count, loaded_qid, loaded_prov = _load(conn, sid)
        header = _verify_projection_sql(conn, sid)
        inv_sql = _inventory_sql(conn, sid, header.decision_count)
        lanes_sql = _decision_lanes_sql(conn, sid, keys[0])

    assert loaded_rows == rows
    assert count == len(keys)
    assert loaded_qid == qid
    assert loaded_prov is None
    assert header.qualification_id == qid
    assert header.decision_count == len(keys)
    assert header.projection_sha256 == _digest(rows)
    assert header.classification == "FICTIONAL"
    assert header.identity is None
    assert inv_sql == _inventory(rows, count)
    assert lanes_sql == [
        {
            "path": path, "profile": profile, "category": category,
            "membership": "BLOCKED" if category == "BLOCKED" else "CREATED",
        }
        for stamp, path, profile, category in rows
        if stamp == keys[0]
    ]
    # Non-canonical ISO timestamp (Z suffix) must be rejected.
    with engine.connect() as conn, pytest.raises(AdapterUnavailable):
        _decision_lanes_sql(conn, sid, keys[0].replace("+00:00", "Z"))

    # Empty study (decision_count == 0) must match Python _digest(()) and _load().
    empty_sid, empty_qid = secrets.token_hex(32), secrets.token_hex(32)
    try:
        with engine.begin() as conn:
            assert import_fictional_projection(conn, empty_sid, empty_qid, ())
        with engine.connect() as conn:
            e_rows, e_count, e_qid, e_prov = _load(conn, empty_sid)
            e_header = _verify_projection_sql(conn, empty_sid)
            e_inv = _inventory_sql(conn, empty_sid, e_header.decision_count)
        assert e_rows == () and e_count == 0 and e_qid == empty_qid and e_prov is None
        assert e_header.decision_count == 0
        assert e_header.projection_sha256 == _digest(())
        assert e_inv == _inventory((), 0)
    finally:
        with engine.begin() as conn:
            conn.execute(studies.delete().where(studies.c.study_id == empty_sid))
            conn.execute(
                qualifications.delete().where(qualifications.c.qualification_id == empty_qid)
            )


def test_sf460_v1_routes_and_continuation_hmac_roundtrip(sf460_study) -> None:
    engine, sid, _, rows, keys = sf460_study
    api = ResearchAPI(engine, "sf460-study", fictional_id=sid)

    status, body = api.request("/v1/status")
    assert status == 200
    assert json.loads(body)["ready"] is True

    status, body = api.request("/v1/studies")
    assert status == 200
    assert json.loads(body)["studies"][0]["unique_actionable"] == len(keys)

    status, body = api.request("/v1/studies/sf460-study/inventory")
    assert status == 200
    assert json.loads(body)["inventory"] == _inventory(rows, len(keys))

    status, body = api.request(f"/v1/studies/sf460-study/decisions/{keys[0]}")
    assert status == 200
    detail = json.loads(body)["decision"]
    assert detail["decision_id"] == keys[0]
    assert len(detail["scenarios"]) == 4

    # Non-canonical timestamp rejected with 503.
    status, _ = api.request(f"/v1/studies/sf460-study/decisions/{keys[0].replace('+00:00', 'Z')}")
    assert status == 503

    # Paginated decisions + continuation HMAC verification unchanged.
    status, page1_raw = api.request("/v1/studies/sf460-study/decisions?limit=2&sort=oldest")
    assert status == 200
    page1 = json.loads(page1_raw)
    assert page1["has_more"] is True
    token = page1["continuation"]
    status, page2_raw = api.request(
        f"/v1/studies/sf460-study/decisions?limit=2&sort=oldest&offset=2&continuation={token}",
    )
    assert status == 200
    assert [d["decision_id"] for d in json.loads(page2_raw)["decisions"]] == keys[2:4]


@pytest.mark.parametrize(
    "corruption",
    [
        "category_mutation",
        "orphan_decision",
        "decision_count_mismatch",
        "projection_sha_mismatch",
        "invalid_qualification",
    ],
)
def test_sf460_negative_tamper_fails_closed(sf460_study, corruption: str) -> None:
    engine, sid, qid, _, keys = sf460_study
    api = ResearchAPI(engine, "sf460-study", fictional_id=sid)

    with engine.begin() as conn:
        if corruption == "category_mutation":
            conn.execute(
                outcomes.update()
                .where(
                    outcomes.c.study_id == sid,
                    outcomes.c.decision_end == utc(keys[0]),
                    outcomes.c.path == "BTC_OHLC_PATH_V1",
                    outcomes.c.profile == "REFERENCE_RAW",
                )
                .values(category="STOP")
            )
        elif corruption == "orphan_decision":
            conn.execute(
                outcomes.delete().where(
                    outcomes.c.study_id == sid,
                    outcomes.c.decision_end == utc(keys[0]),
                    outcomes.c.path == "BTC_OHLC_PATH_V1",
                    outcomes.c.profile == "REFERENCE_RAW",
                )
            )
        elif corruption == "decision_count_mismatch":
            conn.execute(
                studies.update()
                .where(studies.c.study_id == sid)
                .values(decision_count=len(keys) + 1)
            )
        elif corruption == "projection_sha_mismatch":
            conn.execute(
                studies.update()
                .where(studies.c.study_id == sid)
                .values(projection_sha256="0" * 64)
            )
        elif corruption == "invalid_qualification":
            conn.execute(
                qualifications.update()
                .where(qualifications.c.qualification_id == qid)
                .values(valid=False)
            )

    with engine.connect() as conn, pytest.raises(AdapterUnavailable):
        _verify_projection_sql(conn, sid)

    for route in (
        "/v1/status",
        "/v1/studies",
        "/v1/studies/sf460-study/inventory",
        f"/v1/studies/sf460-study/decisions/{keys[0]}",
    ):
        status, body = api.request(route)
        assert status == 503
        assert json.loads(body) == {"schema": "sf-research-api-v1", "code": "EVIDENCE_UNAVAILABLE"}


def test_sf460_db_constraints_reject_invalid_split_and_subsecond_timestamp(sf460_study) -> None:
    """Confirm PostgreSQL schema constraints also reject out-of-grid and invalid IS_END rows."""
    engine, sid, _, _, _ = sf460_study
    with pytest.raises(sa.exc.IntegrityError):
        with engine.begin() as conn:
            conn.execute(
                outcomes.update()
                .where(
                    outcomes.c.study_id == sid,
                    outcomes.c.decision_end == IS_END,
                    outcomes.c.path == "BTC_OHLC_PATH_V1",
                    outcomes.c.profile == "REFERENCE_RAW",
                )
                .values(category="TARGET")
            )
    with pytest.raises(sa.exc.IntegrityError):
        with engine.begin() as conn:
            bad_ts = IS_START + timedelta(minutes=5, microseconds=123456)
            conn.execute(decisions.insert().values(study_id=sid, decision_end=bad_ts))


@pytest.mark.parametrize("concurrent_change", ["invalidate_qualification", "mutate_outcome"])
def test_sf460_concurrent_change_between_tx1_and_tx2_fails_closed(
    sf460_study, monkeypatch: pytest.MonkeyPatch, concurrent_change: str,
) -> None:
    """Prove Transaction 2 runs in a genuinely new DB snapshot and catches committed changes."""
    engine, sid, qid, _, keys = sf460_study
    api = ResearchAPI(engine, "sf460-study", fictional_id=sid)
    real_wire = api_mod.wire
    fired = {"done": False}

    def commit_concurrent_change(value: object) -> bytes:
        encoded_bytes = real_wire(value)
        if not fired["done"] and isinstance(value, dict) and "inventory" in value:
            fired["done"] = True
            with engine.begin() as other_conn:
                if concurrent_change == "invalidate_qualification":
                    other_conn.execute(
                        qualifications.update()
                        .where(qualifications.c.qualification_id == qid)
                        .values(valid=False)
                    )
                else:
                    other_conn.execute(
                        outcomes.update()
                        .where(
                            outcomes.c.study_id == sid,
                            outcomes.c.decision_end == utc(keys[0]),
                            outcomes.c.path == "BTC_OHLC_PATH_V1",
                            outcomes.c.profile == "REFERENCE_RAW",
                        )
                        .values(category="STOP")
                    )
        return encoded_bytes

    monkeypatch.setattr(api_mod, "wire", commit_concurrent_change)
    status, body = api.request("/v1/studies/sf460-study/inventory")
    assert fired["done"] is True
    assert status == 503
    assert json.loads(body) == {"schema": "sf-research-api-v1", "code": "EVIDENCE_UNAVAILABLE"}


def test_sf460_authentic_shaped_v1_retrieval_authority_and_revocation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Authentic-shaped synthetic coverage for _request_verified_sql (REV-06).

    Covers successful retrieval, provenance/authority mismatch, and pre/post
    store revocation (projection.revoked and view.revoked) using invented
    synthetic provenance only.
    """
    monkeypatch.syspath_prepend(str(ROOT / "tests/integration/persistence"))
    monkeypatch.syspath_prepend(str(ROOT / "tests/unit/explorer"))
    from test_artifact import make_registered_artifact
    from test_research_inventory import _fictional_provenance

    engine = _disposable_engine()
    store = make_registered_artifact(tmp_path, monkeypatch)
    reg = Registration.model_validate(metadata(read_private(
        store.root / "registrations/case.json", 4096,
    )))
    provenance = _fictional_provenance().model_copy(update={
        "qualification_id": reg.qualification_sha256,
        "status_authority_sha256": authority_identity(store, "case"),
    })
    sid = provenance.study_id()
    rows, keys = _sample_rows()
    published = False
    try:
        with engine.begin() as conn:
            assert _publish_projection(conn, sid, provenance.qualification_id, rows, provenance)
        published = True

        api = ResearchAPI(engine, "auth-study", store=store, case="case")

        # 1. Successful authentic-shaped retrieval across all optimised /v1 routes.
        status, body = api.request("/v1/status")
        assert status == 200
        assert json.loads(body)["data_mode"] == "AUTHENTIC"

        status, body = api.request("/v1/studies")
        assert status == 200
        study = json.loads(body)["studies"][0]
        assert study["unique_actionable"] == len(keys)
        assert study["strategy_id"] == provenance.strategy_id
        assert study["strategy_version"] == provenance.strategy_version

        status, body = api.request("/v1/studies/auth-study/inventory")
        assert status == 200
        assert json.loads(body)["inventory"] == _inventory(rows, len(keys))

        status, body = api.request(f"/v1/studies/auth-study/decisions/{keys[0]}")
        assert status == 200
        assert len(json.loads(body)["decision"]["scenarios"]) == 4

        # 2. Authority mismatch (copied store has different device/inode identity) denies.
        copied_root = tmp_path / "copied-store"
        shutil.copytree(store.root, copied_root)
        api.store = ArtifactStore(copied_root)
        for route in (
            "/v1/status",
            "/v1/studies",
            "/v1/studies/auth-study/inventory",
            f"/v1/studies/auth-study/decisions/{keys[0]}",
        ):
            assert api.request(route)[0] == 503
        api.store = store

        # 3. Post-snapshot store revocation (written after Tx1 wire, before post-snapshot check).
        real_wire = api_mod.wire
        revoked_mid = {"done": False}

        def revoke_after_tx1(value: object) -> bytes:
            out = real_wire(value)
            if not revoked_mid["done"] and isinstance(value, dict) and "inventory" in value:
                revoked_mid["done"] = True
                (store.root / "projection.revoked").write_text("revoked mid-request")
            return out

        monkeypatch.setattr(api_mod, "wire", revoke_after_tx1)
        assert api.request("/v1/studies/auth-study/inventory")[0] == 503
        assert revoked_mid["done"] is True
        monkeypatch.setattr(api_mod, "wire", real_wire)

        # 4. Pre-snapshot store revocation (projection.revoked and view.revoked) denies all routes.
        for marker in ("projection.revoked", "view.revoked"):
            for name in ("projection.revoked", "view.revoked"):
                p = store.root / name
                if p.exists():
                    p.unlink()
            (store.root / marker).write_text("revoked pre-request")
            for route in (
                "/v1/status",
                "/v1/studies",
                "/v1/studies/auth-study/inventory",
                f"/v1/studies/auth-study/decisions/{keys[0]}",
            ):
                assert api.request(route)[0] == 503
        (store.root / "view.revoked").unlink()
        assert api.request("/v1/status")[0] == 200

        # 5. Provenance hash mismatch in DB denies fail-closed.
        with engine.begin() as conn:
            conn.execute(
                studies.update()
                .where(studies.c.study_id == sid)
                .values(provenance_sha256="0" * 64)
            )
        assert api.request("/v1/studies")[0] == 503
    finally:
        if published:
            with engine.begin() as conn:
                for table in (outcomes, decisions, studies):
                    conn.execute(table.delete().where(table.c.study_id == sid))
                conn.execute(
                    qualifications.delete().where(
                        qualifications.c.qualification_id == provenance.qualification_id
                    )
                )
        engine.dispose()
