"""SF-308 v2 fictional guarded parent and detached saved-byte custody tests."""
from __future__ import annotations

import json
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
