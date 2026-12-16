"""SF-308 v2 fictional guarded parent and detached saved-byte custody tests."""
from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import sf296_guarded_v2 as guard
from scripts import sf308_science_v2_fictional as science

REVISION = "f" * 40


def _committed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> tuple[Path, str]:
    tmp_path.chmod(0o700)
    policy, profile = science.POLICIES[0], science.PROFILES[0]
    monkeypatch.setattr(guard, "_checkout", lambda: REVISION)
    monkeypatch.setattr(guard, "_limits", lambda: None)
    monkeypatch.setattr(guard, "_stop", lambda _scope: True)
    monkeypatch.setattr(
        science, "_command", lambda *_args: ["fictional-test-worker"],
    )

    def synthetic_worker(_cmd: list[str], **_kwargs: object) -> SimpleNamespace:
        science._worker(tmp_path, policy, profile)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(science.subprocess, "run", synthetic_worker)
    science._parent(tmp_path, policy, profile)
    return tmp_path, science._name(policy, profile)


def test_v2_parent_custody_and_detached_source_readback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    root, _ = _committed(monkeypatch, tmp_path)
    science._verify_set(root, science.POLICIES[0], science.PROFILES[0], REVISION)


@pytest.mark.parametrize("tamper", [
    "missing_strict", "changed_oracle", "missing_ack",
    "false_inactive", "mixed_v1_receipt", "changed_nonce",
    "missing_receipt", "forged_worker_receipt", "changed_strict_status",
])
def test_t2_tamper_and_forged_ack_fail_closed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, tamper: str,
) -> None:
    root, name = _committed(monkeypatch, tmp_path)
    set_dir = root / name
    ack_path = root / (name + ".complete.json")
    if tamper == "missing_strict":
        (set_dir / "strict-reference.json").unlink()
    elif tamper == "changed_oracle":
        (set_dir / "actionable-decisions.json").write_bytes(b"{}\n")
    elif tamper == "missing_ack":
        ack_path.unlink()
    elif tamper == "missing_receipt":
        (set_dir / science.RECEIPT).unlink()
    elif tamper == "forged_worker_receipt":
        # Self-recomputed worker hash cannot forge the independently written
        # parent ACK, even if all other file identities still look coherent.
        path = set_dir / science.RECEIPT
        receipt = json.loads(path.read_bytes())
        receipt["disposition"] = "SOURCE_REPLAY_VERIFIED"
        receipt["forged_worker_only_field"] = "rewritten"
        path.write_text(json.dumps(receipt), encoding="utf-8")
    elif tamper == "changed_strict_status":
        # Strict reference changed with a re-hashed receipt, but the original
        # parent ACK remains bound to the exact earlier worker receipt.
        path = set_dir / "strict-reference.json"
        path.write_bytes(b"forged-strict-status")
        receipt_path = set_dir / science.RECEIPT
        receipt = json.loads(receipt_path.read_bytes())
        receipt["files"]["strict-reference.json"] = {
            "sha256": guard._sha(path.read_bytes()),
            "bytes": len(path.read_bytes()),
        }
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
    elif tamper == "mixed_v1_receipt":
        path = set_dir / science.RECEIPT
        receipt = json.loads(path.read_bytes())
        receipt["schema"] = "sf296-worker-receipt-v1"
        path.write_text(json.dumps(receipt), encoding="utf-8")
    else:
        ack = json.loads(ack_path.read_bytes())
        if tamper == "false_inactive":
            ack["scope_confirmed_inactive"] = False
        else:
            ack["nonce"] = "wrong-parent-nonce"
        ack_path.write_text(json.dumps(ack), encoding="utf-8")
    with pytest.raises((guard.OperatorBlocked, ValueError)):
        science._verify_set(root, science.POLICIES[0], science.PROFILES[0], REVISION)


def test_four_independent_fictional_lanes_require_complete_custody(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    tmp_path.chmod(0o700)
    monkeypatch.setattr(guard, "_checkout", lambda: REVISION)
    monkeypatch.setattr(guard, "_limits", lambda: None)
    monkeypatch.setattr(guard, "_stop", lambda _scope: True)
    monkeypatch.setattr(
        science, "_command",
        lambda _root, policy, profile, _scope: [policy, profile],
    )

    def synthetic_worker(cmd: list[str], **_kwargs: object) -> SimpleNamespace:
        science._worker(tmp_path, cmd[0], cmd[1])
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(science.subprocess, "run", synthetic_worker)
    for policy in science.POLICIES:
        for profile in science.PROFILES:
            science._parent(tmp_path, policy, profile)
    science._verify_four(tmp_path, REVISION)
    missing = tmp_path / (
        science._name(science.POLICIES[1], science.PROFILES[1])
        + ".complete.json"
    )
    missing.unlink()
    with pytest.raises((guard.OperatorBlocked, ValueError)):
        science._verify_four(tmp_path, REVISION)


def test_f3_corrupt_oos_source_emits_only_coarse_denial(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    root, _ = _committed(monkeypatch, tmp_path)
    policy, profile = science.POLICIES[0], science.PROFILES[0]
    # Build a genuinely source-incomplete fictional OOS dataset: delete the
    # last OOS bucket while retaining an exact internally consistent missing
    # source manifest. No protected/historical input is involved.
    request = science._request(policy, profile, REVISION)
    original = request.source.dataset
    missing_manifest = replace(
        original.manifest,
        canonical_row_count=original.manifest.canonical_row_count - 1,
        raw_row_count=original.manifest.raw_row_count - 1,
        missing_interval_count=original.manifest.missing_interval_count + 1,
        returned_end=original.bars[-2].interval.end,
    )
    altered = replace(
        request, source=replace(
            request.source,
            dataset=replace(
                original, manifest=missing_manifest, bars=original.bars[:-1],
            ),
        ),
    )
    monkeypatch.setattr(science, "_request", lambda *_args: altered)
    status = science.main([
        "--verify", "--root", str(root), "--policy", policy,
        "--profile", profile,
    ])
    report = json.loads(capsys.readouterr().out)
    assert status == 1
    assert report == {
        "contract": science.SCIENCE_CONTRACT,
        "status": "VALIDATION_BLOCKED",
        "source_kind": "SYNTHETIC_TEST_ONLY",
        "economic_release": "WITHHELD",
        "oos_release": "SEALED",
        "execution_valid": False,
    }
    assert not any(key in report for key in (
        "r", "gross_r", "outcomes", "oos", "is", "source", "trace",
    ))


def test_f3_valid_fictional_verification_emits_only_coarse_status(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    root, _ = _committed(monkeypatch, tmp_path)
    policy, profile = science.POLICIES[0], science.PROFILES[0]
    code = science.main([
        "--verify", "--root", str(root), "--policy", policy,
        "--profile", profile,
    ])
    report = json.loads(capsys.readouterr().out)
    assert code == 0
    assert report == {
        "contract": science.SCIENCE_CONTRACT,
        "status": "FICTIONAL_T1_T2_VERIFIED",
        "source_kind": "SYNTHETIC_TEST_ONLY",
        "economic_release": "WITHHELD",
        "oos_release": "SEALED",
        "execution_valid": False,
    }
