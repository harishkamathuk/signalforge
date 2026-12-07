"""SF-308 Stage 6 isolated guarded v2 operator, disabled for protected history.

A distinct future 00 execution grant and source/matrix activation MUST precede
any original SF-088 source read. Fixture-only runs exercise the new T2 pipeline.
This operator does not compute, disclose, or release modeled economics.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import secrets
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import sf296_guarded_v2 as guard  # noqa: E402
from scripts import sf308_protected_v2_custody as custody  # noqa: E402
from signalforge.research.scenario_execution import (  # noqa: E402
    ScenarioAssumptionSet,
    ScenarioResearchRunner,
)
from signalforge.research.sf308_protected_v2_authority import (  # noqa: E402
    SCIENCE_CONTRACT,
    VerificationDenied,
    consume_once,
)
from signalforge.research.sf308_science_v2 import (  # noqa: E402
    actionable_decision_oracle,
    protected_actionable_decision_oracle,
    verify_fictional_science_sources,
)

SCRIPT = Path(__file__).resolve()
PROTECTED_EXECUTION_DECISION: str | None = None
PROTECTED_MATRIX_SHA256: str | None = None
EXECUTION_GRANT_SCHEMA = "sf308-protected-v2-execution-grant-v1"
POLICIES = ("BTC_OHLC_PATH_V1", "BTC_OLHC_PATH_V1")
PROFILES = ("REFERENCE_RAW", "ADVERSE_RAW")
STUDY_ORDER = (
    (POLICIES[0], PROFILES[0]), (POLICIES[1], PROFILES[0]),
    (POLICIES[0], PROFILES[1]), (POLICIES[1], PROFILES[1]),
)
MARKER = ".sf308-protected-active.json"
LOCK = ".sf308-protected-launch.lock"
PERMIT_PREFIX = "sf308-protected-v2-execution-grant-"
SCIENCE_KIND = custody.SOURCE_KIND
FIXTURE_KIND = custody.FICTIONAL_KIND


def _require(ok: bool) -> None:
    if not ok:
        raise VerificationDenied("SF308_V2_PROTECTED_DENIED")


def _name(policy: str, profile: str) -> str:
    _require(policy in POLICIES and profile in PROFILES)
    return f"science-{policy.lower()}-{profile.lower()}"


def _checkout() -> str:
    return guard._checkout()


def _original_source_identity() -> str:
    from signalforge.research.btc_raw_diagnostic_input import (
        FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
    )

    return FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH


def _protected_grant(root: Path, revision: str, policy: str, profile: str) -> str:
    """Never allow source access based on an old v4 grant or a source pin alone."""
    from signalforge.research.sf308_external_revision_authority import (
        EXECUTE,
        approved_authority,
    )

    approval = approved_authority(revision, EXECUTE)
    decision = approval["owner_decision"]
    matrix_sha = approval["matrix_sha256"]
    import hashlib

    matrix = ROOT / "docs/research/sf308-gross-modeled-r-study-prereg-v1.md"
    _require(hashlib.sha256(matrix.read_bytes()).hexdigest() == matrix_sha)
    grant_path = root / (PERMIT_PREFIX + policy.lower() + "-" + profile.lower() + ".json")
    document = guard._record(grant_path, root=root)
    from signalforge.research.btc_raw_diagnostic_input import (
        FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
        FROZEN_FIVE_MINUTE_CLOSE_SHA256,
        FROZEN_ORIGINAL_AUDIT_SHA256,
        FROZEN_PROVISIONAL_REPORT_SHA256,
    )
    from signalforge.research.sf308_protected_v2_authority import _time

    _require(
        set(document) == {
            "schema", "action", "decision_url", "matrix_sha256", "revision",
            "owner_uid", "attempt_id", "policy", "profile", "source_generation",
            "source_audit_sha256", "source_report_sha256",
            "source_dataset_sha256", "source_five_minute_sha256",
            "study_id", "not_before", "expires_at", "revoked",
        }
        and document["schema"] == EXECUTION_GRANT_SCHEMA
        and document["action"] == "RUN_ONE_PROTECTED_V2_SCENARIO"
        and document["decision_url"] == decision
        and document["matrix_sha256"] == matrix_sha
        and document["revision"] == revision
        and type(document["owner_uid"]) is int
        and document["owner_uid"] == os.getuid()
        and document["attempt_id"] == root.name
        and document["policy"] == policy
        and document["profile"] == profile
        and document["source_generation"] == "generation-0001"
        and document["source_audit_sha256"] == FROZEN_ORIGINAL_AUDIT_SHA256
        and document["source_report_sha256"] == FROZEN_PROVISIONAL_REPORT_SHA256
        and document["source_dataset_sha256"] == FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH
        and document["source_five_minute_sha256"] == FROZEN_FIVE_MINUTE_CLOSE_SHA256
        and document["study_id"] == "SF308_HISTORICAL_IS_GROSS_R_V1"
        and document["revoked"] is False
    )
    _require(_time(document["not_before"]) <= datetime.now(UTC)
             < _time(document["expires_at"]))
    from signalforge.research.sf308_protected_v2_authority import canonical_bytes

    return hashlib.sha256(canonical_bytes(document)).hexdigest()


def _request(kind: str, policy: str, profile: str, revision: str, root: Path):
    if kind == FIXTURE_KIND:
        from dataclasses import replace

        request = guard._fixture_and_request(profile, revision)
        return replace(
            request,
            assumptions=(
                ScenarioAssumptionSet.btc_ohlc_path_v1()
                if policy == POLICIES[0]
                else ScenarioAssumptionSet.btc_olhc_path_v1()
            ),
        )
    _require(kind == SCIENCE_KIND)
    # Protected read is impossible on code delivered in this implementation PR:
    # no owner execution decision or source-controlled matrix activation exists.
    _protected_grant(root, revision, policy, profile)
    from scripts.stage6_guarded_launcher import _source_dir
    from signalforge.research.btc_raw_diagnostic_input import (
        load_sf095_raw_diagnostic_source,
    )
    from signalforge.research.sf308_historical_identity import (
        frozen_historical_request,
    )

    source = load_sf095_raw_diagnostic_source(_source_dir())
    return frozen_historical_request(
        source, policy=policy, profile=profile, revision=revision,
    )


def _effective_limits(*, fixture: bool) -> None:
    if fixture:
        guard._limits()
    else:
        from scripts.sf308_guarded_diagnostic import _effective_limits as limits

        limits()


def _command(
    root: Path, policy: str, profile: str, kind: str, scope: str,
) -> list[str]:
    found = [shutil.which(k) for k in ("systemd-run", "timeout", "prlimit")]
    _require(all(found))
    systemd, timeout, prlimit = found
    assert systemd and timeout and prlimit
    if kind == FIXTURE_KIND:
        cpu = wall = guard.SECONDS
    else:
        # Only conditional design values. Protected invocation is hard-disabled.
        cpu, wall = 3600, 5400
    return [
        systemd, "--user", "--scope", "--quiet", "--collect",
        "--slice=sf296.slice", f"--unit={scope}",
        "-p", f"MemoryMax={guard.MEMORY}",
        "-p", "MemorySwapMax=0", "-p", f"TasksMax={guard.PIDS}",
        timeout, "--signal=TERM", "--kill-after=5s", f"{wall}s",
        prlimit, f"--as={guard.ADDRESS}:{guard.ADDRESS}",
        f"--fsize={guard.FILE_LIMIT}:{guard.FILE_LIMIT}",
        f"--cpu={cpu}:{cpu}", "--", sys.executable, str(SCRIPT),
        "--internal-worker", "--root", str(root),
        "--policy", policy, "--profile", profile, "--kind", kind,
    ]


def _worker(root: Path, policy: str, profile: str, kind: str) -> None:
    _effective_limits(fixture=(kind == FIXTURE_KIND))
    os.umask(0o077)
    root = custody.science_root(root)
    marker = guard._record(root / MARKER, root=root)
    revision = _checkout()
    _require(
        marker.get("schema") == "sf308-protected-v2-parent-v1"
        and marker.get("revision") == revision
        and marker.get("policy") == policy
        and marker.get("profile") == profile
        and marker.get("kind") == kind
        and type(marker.get("nonce")) is str
        and type(marker.get("scope")) is str
        and (
            (kind == FIXTURE_KIND and marker.get("execution_grant_sha256") is None)
            or (kind == SCIENCE_KIND and type(marker.get("execution_grant_sha256")) is str)
        )
    )
    lockfd = os.open(root / LOCK, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(lockfd, fcntl.LOCK_UN)
            raise VerificationDenied("SF308_V2_PROTECTED_DENIED")
    finally:
        os.close(lockfd)
    stage = guard._private(
        root / (_name(policy, profile) + ".staging"), 0o700, root=root,
    )
    from scripts.sf308_protected_v2_telemetry import ResourceJournal

    journal = ResourceJournal(
        root / (_name(policy, profile) + "-resource.jsonl"),
        require_scope=(kind == SCIENCE_KIND),
    )
    try:
        journal.update("SOURCE_ADMISSION")
        request = _request(kind, policy, profile, revision, root)
        from signalforge.research.scenario_report_evidence import (
            write_source_quality_evidence,
        )
        from signalforge.research.strict_reference_producer import (
            produce_strict_reference_evidence,
        )

        journal.update("SCENARIO_REPLAY")
        result = ScenarioResearchRunner().run_verified(request)
        _require(result.failure is None and not result.execution_valid)
        source, strict, saved, oracle = (
            stage / filename for filename in custody.FILES
        )
        journal.update("SOURCE_QUALITY")
        write_source_quality_evidence(request, result, source)
        journal.update("STRICT_REFERENCE")
        produce_strict_reference_evidence(request, result, strict)
        result.write_reportable_new(
            saved, source_companion=source, strict_companion=strict,
        )
        journal.update("ORACLE")
        generated_oracle = (
            actionable_decision_oracle(request)
            if kind == FIXTURE_KIND
            else protected_actionable_decision_oracle(request)
        )
        guard._write(oracle, generated_oracle)
        blobs = {key: guard._read(stage / key, root=root) for key in custody.FILES}
        # Worker-side verification does NOT stand in for subsequent independently
        # permissioned source-bound replay, which alone can attest science.
        identity = request.source.dataset.content_hash
        if kind == SCIENCE_KIND:
            from signalforge.research.sf308_external_revision_authority import (
                EXECUTE,
                approved_authority,
            )
            matrix_id = approved_authority(revision, EXECUTE)["matrix_sha256"]
        else:
            matrix_id = "0" * 64
        _require(type(matrix_id) is str)
        original_lineage = None
        if kind == SCIENCE_KIND:
            lineage = request.source.historical_lineage
            _require(lineage is not None)
            assert lineage is not None
            from signalforge.research.btc_raw_diagnostic_input import (
                FROZEN_FIVE_MINUTE_CLOSE_SHA256,
            )

            original_lineage = dict(lineage)
            original_lineage["five_minute_close_sha256"] = (
                FROZEN_FIVE_MINUTE_CLOSE_SHA256
            )
        journal.update("T2_RECEIPT")
        guard._json(stage / custody.RECEIPT, custody.worker_receipt(
            revision=revision, policy=policy, profile=profile,
            source_kind=kind, nonce=marker["nonce"], scope=marker["scope"],
            source_identity=identity, matrix_sha256=matrix_id, blobs=blobs,
            source_lineage=original_lineage,
            execution_grant_sha256=marker["execution_grant_sha256"],
        ))
        guard._sync_dir(stage)
        journal.update("DONE")
    finally:
        journal.close()


def _admit_study_order(
    root: Path, policy: str, profile: str, revision: str,
) -> None:
    """Only the prospectively frozen next historical lane may execute."""
    _require((policy, profile) in STUDY_ORDER)
    index = STUDY_ORDER.index((policy, profile))
    from signalforge.research.sf308_external_revision_authority import (
        EXECUTE,
        approved_authority,
    )
    matrix_sha = approved_authority(revision, EXECUTE)["matrix_sha256"]
    for previous_policy, previous_profile in STUDY_ORDER[:index]:
        custody.read_committed_set(
            root, _name(previous_policy, previous_profile),
            revision=revision, policy=previous_policy, profile=previous_profile,
            source_identity=_original_source_identity(),
            matrix_sha256=matrix_sha,
        )
    for later_policy, later_profile in STUDY_ORDER[index + 1:]:
        later_name = _name(later_policy, later_profile)
        _require(not any((root / suffix).exists() for suffix in (
            later_name, later_name + ".staging", later_name + ".complete.json",
        )))


def _parent(root: Path, policy: str, profile: str, kind: str) -> None:
    root = custody.science_root(root)
    revision = _checkout()
    _require(kind in (FIXTURE_KIND, SCIENCE_KIND))
    _require(policy in POLICIES and profile in PROFILES)
    if kind == SCIENCE_KIND:
        # Called BEFORE any worker, source or staging access.
        execution_digest = _protected_grant(root, revision, policy, profile)
    else:
        execution_digest = None
    name = _name(policy, profile)
    lockfd = os.open(root / LOCK, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(lockfd, 0o600)
        fcntl.flock(lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _require(not (root / MARKER).exists())
        if kind == SCIENCE_KIND:
            _admit_study_order(root, policy, profile, revision)
        _require(not any((root / candidate).exists() for candidate in (
            name, name + ".staging", name + ".complete.json",
        )))
        if execution_digest is not None:
            # A crash permanently consumes this single use grant.
            consume_once(root=root, permit_sha256=execution_digest,
                         verifier_nonce="scenario-" + name, kind="execution")
        nonce = secrets.token_hex(16)
        scope = f"sf308-v2-{os.getpid()}-{nonce[:8]}.scope"
        stage = root / (name + ".staging")
        stage.mkdir(mode=0o700)
        guard._json(root / MARKER, {
            "schema": "sf308-protected-v2-parent-v1",
            "revision": revision, "nonce": nonce, "scope": scope,
            "kind": kind, "policy": policy, "profile": profile,
            "execution_grant_sha256": execution_digest,
        })
        guard._sync_dir(root)
        exit_code = 127
        limit = guard.SECONDS if kind == FIXTURE_KIND else 5400
        try:
            with open(os.devnull, "wb") as quiet:
                process = subprocess.run(
                    _command(root, policy, profile, kind, scope),
                    stdout=quiet, stderr=quiet, timeout=limit + 45, check=False,
                )
            exit_code = process.returncode
        except (OSError, subprocess.TimeoutExpired):
            pass
        inactive = guard._stop(scope)
        if exit_code != 0 or not inactive:
            if inactive:
                (root / MARKER).unlink()
                guard._sync_dir(root)
            raise VerificationDenied("SF308_V2_PROTECTED_DENIED")
        worker = guard._read(stage / custody.RECEIPT, root=root)
        receipt = guard._record(stage / custody.RECEIPT, root=root)
        _require(
            receipt.get("schema") == custody.RECEIPT_SCHEMA
            and receipt.get("revision") == revision
            and receipt.get("policy") == policy
            and receipt.get("profile") == profile
            and receipt.get("nonce") == nonce
            and receipt.get("scope") == scope
            and receipt.get("source_kind") == kind
        )
        expected_source = (
            _request(FIXTURE_KIND, policy, profile, revision, root)
            .source.dataset.content_hash
            if kind == FIXTURE_KIND
            else _original_source_identity()
        )
        _require(receipt.get("source_identity") == expected_source)
        if kind == SCIENCE_KIND:
            from signalforge.research.sf308_external_revision_authority import (
                EXECUTE,
                approved_authority,
            )
            matrix_id = approved_authority(revision, EXECUTE)["matrix_sha256"]
        else:
            matrix_id = "0" * 64
        custody.check_staged_worker(
            root, name, revision=revision, policy=policy, profile=profile,
            source_kind=kind, source_identity=expected_source,
            matrix_sha256=(
                matrix_id
            ),
            nonce=nonce, scope=scope,
        )
        # A permit or independent owner authority revoked during a long worker
        # must deny promotion even after the worker has stopped successfully.
        if kind == SCIENCE_KIND:
            _require(_protected_grant(root, revision, policy, profile)
                     == execution_digest)
        guard._sync_dir(stage)
        guard._no_replace_directory(stage, root / name)
        guard._sync_dir(root)
        guard._json(root / (name + ".complete.json"), custody.parent_ack(
            name=name, worker=worker, revision=revision,
            nonce=nonce, scope=scope,
        ))
        guard._sync_dir(root)
        (root / MARKER).unlink()
        guard._sync_dir(root)
    finally:
        os.close(lockfd)


def _verify_fictional(root: Path, policy: str, profile: str) -> None:
    """Fictional integration without protected permit or protected source."""
    root = custody.science_root(root)
    revision = _checkout()
    request = _request(FIXTURE_KIND, policy, profile, revision, root)
    saved, _, _ = custody.read_committed_set(
        root, _name(policy, profile), revision=revision,
        policy=policy, profile=profile, allow_fictional=True,
        source_identity=request.source.dataset.content_hash,
        matrix_sha256="0" * 64,
    )
    verify_fictional_science_sources(
        request, saved_result=saved["scenario-result.json"],
        source_quality=saved["source-quality.json"],
        strict_reference=saved["strict-reference.json"],
        oracle=saved["actionable-decisions.json"],
    )


def main(argv: list[str] | None = None) -> int:
    parser = guard.SafeArgumentParser(add_help=False)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--run-synthetic", action="store_true")
    options.add_argument("--verify-synthetic", action="store_true")
    options.add_argument("--run-protected", action="store_true")
    options.add_argument("--internal-worker", action="store_true",
                         help=argparse.SUPPRESS)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--policy", choices=POLICIES, required=True)
    parser.add_argument("--profile", choices=PROFILES, required=True)
    parser.add_argument("--kind", choices=(FIXTURE_KIND, SCIENCE_KIND))
    try:
        args = parser.parse_args(argv)
        if args.internal_worker:
            _require(args.kind is not None)
            _worker(args.root, args.policy, args.profile, args.kind)
            return 0
        if args.run_protected:
            from signalforge.research.sf308_external_revision_authority import (
                EXECUTE,
                approved_authority,
            )
            approved_authority(_checkout(), EXECUTE)
            _parent(args.root, args.policy, args.profile, SCIENCE_KIND)
        elif args.run_synthetic:
            _parent(args.root, args.policy, args.profile, FIXTURE_KIND)
        else:
            _verify_fictional(args.root, args.policy, args.profile)
        status = "FICTIONAL_V2_CUSTODY_ONLY" if not args.run_protected else "COMPLETE"
    except Exception:
        status = "VALIDATION_BLOCKED"
    print(json.dumps({
        "status": status, "economic_release": "WITHHELD",
        "oos_release": "SEALED", "execution_valid": False,
        "science_contract": SCIENCE_CONTRACT,
    }, sort_keys=True, separators=(",", ":")))
    return 0 if status != "VALIDATION_BLOCKED" else 1


if __name__ == "__main__":
    sys.exit(main())
