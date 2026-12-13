"""Actual standalone entry against committed disposable PostgreSQL fixtures."""

import json
import os
import secrets
import shutil
import subprocess
import sys
from datetime import timedelta
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import make_url

from signalforge.explorer.artifact import Registration, metadata, read_private
from signalforge.explorer.contracts import IS_END, IS_START
from signalforge.explorer.inventory_import import authority_identity
from signalforge.explorer.scope import LANES
from signalforge.persistence.research_inventory import (
    _publish_projection,
    import_fictional_projection,
    invalidate_qualification,
)
from signalforge.persistence.research_models import decisions, outcomes, qualifications, studies

ROOT = Path(__file__).resolve().parents[3]
PREFIX = "/v1/studies/fixture-study"
TOKEN = "1" * 64


@pytest.fixture
def committed():
    url = os.environ.get("DATABASE_URL")
    if url is None:
        pytest.skip("DATABASE_URL required for PostgreSQL integration")
    parsed = make_url(url)
    assert parsed.database == "signalforge_test"
    assert parsed.host in ("localhost", "127.0.0.1")
    assert os.environ.get("SIGNALFORGE_DESTRUCTIVE_MIGRATION_TESTS") == "1"
    engine = sa.create_engine(url)
    sid, qid = secrets.token_hex(32), secrets.token_hex(32)
    keys = [(IS_START + timedelta(minutes=n)).isoformat() for n in (5, 10)]
    keys.append(IS_END.isoformat())
    rows = tuple(sorted(
        (key, path, profile,
         ("TARGET" if path == "BTC_OHLC_PATH_V1" else "STOP") if key == keys[0]
         else ("BLOCKED" if profile == "ADVERSE_RAW" else "EXPIRED")
         if key == keys[1] else "CENSORED")
        for key in keys for path, profile in LANES
    ))
    published = False
    try:
        with engine.begin() as conn:
            assert conn.execute(sa.text("SELECT current_database(), current_user")).one() == (
                "signalforge_test", "signalforge",
            )
            assert conn.scalar(sa.text(
                "SELECT description FROM pg_shdescription WHERE objoid = "
                "(SELECT oid FROM pg_database WHERE datname = current_database()) "
                "AND classoid = 'pg_database'::regclass"
            )) == "signalforge:disposable-migration-tests:v1"
            assert import_fictional_projection(conn, sid, qid, rows)
        published = True
        yield engine, url, sid, qid, keys
    finally:
        if published:
            with engine.begin() as conn:
                for table in (outcomes, decisions, studies):
                    conn.execute(table.delete().where(table.c.study_id == sid))
                conn.execute(qualifications.delete().where(
                    qualifications.c.qualification_id == qid,
                ))
        engine.dispose()


def test_actual_entry_browse_filter_page_and_revoke(committed):
    engine, url, sid, qid, keys = committed
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "scripts/sf366_research_api.py"),
         "--alias", "fixture-study", "--fictional-study-id", sid,
         "--confirm-local-readiness"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        env={**os.environ, "SF366_DATABASE_URL": url, "SF366_API_TOKEN": TOKEN},
    )
    try:
        import select

        assert proc.stdout is not None
        assert select.select([proc.stdout], [], [], 20)[0], "API startup timeout"
        line = proc.stdout.readline().strip()
        assert line.startswith("SF366_LISTENING "), line
        port = int(line.split()[1])

        def get(path, status=200, token=TOKEN, method="GET", headers=None):
            connection = HTTPConnection("127.0.0.1", port, timeout=20)
            try:
                connection.request(method, path, headers={
                    "Authorization": "Bearer " + token, **(headers or {}),
                })
                response = connection.getresponse()
                raw = response.read()
                assert response.status == status, raw
                assert response.getheader("Cache-Control") == "no-store, private"
                assert sid.encode() not in raw and qid.encode() not in raw
                return json.loads(raw)
            finally:
                connection.close()

        assert get("/v1/status")["ready"] is True
        assert get("/v1/studies")["studies"][0]["unique_actionable"] == 3
        inventory = get(PREFIX + "/inventory")["inventory"]
        assert inventory["unique_actionable"] == 3
        assert inventory["exact_split_decisions"] == 1
        assert all(s["actionable"] == 3 for s in inventory["scenarios"])
        assert all(s["censored"] == 1 for s in inventory["scenarios"])
        route = PREFIX + "/decisions"
        first = get(route + "?sort=oldest&limit=1")
        assert first["decisions"][0]["decision_id"] == keys[0]
        assert first["total"] == 3 and first["has_more"]
        second = get(route + "?sort=oldest&limit=1&" + urlencode({
            "offset": first["next_offset"], "continuation": first["continuation"],
        }))
        assert second["decisions"][0]["decision_id"] == keys[1]
        third = get(route + "?sort=oldest&limit=1&" + urlencode({
            "offset": second["next_offset"], "continuation": second["continuation"],
        }))
        assert third["decisions"][0]["decision_id"] == keys[2]
        assert not third["has_more"] and third["continuation"] is None
        get(route + "?sort=newest&limit=1&" + urlencode({
            "offset": first["next_offset"], "continuation": first["continuation"],
        }), 400)
        get(route + "?offset=1", 400)
        get(route + "?limit=1&limit=2", 400)
        get(route + "?category=BLOCKED", 400)
        filtered = get(route + "?" + urlencode({
            "path": "BTC_OHLC_PATH_V1", "profile": "ADVERSE_RAW", "category": "BLOCKED",
        }))
        assert filtered["total"] == 1
        assert filtered["decisions"][0]["decision_id"] == keys[1]
        assert get(route + "?from=2025-11-01&to=2025-11-02")["total"] == 0
        assert get(route + "?search=2025-10-31")["total"] == 2
        expected = json.loads((ROOT / "tests/fixtures/sf366/decision-v1.json").read_text())
        assert get(route + "/" + keys[0]) == expected
        get(route + "/unknown", 503)
        get("/v1/studies/unknown/inventory", 503)
        get(route, 404, token="invalid")
        get(route, 404, headers={"Origin": "https://example.invalid"})
        get(route, 405, method="POST")
        # Committed corruption must deny all data routes, not become empty.
        with engine.begin() as conn:
            conn.execute(outcomes.delete().where(
                outcomes.c.study_id == sid, outcomes.c.decision_end == keys[0],
                outcomes.c.path == "BTC_OHLC_PATH_V1",
            ))
        for path in ("/v1/status", "/v1/studies", PREFIX + "/inventory", route):
            assert get(path, 503)["code"] == "EVIDENCE_UNAVAILABLE"
        with engine.begin() as conn:
            invalidate_qualification(conn, qid)
        get(route + "/" + keys[1], 503)
    finally:
        proc.terminate()
        proc.communicate(timeout=20)


def test_actual_entry_authentic_boundary_with_invented_provenance(
    committed, tmp_path, monkeypatch,
):
    # Use the existing real fictional artifact creator; only the persisted
    # research identity is invented, never admit or read authentic evidence.
    from test_research_inventory import _fictional_provenance

    monkeypatch.syspath_prepend(str(ROOT / "tests/unit/explorer"))
    from test_artifact import make_registered_artifact

    engine, url, _, _, keys = committed
    store = make_registered_artifact(tmp_path, monkeypatch)
    reg = Registration.model_validate(metadata(read_private(
        store.root / "registrations/case.json", 4096,
    )))
    provenance = _fictional_provenance().model_copy(update={
        "qualification_id": reg.qualification_sha256,
        "status_authority_sha256": authority_identity(store, "case"),
    })
    sid = provenance.study_id()
    rows = tuple(sorted(
        (keys[0], path, profile, "TARGET") for path, profile in LANES
    ))
    published = False
    processes = []

    def launch(arguments):
        import select

        proc = subprocess.Popen(
            [sys.executable, str(ROOT / "scripts/sf366_research_api.py"),
             "--alias", "fixture-study", "--confirm-local-readiness", *arguments],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            env={**os.environ, "SF366_DATABASE_URL": url, "SF366_API_TOKEN": TOKEN},
        )
        processes.append(proc)
        assert proc.stdout is not None
        assert select.select([proc.stdout], [], [], 30)[0], "API startup timeout"
        return proc.stdout.readline().strip()

    try:
        with engine.begin() as conn:
            assert _publish_projection(conn, sid, provenance.qualification_id, rows, provenance)
        published = True
        # Original directories are removed from the read path; the command
        # has no original inputs, only the canonical private store.
        (tmp_path / "inputs").rename(tmp_path / "originals-offline")
        copy = tmp_path / "stale-copy"
        shutil.copytree(store.root, copy)
        assert launch(["--store", str(copy), "--case", "case"]) == "SF366_UNAVAILABLE"
        line = launch(["--store", str(store.root), "--case", "case"])
        assert line.startswith("SF366_LISTENING "), line
        port = int(line.split()[1])

        def request(path, expected):
            connection = HTTPConnection("127.0.0.1", port, timeout=20)
            try:
                connection.request("GET", path, headers={"Authorization": "Bearer " + TOKEN})
                response = connection.getresponse()
                raw = response.read()
                assert response.status == expected, raw
                for secret in (sid, provenance.qualification_id, "invented-source",
                               provenance.status_authority_sha256, str(store.root)):
                    assert secret.encode() not in raw
                return json.loads(raw)
            finally:
                connection.close()

        catalog = request("/v1/studies", 200)
        assert catalog["data_mode"] == "AUTHENTIC"
        assert catalog["studies"][0]["unique_actionable"] == 1
        assert request(PREFIX + "/decisions/" + keys[0], 200)["decision"]["scenarios"]
        assert request(PREFIX + "/inventory", 200)["inventory"]["unique_actionable"] == 1
        store.set_status("case", permission="ACTIVE", qualification="INVALID")
        for route in ("/v1/status", "/v1/studies", PREFIX + "/inventory",
                      PREFIX + "/decisions", PREFIX + "/decisions/" + keys[0]):
            assert request(route, 503)["code"] == "EVIDENCE_UNAVAILABLE"
    finally:
        for proc in processes:
            if proc.poll() is None:
                proc.terminate()
            proc.communicate(timeout=20)
        if published:
            with engine.begin() as conn:
                for table in (outcomes, decisions, studies):
                    conn.execute(table.delete().where(table.c.study_id == sid))
                conn.execute(qualifications.delete().where(
                    qualifications.c.qualification_id == provenance.qualification_id,
                ))
