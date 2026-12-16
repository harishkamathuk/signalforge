"""SF-308 isolated source-bound detached verifier: protected execution DENIED.

Future protected use requires a distinct revision-bound, owner-UID, one-use
verification permit, actual cgroup scope and an explicit source-controlled
owner activation decision. Does not execute a new worker scenario, overwrite
source/saved results, or disclose economics.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import sf296_guarded_v2 as guard  # noqa: E402
from scripts import sf308_protected_v2_custody as custody  # noqa: E402
from signalforge.research.btc_raw_diagnostic_input import (  # noqa: E402
    FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
    FROZEN_FIVE_MINUTE_CLOSE_SHA256,
    FROZEN_ORIGINAL_AUDIT_SHA256,
    FROZEN_PROVISIONAL_REPORT_SHA256,
)
from signalforge.research.sf308_protected_v2_authority import (  # noqa: E402
    PROTECTED_VERIFY_DECISION,
    VerificationDenied,
    canonical_bytes,
    consume_once,
    validate_permit,
    verify_only_action,
)
from signalforge.research.sf308_science_v2 import (  # noqa: E402
    cross_lane_decision_causes,
    verify_protected_science_sources,
)

SCRIPT = Path(__file__).resolve()
POLICIES = ("BTC_OHLC_PATH_V1", "BTC_OLHC_PATH_V1")
PROFILES = ("REFERENCE_RAW", "ADVERSE_RAW")
PERMIT = "detached-verification-permit.json"
LOCK = ".sf308-verifier-lock"
MARKER = ".sf308-verifier-active.json"
# Deliberately not authorised by the design-only IMP owner decision.
APPROVED_EXECUTION_REVISION: str | None = None
APPROVED_VERIFIER_REVISION: str | None = None
APPROVED_MATRIX_SHA256: str | None = None
STUDY_ID = "SF308_HISTORICAL_IS_GROSS_R_V1"

def _activate(action: str) -> None:
    """Independently check the exact approved checkout before any protected step."""
    from signalforge.research.sf308_external_revision_authority import (
        approved_authority,
    )

    revision = guard._checkout()
    approval = approved_authority(revision, action)
    global PROTECTED_VERIFY_DECISION
    global APPROVED_EXECUTION_REVISION, APPROVED_VERIFIER_REVISION
    global APPROVED_MATRIX_SHA256
    PROTECTED_VERIFY_DECISION = approval["owner_decision"]
    APPROVED_EXECUTION_REVISION = approval["execution_revision"]
    APPROVED_VERIFIER_REVISION = approval["verifier_revision"]
    APPROVED_MATRIX_SHA256 = approval["matrix_sha256"]



def _require(ok: bool) -> None:
    if not ok:
        raise VerificationDenied("SF308_VERIFICATION_DENIED")


def _name(policy: str, profile: str) -> str:
    _require(policy in POLICIES and profile in PROFILES)
    return f"science-{policy.lower()}-{profile.lower()}"


def _revision() -> str:
    return guard._checkout()


def _grant(root: Path, policy: str, profile: str,
           worker: bytes, ack: bytes, source_identity: str,
           verifier_scope: str, verifier_nonce: str,
           ) -> tuple[str, dict[str, Any]]:
    """Validate against frozen source and independent committed saved-byte IDs.

    This function itself does not open original source bytes.
    """
    from signalforge.research.sf308_external_revision_authority import VERIFY

    _activate(VERIFY)
    _require(
        PROTECTED_VERIFY_DECISION is not None
        and APPROVED_EXECUTION_REVISION is not None
        and APPROVED_VERIFIER_REVISION is not None
        and APPROVED_MATRIX_SHA256 is not None
    )
    assert PROTECTED_VERIFY_DECISION is not None
    assert APPROVED_EXECUTION_REVISION is not None
    assert APPROVED_VERIFIER_REVISION is not None
    assert APPROVED_MATRIX_SHA256 is not None
    from scripts.stage6_guarded_launcher import _source_dir

    source_dir = _source_dir()
    name = _name(policy, profile)
    saved = root / name
    receipt = json.loads(worker)
    parent_ack = json.loads(ack)
    permit = guard._record(root / (name + "." + PERMIT), root=root)
    _require(
        parent_ack.get("scope_confirmed_inactive") is True
        and receipt.get("source_kind") == custody.SOURCE_KIND
        and receipt.get("source_identity") == source_identity
        and receipt.get("matrix_sha256") == APPROVED_MATRIX_SHA256
    )
    expected = {
        "source_audit_sha256": FROZEN_ORIGINAL_AUDIT_SHA256,
        "source_report_sha256": FROZEN_PROVISIONAL_REPORT_SHA256,
        "source_dataset_sha256": FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
        "source_five_minute_sha256": FROZEN_FIVE_MINUTE_CLOSE_SHA256,
        "source_object_id": "generation-0001",
        "source_path": str(source_dir),
        "matrix_sha256": APPROVED_MATRIX_SHA256,
        "study_id": STUDY_ID,
        "attempt_id": root.name,
        "set_id": name,
        "set_path": str(saved),
        "policy": policy, "profile": profile,
        "receipt_sha256": hashlib.sha256(worker).hexdigest(),
        "ack_sha256": hashlib.sha256(ack).hexdigest(),
        "worker_nonce": receipt["nonce"],
        "worker_scope": receipt["scope"],
        "verifier_nonce": verifier_nonce,
        "verifier_scope": verifier_scope,
        "recipient": "owner-uid-" + str(os.getuid()),
    }
    permit_digest = hashlib.sha256(canonical_bytes(permit)).hexdigest()
    revoked = (root / ("verify-revoked-" + permit_digest + ".json")).exists()
    digest = validate_permit(
        permit,
        decision_url=PROTECTED_VERIFY_DECISION,
        execution_revision=APPROVED_EXECUTION_REVISION,
        verifier_revision=APPROVED_VERIFIER_REVISION,
        owner_uid=os.getuid(), expected=expected,
        now=datetime.now(UTC), revoked=revoked,
    )
    verify_only_action(permit["action"])
    return digest, permit


def _protected_source(policy: str, profile: str, revision: str):
    """Only the consumed verifier grant permits this code to be called."""
    from signalforge.research.sf308_external_revision_authority import VERIFY

    _activate(VERIFY)
    _require(
        PROTECTED_VERIFY_DECISION is not None
        and APPROVED_EXECUTION_REVISION is not None
        and APPROVED_VERIFIER_REVISION == revision
        and APPROVED_MATRIX_SHA256 is not None
    )
    from scripts.stage6_guarded_launcher import _source_dir
    from signalforge.research.btc_raw_diagnostic_input import (
        load_sf095_raw_diagnostic_source,
    )
    from signalforge.research.sf308_historical_identity import (
        frozen_historical_request,
    )

    source = load_sf095_raw_diagnostic_source(_source_dir())
    return frozen_historical_request(
        source, policy=policy, profile=profile,
        revision=APPROVED_EXECUTION_REVISION,
    )


def _effective_limits(scope: str) -> None:
    """Check effective controls AND exact named verifier scope before source."""
    from scripts.sf308_guarded_diagnostic import _effective_limits as limits

    limits()
    _require(scope.startswith("sf308-v2-verify-") and scope.endswith(".scope"))
    groups = Path("/proc/self/cgroup").read_text(encoding="ascii").splitlines()
    _require(any(row.startswith("0::") and row.endswith("/" + scope)
                 for row in groups))


def _command(root: Path, policy: str, profile: str, scope: str) -> list[str]:
    found = [shutil.which(tool) for tool in ("systemd-run", "timeout", "prlimit")]
    _require(all(found))
    systemd, timeout, prlimit = found
    assert systemd and timeout and prlimit
    return [
        systemd, "--user", "--scope", "--quiet", "--collect",
        "--slice=sf296.slice", f"--unit={scope}",
        "-p", f"MemoryMax={guard.MEMORY}",
        "-p", "MemorySwapMax=0",
        "-p", f"TasksMax={guard.PIDS}",
        timeout, "--signal=TERM", "--kill-after=5s", "5400s",
        prlimit, f"--as={guard.ADDRESS}:{guard.ADDRESS}",
        f"--fsize={guard.FILE_LIMIT}:{guard.FILE_LIMIT}",
        "--cpu=3600:3600", "--",
        sys.executable, str(SCRIPT),
        "--internal-verifier", "--root", str(root),
        "--policy", policy, "--profile", profile,
    ]


def _verifier_worker(root: Path, policy: str, profile: str) -> None:
    os.umask(0o077)
    root = custody.science_root(root)
    revision = _revision()
    from signalforge.research.sf308_external_revision_authority import VERIFY

    _activate(VERIFY)
    _require(PROTECTED_VERIFY_DECISION is not None)
    marker = guard._record(root / MARKER, root=root)
    _require(
        marker.get("schema") == "sf308-verifier-active-v1"
        and marker.get("verifier_revision") == revision
        and marker.get("policy") == policy
        and marker.get("profile") == profile
        and type(marker.get("scope")) is str
        and type(marker.get("nonce")) is str
        and type(marker.get("permit_sha256")) is str
    )
    _effective_limits(marker["scope"])
    lockfd = os.open(root / LOCK, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(lockfd, fcntl.LOCK_UN)
            raise VerificationDenied("SF308_VERIFICATION_DENIED")
    finally:
        os.close(lockfd)
    consumed = root / ("verify-consumed-" + marker["permit_sha256"] + ".json")
    state = guard._record(consumed, root=root)
    _require(
        state.get("permit_sha256") == marker["permit_sha256"]
        and state.get("verifier_nonce") == marker["nonce"]
    )
    # Authentic reader remains blocked until explicit future owner permit setup.
    name = _name(policy, profile)
    source_identity = FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH
    saved, receipt, ack = custody.read_committed_set(
        root, name, revision=APPROVED_EXECUTION_REVISION or "",
        policy=policy, profile=profile,
        source_identity=source_identity,
        matrix_sha256=APPROVED_MATRIX_SHA256 or "",
    )
    digest, _ = _grant(
        root, policy, profile, receipt, ack, source_identity,
        marker["scope"], marker["nonce"],
    )
    _require(digest == marker["permit_sha256"])
    from scripts.sf308_protected_v2_telemetry import ResourceJournal

    journal = ResourceJournal(
        root / (name + "-verifier-resource.jsonl"), require_scope=True,
    )
    try:
        journal.update("VERIFIER_SOURCE")
        request = _protected_source(policy, profile, revision)
        journal.update("SOURCE_BOUND_REPLAY")
        verify_protected_science_sources(
            request, saved_result=saved["scenario-result.json"],
            source_quality=saved["source-quality.json"],
            strict_reference=saved["strict-reference.json"],
            oracle=saved["actionable-decisions.json"],
        )
        # A revoked/expired authority cannot be promoted after long replay.
        post_digest, _ = _grant(
            root, policy, profile, receipt, ack, source_identity,
            marker["scope"], marker["nonce"],
        )
        _require(post_digest == digest)
        journal.update("VERIFIER_ATTESTATION")
        attestation = custody.verifier_attestation(
            permit_sha256=digest, revision=revision,
            source_identity=source_identity,
            matrix_sha256=APPROVED_MATRIX_SHA256 or "",
            policy=policy, profile=profile, worker_bytes=receipt,
            ack_bytes=ack, blobs=saved,
        )
        stage = guard._private(root / (name + ".verify-staging"), 0o700, root=root)
        guard._json(stage / custody.ATTESTATION, attestation)
        guard._sync_dir(stage)
        journal.update("DONE")
    finally:
        journal.close()


def _parent(root: Path, policy: str, profile: str) -> None:
    from signalforge.research.sf308_external_revision_authority import VERIFY

    _activate(VERIFY)
    _require(
        PROTECTED_VERIFY_DECISION is not None
        and APPROVED_EXECUTION_REVISION is not None
        and APPROVED_VERIFIER_REVISION is not None
        and APPROVED_MATRIX_SHA256 is not None
    )
    root = custody.science_root(root)
    revision = _revision()
    _require(revision == APPROVED_VERIFIER_REVISION)
    name = _name(policy, profile)
    fd = os.open(root / LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _require(not (root / MARKER).exists())
        _require(not any((root / item).exists() for item in (
            name + ".verify-staging", name + ".verified",
            name + ".verify-complete.json",
        )))
        source_identity = FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH
        _, worker, ack = custody.read_committed_set(
            root, name, revision=APPROVED_EXECUTION_REVISION,
            policy=policy, profile=profile,
            source_identity=source_identity,
            matrix_sha256=APPROVED_MATRIX_SHA256,
        )
        permit = guard._record(root / (name + "." + PERMIT), root=root)
        scope = permit.get("verifier_scope")
        nonce = permit.get("verifier_nonce")
        _require(type(scope) is str and type(nonce) is str)
        _require(scope.startswith("sf308-v2-verify-") and scope.endswith(".scope"))
        _require(all(ch in "0123456789abcdef" for ch in nonce) and len(nonce) >= 16)
        digest, _ = _grant(
            root, policy, profile, worker, ack, source_identity, scope, nonce,
        )
        # Consumption MUST precede any original-source read. No rollback.
        consume_once(root=root, permit_sha256=digest, verifier_nonce=nonce)
        (root / (name + ".verify-staging")).mkdir(mode=0o700)
        guard._json(root / MARKER, {
            "schema": "sf308-verifier-active-v1", "scope": scope,
            "nonce": nonce, "permit_sha256": digest,
            "verifier_revision": revision, "policy": policy,
            "profile": profile,
        })
        guard._sync_dir(root)
        code = 127
        try:
            with open(os.devnull, "wb") as quiet:
                result = subprocess.run(
                    _command(root, policy, profile, scope),
                    stdout=quiet, stderr=quiet, timeout=5445, check=False,
                )
            code = result.returncode
        except (OSError, subprocess.TimeoutExpired):
            pass
        inactive = guard._stop(scope)
        if code != 0 or not inactive:
            if inactive:
                (root / MARKER).unlink()
                guard._sync_dir(root)
            raise VerificationDenied("SF308_VERIFICATION_DENIED")
        stage = guard._private(
            root / (name + ".verify-staging"), 0o700, root=root,
        )
        _require(
            {p.name for p in stage.iterdir()} == {custody.ATTESTATION}
        )
        att = guard._read(stage / custody.ATTESTATION, root=root)
        saved, worker, ack = custody.read_committed_set(
            root, name, revision=APPROVED_EXECUTION_REVISION,
            policy=policy, profile=profile,
            source_identity=source_identity,
            matrix_sha256=APPROVED_MATRIX_SHA256,
        )
        expected = custody.verifier_attestation(
            permit_sha256=digest, revision=revision,
            source_identity=source_identity, matrix_sha256=APPROVED_MATRIX_SHA256,
            policy=policy, profile=profile,
            worker_bytes=worker, ack_bytes=ack, blobs=saved,
        )
        custody.require_attestation(att, expected=expected)
        # Re-evaluate revocation/expiry after worker termination and before
        # independently parent-committed verification promotion.
        final_digest, _ = _grant(
            root, policy, profile, worker, ack, source_identity,
            scope, nonce,
        )
        _require(final_digest == digest)
        guard._no_replace_directory(stage, root / (name + ".verified"))
        guard._sync_dir(root)
        guard._json(root / (name + ".verify-complete.json"), {
            "schema": "sf308-verifier-parent-ack-v1",
            "scope_confirmed_inactive": True, "scope": scope,
            "nonce": nonce, "permit_sha256": digest,
            "attestation_sha256": hashlib.sha256(att).hexdigest(),
            "verifier_revision": revision, "name": name,
        })
        guard._sync_dir(root)
        (root / MARKER).unlink()
        guard._sync_dir(root)
    finally:
        os.close(fd)


def _read_attested(
    root: Path, policy: str, profile: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    from signalforge.research.sf308_external_revision_authority import FOUR

    _activate(FOUR)
    _require(
        APPROVED_EXECUTION_REVISION is not None
        and APPROVED_VERIFIER_REVISION is not None
        and APPROVED_MATRIX_SHA256 is not None
    )
    name = _name(policy, profile)
    saved, worker, ack = custody.read_committed_set(
        root, name, revision=APPROVED_EXECUTION_REVISION,
        policy=policy, profile=profile,
        source_identity=FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
        matrix_sha256=APPROVED_MATRIX_SHA256,
    )
    stage = guard._private(root / (name + ".verified"), 0o700, root=root)
    _require({p.name for p in stage.iterdir()} == {custody.ATTESTATION})
    att = guard._read(stage / custody.ATTESTATION, root=root)
    parent = guard._record(root / (name + ".verify-complete.json"), root=root)
    _require(
        parent.get("schema") == "sf308-verifier-parent-ack-v1"
        and parent.get("name") == name
        and parent.get("scope_confirmed_inactive") is True
        and parent.get("verifier_revision") == APPROVED_VERIFIER_REVISION
        and parent.get("attestation_sha256") == hashlib.sha256(att).hexdigest()
    )
    consumed = guard._record(
        root / ("verify-consumed-" + parent["permit_sha256"] + ".json"),
        root=root,
    )
    _require(
        consumed.get("schema") == "sf308-protected-permit-consumption-v1"
        and consumed.get("kind") == "verify"
        and consumed.get("permit_sha256") == parent["permit_sha256"]
        and consumed.get("verifier_nonce") == parent.get("nonce")
    )
    expected = custody.verifier_attestation(
        permit_sha256=parent["permit_sha256"],
        revision=APPROVED_VERIFIER_REVISION,
        source_identity=FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
        matrix_sha256=APPROVED_MATRIX_SHA256,
        policy=policy, profile=profile,
        worker_bytes=worker, ack_bytes=ack, blobs=saved,
    )
    custody.require_attestation(att, expected=expected)
    from signalforge.research.scenario_reportability import _decode_canonical

    return (
        _decode_canonical(saved["scenario-result.json"]),
        _decode_canonical(saved["actionable-decisions.json"]),
    )


def _verify_four(root: Path) -> None:
    """Final all-four check reads ONLY authenticated saved bytes/attestations."""
    from signalforge.research.sf308_external_revision_authority import FOUR

    _activate(FOUR)
    root = custody.science_root(root)
    _require(not (root / MARKER).exists())
    from signalforge.research.scenario_reportability import _utc
    from signalforge.research.sf308_is_comparison import _population
    from signalforge.research.sf308_is_economic_report import _is_pair, classify_four

    pairs: dict[tuple[str, str], dict[str, object]] = {}
    lanes: dict[tuple[str, str], dict[str, object]] = {}
    baseline: dict[str, object] | None = None
    common: set[str] | None = None
    begin = split = None
    for policy in POLICIES:
        for profile in PROFILES:
            document, oracle = _read_attested(root, policy, profile)
            manifest, result = document["manifest"], document["result"]
            _require(type(manifest) is dict and type(result) is dict)
            _require(
                type(oracle) is dict
                and type(oracle.get("actionable_5m_decision_ends")) is list
            )
            independent = oracle["actionable_5m_decision_ends"]
            _require(all(type(x) is str for x in independent))
            actions = set(independent)
            _require(len(actions) == len(independent))
            if common is None:
                common = actions
            else:
                _require(common == actions)
            invariant = {
                key: manifest[key] for key in (
                    "source", "strategy", "session_and_window",
                    "resource_policy", "resource_policy_semantic_hash",
                )
            }
            if baseline is None:
                baseline = invariant
            else:
                _require(baseline == invariant)
            begin = _utc(manifest["session_and_window"]["is_start"])
            split = _utc(manifest["session_and_window"]["oos_start"])
            population, signals = _population(result, split, begin)
            _require(
                signals == actions
                and population["actionable_signals"] == len(actions)
                and population["created_opportunities"]
                + population["blocked_actionable_signals"] == len(actions)
            )
            lanes[(policy, profile)] = result
            pairs[(policy, profile)] = _is_pair(manifest, result, population)
    _require(common is not None and begin is not None and split is not None)
    cross_lane_decision_causes(lanes, common, is_start=begin, oos_start=split)
    _require(classify_four(pairs) in ("POSITIVE", "NEGATIVE", "INCONCLUSIVE"))
    # Economic classification remains PRIVATE, and never leaves this function.


def main(argv: list[str] | None = None) -> int:
    parser = guard.SafeArgumentParser(add_help=False)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--verify-protected", action="store_true")
    group.add_argument("--verify-four", action="store_true")
    group.add_argument("--internal-verifier", action="store_true",
                       help=argparse.SUPPRESS)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--policy", choices=POLICIES)
    parser.add_argument("--profile", choices=PROFILES)
    try:
        args = parser.parse_args(argv)
        from signalforge.research.sf308_external_revision_authority import (
            FOUR,
            VERIFY,
        )
        _activate(FOUR if args.verify_four else VERIFY)
        _require(PROTECTED_VERIFY_DECISION is not None)
        if args.verify_four:
            _require(args.policy is None and args.profile is None)
            _verify_four(args.root)
        else:
            _require(args.policy is not None and args.profile is not None)
            if args.internal_verifier:
                _verifier_worker(args.root, args.policy, args.profile)
                return 0
            _parent(args.root, args.policy, args.profile)
        status = "PRIVATE_VERIFIED"
    except Exception:
        status = "VALIDATION_BLOCKED"
    print(json.dumps({
        "status": status, "economic_release": "WITHHELD",
        "oos_release": "SEALED", "execution_valid": False,
    }, sort_keys=True, separators=(",", ":")))
    return 0 if status != "VALIDATION_BLOCKED" else 1


if __name__ == "__main__":
    sys.exit(main())
