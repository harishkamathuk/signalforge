"""Run the private Research API without a frontend build or launch."""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import sqlalchemy as sa  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from signalforge.explorer.artifact import ArtifactStore  # noqa: E402
from signalforge.explorer.contracts import AdapterUnavailable  # noqa: E402
from signalforge.explorer.research_api import ResearchAPI  # noqa: E402
from signalforge.explorer.server import bind_local_server  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """Bind the service using only explicit local configuration and a reader."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--alias", required=True)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--case")
    parser.add_argument("--fictional-study-id")
    parser.add_argument("--confirm-local-readiness", action="store_true", required=True)
    args = parser.parse_args(argv)
    engine = None
    try:
        url = make_url(os.environ["SF366_DATABASE_URL"])
        if (url.drivername != "postgresql+psycopg"
                or url.host not in ("localhost", "127.0.0.1")
                or url.query or not url.database or not url.username):
            raise AdapterUnavailable()
        engine = sa.create_engine(
            url, hide_parameters=True, poolclass=sa.pool.NullPool,
            connect_args={"connect_timeout": 5, "options":
                          "-c default_transaction_read_only=on -c statement_timeout=15000"},
        )
        store = ArtifactStore(args.store) if args.store is not None else None
        api = ResearchAPI(engine, args.alias, store=store, case=args.case,
                          fictional_id=args.fictional_study_id)
        token = os.environ["SF366_API_TOKEN"]
        with bind_local_server(None, token, research=api.request) as server:
            print(f"SF366_LISTENING {server.server_port}", flush=True)
            server.serve_forever()
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception:
        print("SF366_UNAVAILABLE", flush=True)
        return 1
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
