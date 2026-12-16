"""Owner-local registered chart publication/reconciliation; no original evidence inputs."""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import sqlalchemy as sa  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from signalforge.explorer.artifact import ArtifactStore  # noqa: E402
from signalforge.explorer.chart_import import admitted_chart  # noqa: E402
from signalforge.explorer.contracts import AdapterUnavailable  # noqa: E402
from signalforge.explorer.create_artifact import publication_lock  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--confirm-local-readiness", action="store_true", required=True)
    parser.add_argument("--reconcile", action="store_true")
    args = parser.parse_args()
    engine = None
    phase = "PRECOMMIT"
    try:
        url = make_url(os.environ["SF367_DATABASE_URL"])
        if (url.drivername != "postgresql+psycopg" or url.host not in ("localhost", "127.0.0.1")
                or url.query or not url.database or not url.username):
            raise AdapterUnavailable()
        store = ArtifactStore(args.store)
        engine = sa.create_engine(
            url, hide_parameters=True, poolclass=sa.pool.NullPool,
            connect_args={
                "connect_timeout": 5, "options": "-c statement_timeout=60000 -c lock_timeout=10000",
            },
        )
        with publication_lock(store.root):
            if args.reconcile:
                with engine.connect() as reader:
                    admitted_chart(reader, store, args.case)
                print("SF367_RECONCILED")
                return 0
            with engine.begin() as connection:
                sid, key, created = admitted_chart(connection, store, args.case, publish=True)
                phase = "COMMIT_UNCERTAIN"
            phase = "COMMITTED_UNVERIFIED"
            with engine.connect() as reader:
                actual_sid, actual_key, _ = admitted_chart(reader, store, args.case)
                if (actual_sid, actual_key) != (sid, key):
                    raise AdapterUnavailable()
        print("SF367_PUBLISHED" if created else "SF367_ALREADY_PUBLISHED")
        return 0
    except BaseException:
        if phase != "PRECOMMIT":
            print("SF367_" + phase + " — reconcile same registration")
            return 2
        print("SF367_UNAVAILABLE")
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
