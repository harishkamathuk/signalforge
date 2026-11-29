"""SF-305 synthetic-only guarded two-RAW gross-R report and owner status.

--run-paired invokes real SF-296 guarded systemd workers sequentially.
--report re-verifies original committed parent/worker evidence with no runner.
--owner-status is a separate, fixed-schema non-economic diagnostic surface.
No historical source, recipient label, external grant or OOS reporting option.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from signalforge.research._sf305_synthetic_gross import (  # noqa: E402
    DENIAL,
    owner_status,
    safe_report,
)


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise ValueError("INVALID_REQUEST")


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(description=__doc__, add_help=False)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--run-paired", action="store_true")
    modes.add_argument("--report", action="store_true")
    modes.add_argument("--owner-status", action="store_true")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--attempt", type=int, choices=(1, 2), default=1)
    parser.add_argument("--case", choices=("flat-v1", "gain-v1", "loss-v1"),
                        default="flat-v1")
    try:
        args = parser.parse_args(argv)
        if args.owner_status:
            record: dict[str, object] = owner_status(args.root, args.attempt, args.case)
        else:
            record = safe_report(
                args.root, args.attempt, args.case, execute=args.run_paired,
            )
    except Exception:
        record = dict(DENIAL)
    print(json.dumps(record, sort_keys=True, separators=(",", ":")))
    return 0 if record.get("status") in ("IS_ONLY_QUALIFIED", "COMPLETE") else 1


if __name__ == "__main__":
    sys.exit(main())
