"""Run the actual SF366 and built Atlas browser path on a disposable fictional database."""

import argparse
import json
import os
import re
import secrets
import select
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from http.client import HTTPConnection
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.engine import make_url

from signalforge.explorer.contracts import IS_END, IS_START
from signalforge.explorer.scope import LANES
from signalforge.persistence.research_inventory import (
    _digest,
    _load,
    import_fictional_projection,
    invalidate_qualification,
)
from signalforge.persistence.research_models import decisions, outcomes, qualifications, studies

ROOT = Path(__file__).resolve().parents[1]
ROLE = "sf335_fixture_reader"
# The v2 reader must distinguish a missing chart from partial persistence
# even for this categorical fixture. Keep grants and teardown symmetric.
TABLES = (
    "research_qualifications, research_studies, research_decisions, research_outcomes, "
    "research_charts, research_chart_lanes, research_chart_candles"
)
FIRST = (IS_START + timedelta(minutes=5)).isoformat()
SECOND = (IS_START + timedelta(minutes=10)).isoformat()


def disposable_engine():
    """Reject unmarked or non-loopback databases before test fixture writes."""
    url = make_url(os.environ["DATABASE_URL"])
    if (url.drivername != "postgresql+psycopg" or url.host not in ("localhost", "127.0.0.1")
            or url.database != "signalforge_test" or url.username != "signalforge"
            or url.query or os.environ.get("SIGNALFORGE_DESTRUCTIVE_MIGRATION_TESTS") != "1"):
        raise RuntimeError("Not a disposable test database")
    engine = sa.create_engine(url, hide_parameters=True)
    with engine.connect() as conn:
        if conn.execute(sa.text("SELECT current_database(), current_user")).one() != (
            "signalforge_test", "signalforge",
        ):
            raise RuntimeError("Wrong test database identity")
        if conn.scalar(sa.text(
            "SELECT description FROM pg_shdescription WHERE objoid = "
            "(SELECT oid FROM pg_database WHERE datname = current_database()) "
            "AND classoid = 'pg_database'::regclass"
        )) != "signalforge:disposable-migration-tests:v1":
            raise RuntimeError("Missing disposable database marker")
    return engine


def identity():
    """Require exact test identities supplied by the probe, never original evidence."""
    sid, qid = os.environ["SF335_TEST_STUDY"], os.environ["SF335_TEST_QUALIFICATION"]
    if not all(re.fullmatch(r"[0-9a-f]{64}", v) for v in (sid, qid)):
        raise RuntimeError("Invalid test fixture identity")
    return sid, qid


def mutate(action):
    """Change only the disposable fictional projection or its qualification."""
    sid, qid = identity()
    engine = disposable_engine()
    try:
        with engine.begin() as conn:
            rows, count, actual_qid, raw = _load(conn, sid)
            if count != 3 or actual_qid != qid or raw is not None:
                raise RuntimeError("Wrong fictional fixture")
            if action == "invalidate":
                before = _digest(rows)
                invalidate_qualification(conn, qid)
                if conn.scalar(sa.select(studies.c.projection_sha256).where(
                    studies.c.study_id == sid,
                )) != before:
                    raise RuntimeError("Invalidation changed the projection")
            elif action == "change":
                changed = tuple(
                    (key, path, profile, "STOP")
                    if (key, path, profile) == (FIRST, "BTC_OHLC_PATH_V1", "ADVERSE_RAW")
                    else (key, path, profile, category)
                    for key, path, profile, category in rows
                )
                if changed == rows:
                    raise RuntimeError("Fixture already changed")
                conn.execute(outcomes.update().where(
                    outcomes.c.study_id == sid,
                    outcomes.c.decision_end == datetime.fromisoformat(FIRST),
                    outcomes.c.path == "BTC_OHLC_PATH_V1",
                    outcomes.c.profile == "ADVERSE_RAW",
                ).values(category="STOP"))
                conn.execute(studies.update().where(studies.c.study_id == sid).values(
                    projection_sha256=_digest(changed),
                ))
                if _load(conn, sid)[:2] != (changed, count):
                    raise RuntimeError("Changed fixture not valid")
            else:
                raise RuntimeError("Unsupported probe action")
    finally:
        engine.dispose()


def launch_api(reader_url, sid, token):
    """Use the real standalone production entry and a dedicated reader."""
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "scripts/sf366_research_api.py"),
         "--alias", "fixture-study", "--fictional-study-id", sid, "--confirm-local-readiness"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        env={**os.environ, "SF366_DATABASE_URL": reader_url, "SF366_API_TOKEN": token},
    )
    try:
        if proc.stdout is None or not select.select([proc.stdout], [], [], 20)[0]:
            raise RuntimeError("SF366 startup timeout")
        line = proc.stdout.readline().strip()
        if not re.fullmatch(r"SF366_LISTENING [0-9]+", line):
            raise RuntimeError("SF366 startup denied")
        port = int(line.split()[1])
        for operation in ("ready", "status"):
            connection = HTTPConnection("127.0.0.1", port, timeout=20)
            try:
                connection.request("GET", "/v1/" + operation, headers={
                    "Authorization": "Bearer " + token,
                })
                response = connection.getresponse()
                payload = json.loads(response.read())
                if (response.status != 200 or
                        response.getheader("Cache-Control") != "no-store, private"):
                    raise RuntimeError("Direct fictional API preflight denied")
                expected = (
                    "sf335-backend-ready-v1" if operation == "ready" else "sf-research-api-v1"
                )
                if payload.get("schema") != expected:
                    raise RuntimeError("Direct fictional API preflight invalid schema")
                if operation == "status" and (payload.get("data_mode") != "FICTIONAL"
                                              or payload.get("ready") is not True):
                    raise RuntimeError("Direct fictional API not ready")
                print("SF335_DIRECT_API", operation, response.status, flush=True)
            finally:
                connection.close()
        return proc, port
    except BaseException:
        stop(proc)
        raise


def stop(proc):
    """Terminate only the subprocess owned by this probe."""
    if proc.poll() is None:
        proc.terminate()
    try:
        proc.communicate(timeout=20)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate(timeout=5)


def browser(runner, env, port, token, phase):
    """Run isolated Chromium against the built local Atlas worker."""
    atlas = Path(env["ATLAS_ROOT"]).resolve()
    bindings = atlas / ".output/server/.dev.vars"
    # Wrangler loads this private local-only file next to its generated config.
    # Never overwrite a pre-existing configuration or pass the token on the CLI.
    fd = os.open(bindings, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(
                "SF335_CONNECTED_MODE=fictional\n"
                f"SF335_CONNECTED_API_ORIGIN=http://127.0.0.1:{port}\n"
                f"SF335_CONNECTED_API_TOKEN={token}\n"
            )
        subprocess.run(
            ["node", "node_modules/@playwright/test/cli.js", "test",
             "--config", "connected.config.mjs", "--grep", phase],
            cwd=runner, env=env, check=True, timeout=240,
        )
    finally:
        bindings.unlink()


def run(runner):
    """Seed, browse, change, disconnect, restart and invalidate fictional evidence."""
    engine = disposable_engine()
    sid, qid, token, password = (secrets.token_hex(32) for _ in range(4))
    rows = tuple(sorted(
        (key, path, profile,
         ("TARGET" if path == "BTC_OHLC_PATH_V1" else "STOP") if key == FIRST
         else ("BLOCKED" if profile == "ADVERSE_RAW" else "EXPIRED")
         if key == SECOND else "CENSORED")
        for key in (FIRST, SECOND, IS_END.isoformat()) for path, profile in LANES
    ))
    published = False
    processes = []
    try:
        with engine.begin() as conn:
            if conn.scalar(sa.select(sa.func.count()).select_from(studies)) != 0:
                raise RuntimeError("Probe requires an empty disposable research inventory")
            if conn.scalar(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {
                "role": ROLE,
            }) is not None:
                raise RuntimeError("Probe role already exists")
            if not import_fictional_projection(conn, sid, qid, rows):
                raise RuntimeError("Fixture import failed")
            # Password is generated hex, role/table names are fixed constants.
            conn.execute(sa.text(f"CREATE ROLE {ROLE} LOGIN PASSWORD '{password}'"))
            conn.execute(sa.text(f"GRANT USAGE ON SCHEMA public TO {ROLE}"))
            conn.execute(sa.text(f"GRANT SELECT ON {TABLES} TO {ROLE}"))
        published = True
        reader_url = make_url(os.environ["DATABASE_URL"]).set(
            username=ROLE, password=password,
        ).render_as_string(hide_password=False)
        with tempfile.TemporaryDirectory(prefix="sf335-fictional-") as temp:
            cursor = Path(temp) / "old-continuation.json"
            env = {
                **os.environ, "SF335_TEST_STUDY": sid, "SF335_TEST_QUALIFICATION": qid,
                "SF335_TEST_ROOT": str(ROOT), "SF335_TEST_PYTHON": sys.executable,
                "SF335_TEST_CURSOR_FILE": str(cursor), "WRANGLER_SEND_METRICS": "false",
                "CLOUDFLARE_LOAD_DEV_VARS_FROM_DOT_ENV": "false",
            }
            proc, port = launch_api(reader_url, sid, token)
            processes.append(proc)
            browser(runner, {**env, "SF335_TEST_API_PID": str(proc.pid)}, port, token,
                    "connected workflow")
            stop(proc)
            stale = json.loads(cursor.read_text(encoding="utf-8"))
            if not isinstance(stale, str) or not re.fullmatch(r"[0-9a-f]{64}", stale):
                raise RuntimeError("Missing restart test continuation")
            # Test-only retained continuation; never stored by the application.
            proc, port = launch_api(reader_url, sid, token)
            processes.append(proc)
            browser(runner, {**env, "SF335_TEST_OLD_CONTINUATION": stale}, port, token,
                    "fresh after restart")
        print("SF335_FICTIONAL_PROBE_PASS")
    finally:
        for proc in processes:
            stop(proc)
        if published:
            with engine.begin() as conn:
                for table in (outcomes, decisions, studies):
                    conn.execute(table.delete().where(table.c.study_id == sid))
                conn.execute(qualifications.delete().where(
                    qualifications.c.qualification_id == qid,
                ))
                conn.execute(sa.text(f"REVOKE SELECT ON {TABLES} FROM {ROLE}"))
                conn.execute(sa.text(f"REVOKE USAGE ON SCHEMA public FROM {ROLE}"))
                conn.execute(sa.text(f"DROP ROLE {ROLE}"))
        engine.dispose()


def main():
    """Keep failures fixed and avoid reflecting connection details or test secrets."""
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("run", "change", "invalidate"))
    parser.add_argument("--runner", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "run":
            if args.runner is None:
                raise RuntimeError("Browser runner required")
            run(args.runner.resolve())
        else:
            mutate(args.action)
        return 0
    except Exception:
        print("SF335_FICTIONAL_PROBE_FAILED", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
