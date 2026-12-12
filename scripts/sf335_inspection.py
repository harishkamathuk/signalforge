"""Standing-local artifact creation and ordinary viewing; no legacy grant reuse."""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from signalforge.explorer.artifact import ArtifactStore  # noqa: E402
from signalforge.explorer.diagnostics import StartupDiagnostics  # noqa: E402
from signalforge.explorer.local_logs import LocalLogs  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """Use separate creator/viewer imports and preserve every session's logs."""
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("create", "view", "status"):
        sub = commands.add_parser(name)
        sub.add_argument("--store", type=Path, required=True)
        sub.add_argument("--case", required=True)
        if name == "create":
            sub.add_argument("--retained-config", type=Path, required=True)
            sub.add_argument("--qualification", type=Path, required=True)
        elif name == "status":
            sub.add_argument("--permission", choices=("ACTIVE", "REVOKED"), required=True)
            sub.add_argument("--qualification", choices=("VALID", "INVALID"), required=True)
            sub.add_argument("--superseded-by")
    args = parser.parse_args(argv)
    logs = diagnostics = None
    try:
        selection = custody = candles = raw = None
        if args.command == "create":
            from signalforge.explorer.create_artifact import create_artifact, retained_selection
            from signalforge.explorer.runtime_identity import require_disjoint

            selection, custody, candles, raw = retained_selection(args.retained_config,
                                                                args.qualification)
            if not args.store.is_absolute() or args.store.resolve() != args.store:
                raise ValueError("Artifact store must be a canonical absolute path")
            for root in (custody, candles, args.retained_config.parent, args.qualification.parent):
                if root.resolve(strict=True) != root:
                    raise ValueError("Retained input roots must be canonical")
            require_disjoint(args.store, (custody, candles, args.retained_config.parent,
                                          args.qualification.parent, ROOT))
        store = ArtifactStore(args.store, create=args.command == "create")
        logs = LocalLogs(store.root / "logs")
        diagnostics = StartupDiagnostics(sys.stderr)
        diagnostics.open(logs.directory)
        logs.event("COMMAND_START", detail=args.command)
        if args.command == "create":
            # Metadata/disjointness checks above precede every store/log write.
            assert selection is not None and custody is not None and candles is not None
            assert raw is not None
            revision = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                                      check=True, capture_output=True, text=True).stdout.strip()
            create_artifact(selection, custody, candles, raw, store, args.case, revision,
                            diagnostics, logs)
            print("SF335_ARTIFACT_PUBLISHED", flush=True)
            return 0
        if args.command == "status":
            store.set_status(args.case, permission=args.permission,
                             qualification=args.qualification, superseded_by=args.superseded_by)
            logs.event("STATUS_UPDATED")
            print("SF335_STATUS_UPDATED", flush=True)
            return 0
        from signalforge.explorer.view_artifact import serve_artifact

        return serve_artifact(store, args.case, ROOT / "apps/backtest-explorer", logs,
                              diagnostics)
    except BaseException as exc:
        if logs:
            try:
                logs.event("COMMAND_FAILED", error=exc, mixed=args.command == "create")
            except Exception:
                pass
        print("SF335_INSPECTION_UNAVAILABLE — logs retained locally where possible", flush=True)
        return 1
    finally:
        if diagnostics:
            diagnostics.close()
        if logs:
            logs.close()


if __name__ == "__main__":
    raise SystemExit(main())
