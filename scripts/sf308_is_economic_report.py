"""SF-308 research-only four-set IS gross-R: local fictional proof entry.

This executable never reads protected history or enables a historical permit.
Historical release is separately forbidden until explicit study-specific Gate D.
Existing private T2 bytes are read only; strategy/candle replay is impossible.
"""

from __future__ import annotations

import argparse
import json
import os
from hashlib import sha256
from pathlib import Path
from typing import Any

from scripts import sf308_guarded_diagnostic as op
from signalforge.research.sf308_historical_identity import POLICIES, PROFILES
from signalforge.research.sf308_is_economic_report import reconstruct_four_is_saved

GRANT_FILE = "sf308-synthetic-is-economic-grant.json"
GRANT_CONTRACT = "sf308-synthetic-owner-gross-r-proof-v1"
PUBLIC_CONTRACT = "sf308-four-set-is-gross-r-owner-v1"


def _grant(root: Path, revision: str, recipient: str,
           sets: dict[tuple[str, str], Any]) -> None:
    """Local owner/custody and byte-binding proof; NOT a protected grant."""
    raw = op.guard._read(root / GRANT_FILE, root=root)
    grant = json.loads(raw)
    op.require(
        type(grant) is dict
        and set(grant) == {
            "contract", "study_id", "revision", "recipient",
            "owner_uid", "source_kind", "scope", "revoked", "saved_sha256",
        }
        and grant["contract"] == GRANT_CONTRACT
        and grant["study_id"] == "SF308_SYNTHETIC_ECONOMIC_PROOF_V1"
        and grant["revision"] == revision
        and grant["recipient"] == recipient
        and grant["owner_uid"] == os.getuid()
        and grant["source_kind"] == op.FIXTURE_KIND
        and grant["scope"] == "IS_ONLY_GROSS_MODELED_R"
        and grant["revoked"] is False
        and grant["saved_sha256"] == {
            op._name(policy, profile): {
                "result": sha256(evidence.result).hexdigest(),
                "source": sha256(evidence.source).hexdigest(),
                "strict": sha256(evidence.strict).hexdigest(),
                "worker": sha256(evidence.worker_receipt).hexdigest(),
                "parent": sha256(evidence.parent_ack).hexdigest(),
            }
            for (policy, profile), evidence in sets.items()
        }
    )


def _run(root: Path, recipient: str) -> dict[str, object]:
    root = op._root(root)
    revision = op.guard._checkout()
    op.require(op.PROTECTED_EXECUTION_DECISION is None)
    op.require(recipient != "" and len(recipient) <= 128)
    sets = {
        (policy, profile): op._saved_set(
            root, policy, profile, op.FIXTURE_KIND, revision,
        )
        for policy in POLICIES for profile in PROFILES
    }
    _grant(root, revision, recipient, sets)
    report = reconstruct_four_is_saved(
        sets, revision=revision, synthetic_test_only=True,
    )
    return {"authenticated_owner_only": True, **report}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--recipient", type=str)
    parser.add_argument("--synthetic-only", action="store_true")
    try:
        args = parser.parse_args(argv)
        op.require(
            args.synthetic_only and args.root is not None
            and args.recipient is not None
        )
        result = _run(args.root, args.recipient)
    except Exception:
        print(json.dumps({
            "contract": PUBLIC_CONTRACT, "status": "RELEASE_BLOCKED",
            "oos": "SEALED", "economic_release": "WITHHELD",
        }, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
