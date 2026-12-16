"""SF-308 four-set IS gross-R: synthetic proof and hard-closed protected facade.

Protected release requires a separately pinned 00 IS-disclosure decision, in
addition to the economic computation Gate D and study-matrix identity. Both
are absent by default. This reader never runs the strategy or opens OOS output.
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
PROTECTED_RELEASE_GRANT_FILE = "sf308-protected-is-economic-release-grant.json"
# A Gate D computation grant never authorises disclosure. Leave hard-off until
# a separately reviewed, source-pinned 00 economic-release decision exists.
PROTECTED_IS_RELEASE_DECISION: str | None = None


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


def _protected_release_grant(
    root: Path, revision: str, recipient: str,
    sets: dict[tuple[str, str], Any],
) -> None:
    """Separate owner IS disclosure authorization, after full T2 admission."""
    op.require(PROTECTED_IS_RELEASE_DECISION is not None)
    op.require(op.PROTECTED_EXECUTION_DECISION is not None)
    op.require(op.PROTECTED_STUDY_MATRIX_SHA256 is not None)
    # A release reader may be reviewed later than the original frozen worker.
    # Bind BOTH revisions explicitly; never reinterpret original T2 as new code.
    reader_revision = op.guard._checkout()
    raw = op.guard._read(root / PROTECTED_RELEASE_GRANT_FILE, root=root)
    grant = json.loads(raw)
    op.require(
        type(grant) is dict
        and set(grant) == {
            "contract", "study_id", "study_matrix_sha256",
            "execution_revision", "reporter_revision",
            "decision_url", "decision", "recipient", "owner_uid",
            "source_kind", "scope", "revoked", "saved_sha256",
        }
        and grant["contract"] == "sf308-protected-is-gross-release-v1"
        and grant["study_id"] == op.ECONOMIC_STUDY
        and grant["study_matrix_sha256"] == op.PROTECTED_STUDY_MATRIX_SHA256
        and grant["execution_revision"] == revision
        and grant["reporter_revision"] == reader_revision
        and grant["decision_url"] == PROTECTED_IS_RELEASE_DECISION
        and grant["decision"] == "AUTHORISE_QUALIFIED_IS_GROSS_R_DISCLOSURE"
        and grant["recipient"] == recipient
        and grant["owner_uid"] == os.getuid()
        and grant["source_kind"] == op.SOURCE_KIND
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


def _run_protected(root: Path, recipient: str) -> dict[str, object]:
    """Future IS-only report. No permission is granted by this code."""
    root = op._root(root)
    op.require(recipient != "" and len(recipient) <= 128)
    op.require(PROTECTED_IS_RELEASE_DECISION is not None)
    op.guard._checkout()  # Current release-reader code must be clean.
    # The execution revision is from the separately approved release grant;
    # the original computation grant AND worker T2 must independently match.
    release = op.guard._record(root / PROTECTED_RELEASE_GRANT_FILE, root=root)
    revision = release.get("execution_revision")
    op.require(
        type(revision) is str and len(revision) == 40
        and all(ch in "0123456789abcdef" for ch in revision)
    )
    op._grant(root, revision)
    sets = {
        (policy, profile): op._saved_set(
            root, policy, profile, op.SOURCE_KIND, revision,
        )
        for policy in POLICIES for profile in PROFILES
    }
    _protected_release_grant(root, revision, recipient, sets)
    # This detached reader checks original T2/canonical, full-run identity,
    # essential IS source and ADR-011 strict E/I/?; it never reruns candles.
    report = reconstruct_four_is_saved(
        sets, revision=revision, synthetic_test_only=False,
    )
    op.require(
        report.get("status") == "UNRELEASED_PROTECTED_RESEARCH"
        and report.get("oos") == "SEALED"
    )
    return {
        "authenticated_owner_only": True,
        **report,
        "status": "IS_GROSS_MODELED_R_QUALIFIED",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--recipient", type=str)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--synthetic-only", action="store_true")
    mode.add_argument("--protected-is", action="store_true")
    try:
        args = parser.parse_args(argv)
        op.require(
            (args.synthetic_only or args.protected_is)
            and args.root is not None and args.recipient is not None
        )
        result = (
            _run(args.root, args.recipient) if args.synthetic_only
            else _run_protected(args.root, args.recipient)
        )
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
