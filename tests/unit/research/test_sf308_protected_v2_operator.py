"""SF-308 Stage 6 protected-v2 operator and verifier deny-by-default tests.

Uses artificial fixture only. No original SF-088 root, source or grants.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import sf296_guarded_v2 as guard
from scripts import sf308_protected_v2_operator as operator
from scripts import sf308_protected_v2_verifier as verifier
from scripts import sf308_protected_v2_custody as custody
from signalforge.research.sf308_protected_v2_authority import VerificationDenied
from signalforge.research.sf308_science_v2 import (
    ScienceEvidenceBlocked, verify_protected_science_sources,
)

REVISION = "f" * 40


def test_s6_hard_disabled_original_source_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    tmp_path.chmod(0o700)
    monkeypatch.setattr(guard, "_checkout", lambda: REVISION)
    # This must stay uncalled under an ungranted protected execution.
    monkeypatch.setattr(
        operator, "_request",
        lambda *_args: pytest.fail("No original source can be accessed"),
    )
    assert operator.main([
        "--run-protected", "--root", str(tmp_path),
        "--policy", operator.POLICIES[0], "--profile", operator.PROFILES[0],
    ]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "VALIDATION_BLOCKED"


@pytest.mark.parametrize("mode", ["--verify-protected", "--verify-four"])
def test_s6_verifier_not_activated_by_imp(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], mode: str,
) -> None:
    args = [mode, "--root", str(tmp_path)]
    if mode == "--verify-protected":
        args += ["--policy", verifier.POLICIES[0],
                 "--profile", verifier.PROFILES[0]]
    assert verifier.main(args) == 1
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "VALIDATION_BLOCKED"
    assert output["economic_release"] == "WITHHELD"
    assert output["oos_release"] == "SEALED"


def test_s6_protected_science_refuses_fictional_identity() -> None:
    request = guard._fixture_and_request(operator.PROFILES[0], REVISION)
    with pytest.raises(ScienceEvidenceBlocked):
        verify_protected_science_sources(
            request, saved_result=b"{}", source_quality=b"{}",
            strict_reference=b"{}", oracle=b"{}",
        )


def test_s6_guarded_fictional_parent_worker_custody(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    tmp_path.chmod(0o700)
    policy, profile = operator.POLICIES[0], operator.PROFILES[0]
    monkeypatch.setattr(guard, "_checkout", lambda: REVISION)
    monkeypatch.setattr(guard, "_limits", lambda: None)
    monkeypatch.setattr(guard, "_stop", lambda _scope: True)
    monkeypatch.setattr(
        operator, "_command", lambda *_args: ["fictional-only-subprocess"],
    )

    def fictional_subprocess(_cmd: list[str], **_kwargs: object) -> SimpleNamespace:
        operator._worker(tmp_path, policy, profile, operator.FIXTURE_KIND)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(operator.subprocess, "run", fictional_subprocess)
    operator._parent(tmp_path, policy, profile, operator.FIXTURE_KIND)
    operator._verify_fictional(tmp_path, policy, profile)
    request = operator._request(operator.FIXTURE_KIND, policy, profile,
                                REVISION, tmp_path)
    blobs, worker, ack = custody.read_committed_set(
        tmp_path, operator._name(policy, profile),
        revision=REVISION, policy=policy, profile=profile,
        source_identity=request.source.dataset.content_hash,
        matrix_sha256="0" * 64, allow_fictional=True,
    )
    assert len(blobs) == 4 and worker and ack
    with pytest.raises(VerificationDenied):
        operator._parent(tmp_path, policy, profile, operator.FIXTURE_KIND)
    assert (tmp_path / operator._name(policy, profile)).is_dir()


def test_s6_no_verifier_grant_cannot_trigger_source(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    monkeypatch.setattr(
        verifier, "_protected_source",
        lambda *_args: pytest.fail("Protected source must remain inaccessible"),
    )
    with pytest.raises(VerificationDenied):
        verifier._parent(tmp_path, verifier.POLICIES[0], verifier.PROFILES[0])
