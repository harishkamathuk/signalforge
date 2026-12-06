"""SF-308 Stage 4 isolated, guarded, fictional-only v2 T2 evidence producer.

No protected source mode, owner grant, economics, OOS publication or execution-valid
claim. Parent and worker run in distinct processes with the pre-existing guard.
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
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import sf296_guarded_v2 as guard  # noqa: E402
from signalforge.research.scenario_execution import (  # noqa: E402
    ScenarioAssumptionSet,
    ScenarioResearchRunner,
)
from signalforge.research.sf308_science_v2 import (  # noqa: E402
    SCIENCE_CONTRACT,
    actionable_decision_oracle,
    verify_fictional_science_sources,
)

SCRIPT = Path(__file__).resolve()
POLICIES = ("BTC_OHLC_PATH_V1", "BTC_OLHC_PATH_V1")
PROFILES = guard.PROFILES
FILES = (
    "source-quality.json",
    "strict-reference.json",
    "scenario-result.json",
    "actionable-decisions.json",
)
RECEIPT = "science-worker-receipt.json"
MARKER = ".sf308-science-active.json"
LOCK = ".sf308-science-launch.lock"
RECEIPT_SCHEMA = "sf308-science-worker-receipt-v2"
ACK_SCHEMA = "sf308-science-complete-set-v2"


def _require(ok: bool) -> None:
    if not ok:
        raise guard.OperatorBlocked("SF308_V2_CUSTODY_WITHHELD")


def _name(policy: str, profile: str) -> str:
    _require(policy in POLICIES and profile in PROFILES)
    return f"science-{policy.lower()}-{profile.lower()}"


def _request(policy: str, profile: str, revision: str):
    # This existing helper generates an embedded fictional fixture and has no
    # path by which callers can supply a protected historical source.
    request = guard._fixture_and_request(profile, revision)
    if policy == POLICIES[1]:
        request = replace(
            request, assumptions=ScenarioAssumptionSet.btc_olhc_path_v1(),
        )
    return request


def _command(root: Path, policy: str, profile: str, scope: str) -> list[str]:
    found = [shutil.which(name) for name in ("systemd-run", "timeout", "prlimit")]
    _require(all(found))
    systemd, timeout, prlimit = found
    assert systemd and timeout and prlimit
    return [
        systemd, "--user", "--scope", "--quiet", "--collect",
        "--slice=sf296.slice", f"--unit={scope}",
        "-p", f"MemoryMax={guard.MEMORY}", "-p", "MemorySwapMax=0",
        "-p", f"TasksMax={guard.PIDS}",
        timeout, "--signal=TERM", "--kill-after=5s", f"{guard.SECONDS}s",
        prlimit, f"--as={guard.ADDRESS}:{guard.ADDRESS}",
        f"--fsize={guard.FILE_LIMIT}:{guard.FILE_LIMIT}",
        f"--cpu={guard.SECONDS}:{guard.SECONDS}", "--",
        sys.executable, str(SCRIPT), "--internal-worker",
        "--root", str(root), "--policy", policy, "--profile", profile,
    ]


def _saved(root: Path, directory: Path) -> dict[str, bytes]:
    guard._private(directory, 0o700, root=root)
    _require({p.name for p in directory.iterdir()} == set(FILES) | {RECEIPT})
    return {name: guard._read(directory / name, root=root) for name in FILES}


def _source_verify(
    root: Path, directory: Path, policy: str, profile: str,
    revision: str,
) -> dict[str, bytes]:
    raw = _saved(root, directory)
    request = _request(policy, profile, revision)
    verify_fictional_science_sources(
        request,
        saved_result=raw["scenario-result.json"],
        source_quality=raw["source-quality.json"],
        strict_reference=raw["strict-reference.json"],
        oracle=raw["actionable-decisions.json"],
    )
    return raw


def _verify_receipt(
    root: Path, directory: Path, policy: str, profile: str,
    revision: str, *, nonce: str, scope: str,
) -> bytes:
    receipt_path = directory / RECEIPT
    _require(receipt_path.is_file() and not receipt_path.is_symlink())
    receipt_raw = guard._read(receipt_path, root=root)
    receipt = json.loads(receipt_raw)
    _require(
        type(receipt) is dict
        and receipt.get("schema") == RECEIPT_SCHEMA
        and receipt.get("science_contract") == SCIENCE_CONTRACT
        and receipt.get("source_kind") == "SYNTHETIC_TEST_ONLY"
        and receipt.get("policy") == policy and receipt.get("profile") == profile
        and receipt.get("revision") == revision
        and receipt.get("nonce") == nonce and receipt.get("scope") == scope
        and receipt.get("disposition") == "SOURCE_REPLAY_VERIFIED"
    )
    raw = _source_verify(root, directory, policy, profile, revision)
    _require(receipt.get("files") == {
        filename: {"sha256": guard._sha(blob), "bytes": len(blob)}
        for filename, blob in raw.items()
    })
    _require(receipt.get("identities") == guard._saved_ids(
        raw["scenario-result.json"],
    ))
    return receipt_raw


def _worker(root: Path, policy: str, profile: str) -> None:
    guard._limits()
    os.umask(0o077)
    root = guard._root(root)
    marker = guard._record(root / MARKER, root=root)
    revision = guard._checkout()
    _require(
        marker.get("schema") == "sf308-science-active-parent-v2"
        and marker.get("policy") == policy and marker.get("profile") == profile
        and marker.get("revision") == revision
        and type(marker.get("nonce")) is str
        and type(marker.get("scope")) is str
    )
    lock = os.open(root / LOCK, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            fcntl.flock(lock, fcntl.LOCK_UN)
            raise guard.OperatorBlocked("NO_GUARDED_PARENT")
    finally:
        os.close(lock)
    stage = guard._private(root / (_name(policy, profile) + ".staging"),
                           0o700, root=root)
    request = _request(policy, profile, revision)
    from signalforge.research.scenario_report_evidence import write_source_quality_evidence
    from signalforge.research.strict_reference_producer import (
        produce_strict_reference_evidence,
    )

    result = ScenarioResearchRunner().run_verified(request)
    _require(result.failure is None and not result.execution_valid)
    source = stage / FILES[0]
    strict = stage / FILES[1]
    saved = stage / FILES[2]
    oracle = stage / FILES[3]
    write_source_quality_evidence(request, result, source)
    produce_strict_reference_evidence(request, result, strict)
    result.write_reportable_new(saved, source_companion=source,
                                strict_companion=strict)
    guard._write(oracle, actionable_decision_oracle(request))
    raw = {
        name: guard._read(stage / name, root=root) for name in FILES
    }
    verify_fictional_science_sources(
        request,
        saved_result=raw["scenario-result.json"],
        source_quality=raw["source-quality.json"],
        strict_reference=raw["strict-reference.json"],
        oracle=raw["actionable-decisions.json"],
    )
    guard._json(stage / RECEIPT, {
        "schema": RECEIPT_SCHEMA,
        "science_contract": SCIENCE_CONTRACT,
        "source_kind": "SYNTHETIC_TEST_ONLY",
        "revision": revision, "policy": policy, "profile": profile,
        "nonce": marker["nonce"], "scope": marker["scope"],
        "disposition": "SOURCE_REPLAY_VERIFIED",
        "identities": guard._saved_ids(raw["scenario-result.json"]),
        "files": {
            name: {"sha256": guard._sha(blob), "bytes": len(blob)}
            for name, blob in raw.items()
        },
    })
    guard._sync_dir(stage)


def _verify_set(root: Path, policy: str, profile: str,
                revision: str) -> None:
    root = guard._root(root)
    _require(not (root / MARKER).exists())
    name = _name(policy, profile)
    completed = guard._private(root / name, 0o700, root=root)
    # Missing ACK is a controlled denial, never an unhandled filesystem error.
    ack_path = root / (name + ".complete.json")
    _require(ack_path.is_file() and not ack_path.is_symlink())
    ack = guard._record(ack_path, root=root)
    _require(
        ack.get("schema") == ACK_SCHEMA
        and ack.get("name") == name
        and ack.get("revision") == revision
        and ack.get("scope_confirmed_inactive") is True
        and type(ack.get("nonce")) is str
        and type(ack.get("scope")) is str
    )
    receipt = _verify_receipt(
        root, completed, policy, profile, revision,
        nonce=ack["nonce"], scope=ack["scope"],
    )
    _require(ack.get("receipt_sha256") == guard._sha(receipt))


def _parent(root: Path, policy: str, profile: str) -> None:
    root = guard._root(root)
    revision = guard._checkout()
    name = _name(policy, profile)
    lock = os.open(root / LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(lock, 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _require(not (root / MARKER).exists())
        _require(not any((root / path).exists() for path in (
            name, name + ".staging", name + ".complete.json",
        )))
        nonce = secrets.token_hex(16)
        scope = f"sf308-science-{os.getpid()}-{nonce[:8]}.scope"
        stage = root / (name + ".staging")
        stage.mkdir(mode=0o700)
        guard._json(root / MARKER, {
            "schema": "sf308-science-active-parent-v2",
            "nonce": nonce, "scope": scope, "revision": revision,
            "policy": policy, "profile": profile,
        })
        guard._sync_dir(root)
        exit_code = 127
        try:
            with open(os.devnull, "wb") as quiet:
                p = subprocess.run(
                    _command(root, policy, profile, scope),
                    stdout=quiet, stderr=quiet,
                    timeout=guard.SECONDS + 45, check=False,
                )
            exit_code = p.returncode
        except (OSError, subprocess.TimeoutExpired):
            pass
        inactive = guard._stop(scope)
        if exit_code != 0 or not inactive:
            if inactive:
                (root / MARKER).unlink()
                guard._sync_dir(root)
            raise guard.OperatorBlocked("WORKER_OR_SCOPE_FAILED")
        receipt = _verify_receipt(root, stage, policy, profile, revision,
                                  nonce=nonce, scope=scope)
        guard._sync_dir(stage)
        guard._no_replace_directory(stage, root / name)
        guard._sync_dir(root)
        guard._json(root / (name + ".complete.json"), {
            "schema": ACK_SCHEMA,
            "name": name, "revision": revision, "nonce": nonce,
            "scope": scope, "scope_confirmed_inactive": True,
            "receipt_sha256": guard._sha(receipt),
        })
        guard._sync_dir(root)
        (root / MARKER).unlink()
        guard._sync_dir(root)
        _verify_set(root, policy, profile, revision)
    finally:
        os.close(lock)



def _verify_four(root: Path, revision: str) -> None:
    """Verify four separately attested fictional lanes without disclosing R."""
    from signalforge.research.scenario_reportability import _decode_canonical
    from signalforge.research.sf308_is_comparison import _population
    from signalforge.research.sf308_is_economic_report import (
        _is_pair,
        classify_four,
    )
    from signalforge.research.sf308_science_v2 import cross_lane_decision_causes

    root = guard._root(root)
    _require(not (root / MARKER).exists())
    pairs: dict[tuple[str, str], dict[str, object]] = {}
    baseline: dict[str, object] | None = None
    common_decisions: set[str] | None = None
    saved_lanes: dict[tuple[str, str], dict[str, object]] = {}
    is_begin = is_split = None
    for policy in POLICIES:
        for profile in PROFILES:
            _verify_set(root, policy, profile, revision)
            name = _name(policy, profile)
            raw = _saved(root, root / name)
            envelope = _decode_canonical(raw["scenario-result.json"])
            manifest = envelope["manifest"]
            result = envelope["result"]
            oracle = _decode_canonical(raw["actionable-decisions.json"])
            _require(
                type(manifest) is dict and type(result) is dict
                and type(oracle) is dict
                and type(oracle.get("actionable_5m_decision_ends")) is list
            )
            assert isinstance(manifest, dict)
            assert isinstance(result, dict)
            assert isinstance(oracle, dict)
            expected = _request(policy, profile, revision)
            expected_source = expected.source.dataset
            _require(
                manifest["source"]["dataset_id"] == str(expected_source.dataset_id)
                and manifest["source"]["content_hash"] == expected_source.content_hash
            )
            if baseline is None:
                baseline = {
                    key: manifest[key]
                    for key in ("source", "strategy", "session_and_window",
                                "resource_policy", "resource_policy_semantic_hash")
                }
            else:
                _require(all(manifest[key] == value for key, value in baseline.items()))
            actions = set(oracle["actionable_5m_decision_ends"])
            _require(len(actions) == len(oracle["actionable_5m_decision_ends"]))
            if common_decisions is None:
                common_decisions = actions
            else:
                _require(common_decisions == actions)
            from signalforge.research.scenario_reportability import _utc
            begin = _utc(manifest["session_and_window"]["is_start"])
            split = _utc(manifest["session_and_window"]["oos_start"])
            population, signals = _population(result, split, begin)
            saved_lanes[(policy, profile)] = result
            is_begin, is_split = begin, split
            _require(
                signals == actions
                and population["actionable_signals"] == len(actions)
                and population["created_opportunities"]
                + population["blocked_actionable_signals"] == len(actions)
            )
            pairs[(policy, profile)] = _is_pair(manifest, result, population)
    _require(common_decisions is not None and is_begin is not None and is_split is not None)
    cross_lane_decision_causes(
        saved_lanes, common_decisions, is_start=is_begin, oos_start=is_split,
    )
    # The directional result is private, fictional and never emitted through
    # the guarded operator's status-only interface.
    _require(classify_four(pairs) in ("POSITIVE", "NEGATIVE", "INCONCLUSIVE"))


def main(argv: list[str] | None = None) -> int:
    parser = guard.SafeArgumentParser(add_help=False)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--run-synthetic", action="store_true")
    group.add_argument("--verify", action="store_true")
    group.add_argument("--verify-four", action="store_true")
    group.add_argument("--internal-worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--policy", choices=POLICIES)
    parser.add_argument("--profile", choices=PROFILES)
    try:
        args = parser.parse_args(argv)
        if args.verify_four:
            _require(args.root is not None and args.policy is None and
                     args.profile is None)
            _verify_four(args.root, guard._checkout())
            state = "FICTIONAL_T1_T2_VERIFIED"
        else:
            _require(args.root is not None and args.policy is not None and
                     args.profile is not None)
        if args.internal_worker:
            _worker(args.root, args.policy, args.profile)
            return 0
        if args.verify_four:
            pass
        elif args.run_synthetic:
            _parent(args.root, args.policy, args.profile)
        elif args.verify:
            _verify_set(args.root, args.policy, args.profile, guard._checkout())
        else:
            raise guard.OperatorBlocked("INVALID_MODE")
        state = "FICTIONAL_T1_T2_VERIFIED"
    except Exception:
        state = "VALIDATION_BLOCKED"
    print(json.dumps({
        "contract": SCIENCE_CONTRACT,
        "status": state,
        "source_kind": "SYNTHETIC_TEST_ONLY",
        "economic_release": "WITHHELD",
        "oos_release": "SEALED",
        "execution_valid": False,
    }, sort_keys=True, separators=(",", ":")))
    return 0 if state == "FICTIONAL_T1_T2_VERIFIED" else 1


if __name__ == "__main__":
    sys.exit(main())
