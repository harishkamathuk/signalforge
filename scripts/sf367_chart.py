"""Owner-local chart publication, optional bounded preparation and reconciliation."""

import argparse
import os
import subprocess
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
from signalforge.explorer.diagnostics import Category, OperationalFailure  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--confirm-local-readiness", action="store_true", required=True)
    parser.add_argument("--reconcile", action="store_true")
    parser.add_argument("--representative", action="store_true")
    parser.add_argument("--prepare-representative", action="store_true")
    for flag in ("retained-config", "qualification", "diagnostic-report", "evidence-report"):
        parser.add_argument("--" + flag, type=Path)
    for flag in ("decision", "context-start", "context-end"):
        parser.add_argument("--" + flag)
    args = parser.parse_args()
    inputs = (args.retained_config, args.qualification, args.diagnostic_report,
              args.evidence_report, args.decision, args.context_start, args.context_end)
    if args.prepare_representative:
        if not args.representative or args.reconcile or not all(inputs):
            parser.error("prepare requires representative, retained inputs and exact context")
    elif any(v is not None for v in inputs):
        parser.error("original inputs require explicit representative preparation")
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
                    admitted_chart(reader, store, args.case, representative=args.representative)
                print("SF367_RECONCILED")
                return 0
            with engine.begin() as connection:
                if args.prepare_representative:
                    from signalforge.explorer.representative import create_representative

                    revision = subprocess.run(
                        ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                        check=True, capture_output=True, text=True,
                    ).stdout.strip()
                    create_representative(
                        connection, store, args.case, config=args.retained_config,
                        qualification=args.qualification, diagnostic_report=args.diagnostic_report,
                        evidence_report=args.evidence_report, decision=args.decision,
                        context_start=args.context_start, context_end=args.context_end,
                        revision=revision,
                    )
                sid, key, created = admitted_chart(
                    connection, store, args.case, publish=True, representative=args.representative,
                )
                phase = "COMMIT_UNCERTAIN"
            phase = "COMMITTED_UNVERIFIED"
            with engine.connect() as reader:
                actual_sid, actual_key, _ = admitted_chart(
                    reader, store, args.case, representative=args.representative,
                )
                if (actual_sid, actual_key) != (sid, key):
                    raise AdapterUnavailable()
        print("SF367_PUBLISHED" if created else "SF367_ALREADY_PUBLISHED")
        return 0
    except OperationalFailure as exc:
        if phase != "PRECOMMIT":
            print("SF367_" + phase + " — reconcile same registration")
            return 2
        # Fixed, non-economic operational reason; raw errors and paths stay local.
        if exc.category in (Category.RESOURCE_EXHAUSTED, Category.INTERRUPTED):
            print("SF367_" + exc.category.value)
        else:
            print("SF367_UNAVAILABLE")
        return 1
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
