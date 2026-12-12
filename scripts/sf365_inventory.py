"""Owner-local existing-study inventory command; no historical execution."""

import argparse
import os
import resource
import signal
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import sqlalchemy as sa  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from signalforge.explorer.artifact import ArtifactStore, digest  # noqa: E402
from signalforge.explorer.contracts import AdapterUnavailable  # noqa: E402
from signalforge.explorer.create_artifact import (  # noqa: E402
    publication_lock,
    retained_selection,
)
from signalforge.explorer.inventory_import import (  # noqa: E402
    invalidate_admitted_qualification,
    publish_inventory,
    read_admitted_inventory,
    reconcile_inventory,
    require_current_qualification,
)
from signalforge.explorer.local_logs import LocalLogs  # noqa: E402
from signalforge.explorer.runtime_identity import require_disjoint  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """Execute one bounded transaction, reporting only coarse local status."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--retained-config", type=Path)
    parser.add_argument("--qualification", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--reconcile", action="store_true")
    mode.add_argument("--invalidate", action="store_true")
    parser.add_argument("--confirm-local-readiness", action="store_true", required=True)
    args = parser.parse_args(argv)
    logs = None
    engine = None
    phase = "PRECOMMIT"
    if not (args.reconcile or args.invalidate) and (
        args.retained_config is None or args.qualification is None
    ):
        parser.error("import requires --retained-config and --qualification")
    if (args.reconcile or args.invalidate) and (
        args.retained_config is not None or args.qualification is not None
    ):
        parser.error("status operations do not accept original evidence inputs")
    try:
        # Explicit local readiness acknowledgement is not scientific approval.
        # SF-369 and targeted 04 acceptance remain external adoption gates.
        url = make_url(os.environ["SF365_DATABASE_URL"])
        if (url.drivername != "postgresql+psycopg" or url.host not in ("localhost", "127.0.0.1")
                or url.query or not url.database or not url.username):
            raise AdapterUnavailable()
        store = ArtifactStore(args.store)
        logs = LocalLogs(store.root / "logs")
        engine = sa.create_engine(
            url, hide_parameters=True, poolclass=sa.pool.NullPool,
            connect_args={
                "connect_timeout": 5,
                "options": "-c statement_timeout=60000 -c lock_timeout=10000",
            },
        )
        if args.reconcile or args.invalidate:
            with publication_lock(store.root):
                if args.invalidate:
                    phase = "INVALIDATION_PENDING"
                    with engine.begin() as connection:
                        invalidate_admitted_qualification(connection, store, args.case)
                    logs.event("SF365_INVALIDATED")
                    print("SF365_INVALIDATED")
                else:
                    with engine.connect() as connection:
                        reconcile_inventory(connection, store, args.case)
                    logs.event("SF365_RECONCILED")
                    print("SF365_RECONCILED")
            return 0
        selection, custody, candles, raw = retained_selection(
            args.retained_config, args.qualification,
        )
        require_disjoint(store.root, (custody, candles, args.retained_config.parent,
                                      args.qualification.parent, ROOT))
        require_current_qualification(store, args.case, digest(raw))
        limits = selection.limits
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        for kind, ceiling in (
            (resource.RLIMIT_AS, limits.memory_bytes),
            (resource.RLIMIT_CPU, limits.cpu_seconds),
        ):
            soft, hard = resource.getrlimit(kind)
            resource.setrlimit(kind, (ceiling if soft == -1 else min(soft, ceiling), hard))

        def interrupted(signum: int, frame: object) -> None:
            raise AdapterUnavailable()

        for sig in (signal.SIGALRM, signal.SIGXCPU):
            signal.signal(sig, interrupted)
        signal.setitimer(signal.ITIMER_REAL, limits.wall_seconds)
        with publication_lock(store.root):
            logs.event("SF365_IMPORT_START")
            with engine.begin() as connection:
                connection.execute(sa.text("SET LOCAL statement_timeout = '60s'"))
                connection.execute(sa.text("SET LOCAL lock_timeout = '10s'"))
                sid, created = publish_inventory(
                    connection, selection, custody, raw, store, args.case, logs.check,
                )
                before = read_admitted_inventory(connection, sid, store, args.case)
                phase = "COMMIT_UNCERTAIN"
            phase = "COMMITTED_UNVERIFIED"
            with engine.connect() as reader:
                if read_admitted_inventory(reader, sid, store, args.case) != before:
                    raise AdapterUnavailable()
            logs.event("SF365_IMPORT_VERIFIED")
        print("SF365_PUBLISHED" if created else "SF365_ALREADY_PUBLISHED")
        return 0
    except BaseException as exc:
        if logs is not None:
            try:
                logs.event("SF365_IMPORT_UNAVAILABLE", error=exc, mixed=True)
            except Exception:
                pass
        if phase == "COMMITTED_UNVERIFIED":
            print("SF365_COMMITTED_UNVERIFIED — reconcile without originals")
            return 2
        if phase == "COMMIT_UNCERTAIN":
            print("SF365_COMMIT_UNCERTAIN — reconcile without originals")
            return 2
        if phase == "INVALIDATION_PENDING":
            print("SF365_INVALIDATION_PENDING — reconcile invalidation locally")
            return 2
        print("SF365_UNAVAILABLE — inspect private local diagnostics")
        return 1
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        if engine is not None:
            engine.dispose()
        if logs is not None:
            logs.close()


if __name__ == "__main__":
    raise SystemExit(main())
