"""Focused tests for the new owner-controlled external T2 authority boundary."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from types import SimpleNamespace

import pytest

from scripts import sf296_guarded_v2 as guard
from scripts import sf308_protected_v2_operator as operator
from scripts import sf308_protected_v2_verifier as verifier
from signalforge.research import sf308_external_revision_authority as auth
from signalforge.research.sf308_protected_v2_authority import (
    VerificationDenied,
    canonical_bytes,
)

REVISION = "f" * 40
DIFFERENT = "e" * 40


@pytest.fixture
def owner_record(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> tuple[Path, dict[str, object]]:
    """An isolated, fictional private owner home; no SF-088 source touched."""
    monkeypatch.setattr(
        auth.pwd, "getpwuid", lambda _uid: SimpleNamespace(pw_dir=str(tmp_path)),
    )
    config = tmp_path / ".config"
    config.mkdir(mode=0o700)
    private = config / "signalforge"
    private.mkdir(mode=0o700)
    path = auth.authority_path()
    now = datetime.now(UTC)
    matrix = auth.REPO_ROOT / auth.MATRIX_REL
    record: dict[str, object] = {
        "schema": auth.SCHEMA,
        "owner_decision": auth.OWNER_EXECUTION_DECISION,
        "corrective_decision": auth.OWNER_COR_DECISION,
        "execution_revision": REVISION,
        "verifier_revision": REVISION,
        "owner_uid": os.getuid(),
        "study_id": auth.STUDY,
        "source_generation": "generation-0001",
        "source_audit_sha256": auth.FROZEN_ORIGINAL_AUDIT_SHA256,
        "source_report_sha256": auth.FROZEN_PROVISIONAL_REPORT_SHA256,
        "source_dataset_sha256": auth.FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
        "source_five_minute_sha256": auth.FROZEN_FIVE_MINUTE_CLOSE_SHA256,
        "source_path": str(auth.REPO_ROOT / auth.SOURCE_REL),
        "matrix_sha256": hashlib.sha256(matrix.read_bytes()).hexdigest(),
        "actions": list(auth.ACTIONS),
        "not_before": (now - timedelta(minutes=1)).isoformat(),
        "expires_at": (now + timedelta(hours=20)).isoformat(),
        "revoked": False,
    }
    path.write_bytes(canonical_bytes(record))
    path.chmod(0o600)
    return path, record


def test_external_owner_record_positive_and_distinct_revision(
    owner_record: tuple[Path, dict[str, object]],
) -> None:
    _path, record = owner_record
    assert auth.approved_authority(REVISION, auth.EXECUTE) == record
    assert auth.approved_authority(REVISION, auth.VERIFY) == record
    assert auth.approved_authority(REVISION, auth.FOUR) == record
    with pytest.raises(VerificationDenied):
        auth.approved_authority(DIFFERENT, auth.EXECUTE)
    with pytest.raises(VerificationDenied):
        auth.approved_authority(REVISION, "RUN_UNAPPROVED")


@pytest.mark.parametrize("mutation", [
    "wrong_owner", "wrong_decision", "wrong_matrix", "wrong_source",
    "wrong_actions", "expired", "future", "revoked", "extra_field",
    "reordered_json", "wrong_version", "long_validity",
])
def test_external_owner_record_mutations_denied(
    owner_record: tuple[Path, dict[str, object]], mutation: str,
) -> None:
    path, value = owner_record
    modified = dict(value)
    if mutation == "wrong_owner":
        modified["owner_uid"] = os.getuid() + 1
    elif mutation == "wrong_decision":
        modified["owner_decision"] = "self-supplied"
    elif mutation == "wrong_matrix":
        modified["matrix_sha256"] = "a" * 64
    elif mutation == "wrong_source":
        modified["source_dataset_sha256"] = "b" * 64
    elif mutation == "wrong_actions":
        modified["actions"] = [auth.EXECUTE, auth.VERIFY]
    elif mutation == "expired":
        modified["expires_at"] = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
    elif mutation == "future":
        modified["not_before"] = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    elif mutation == "revoked":
        modified["revoked"] = True
    elif mutation == "extra_field":
        modified["self_approval"] = "yes"
    elif mutation == "wrong_version":
        modified["schema"] = "legacy"
    elif mutation == "long_validity":
        modified["expires_at"] = (
            datetime.now(UTC) + timedelta(days=3)
        ).isoformat()
    if mutation == "reordered_json":
        path.write_text(json.dumps(modified, indent=2), encoding="utf-8")
    else:
        path.write_bytes(canonical_bytes(modified))
    with pytest.raises(VerificationDenied):
        auth.approved_authority(REVISION, auth.EXECUTE)


def test_external_owner_record_filesystem_revocation_and_no_fallback(
    owner_record: tuple[Path, dict[str, object]], tmp_path: Path,
) -> None:
    path, record = owner_record
    path.parent.joinpath("sf308-protected-v2-authority.revoked").touch(mode=0o600)
    with pytest.raises(VerificationDenied):
        auth.approved_authority(REVISION, auth.VERIFY)
    path.parent.joinpath("sf308-protected-v2-authority.revoked").unlink()
    path.chmod(0o644)
    with pytest.raises(VerificationDenied):
        auth.approved_authority(REVISION, auth.VERIFY)
    path.chmod(0o600)
    path.unlink()
    target = tmp_path / "substitute.json"
    target.write_bytes(canonical_bytes(record))
    path.symlink_to(target)
    with pytest.raises(VerificationDenied):
        auth.approved_authority(REVISION, auth.VERIFY)


def test_world_writable_authority_parent_denied(
    owner_record: tuple[Path, dict[str, object]],
) -> None:
    path, _record = owner_record
    config = path.parent.parent
    config.chmod(0o777)
    try:
        with pytest.raises(VerificationDenied):
            auth.approved_authority(REVISION, auth.EXECUTE)
    finally:
        config.chmod(0o700)


def test_protected_source_denied_before_any_original_loader_without_authority(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """The new caller path cannot reach SF-088 source with a missing anchor."""
    tmp_path.chmod(0o700)
    monkeypatch.setattr(guard, "_checkout", lambda: REVISION)
    monkeypatch.setattr(
        auth, "authority_path", lambda: tmp_path / "missing-owner-record.json",
    )
    from signalforge.research import btc_raw_diagnostic_input as raw
    monkeypatch.setattr(
        raw, "load_sf095_raw_diagnostic_source",
        lambda *_args: pytest.fail("Original source loader was reached"),
    )
    with pytest.raises(VerificationDenied):
        operator._request(
            operator.SCIENCE_KIND, operator.POLICIES[0],
            operator.PROFILES[0], REVISION, tmp_path,
        )
    with pytest.raises(VerificationDenied):
        verifier._protected_source(
            verifier.POLICIES[0], verifier.PROFILES[0], REVISION,
        )


def test_verifier_clean_checkout_independently_pinned(
    monkeypatch: pytest.MonkeyPatch,
    owner_record: tuple[Path, dict[str, object]],
) -> None:
    monkeypatch.setattr(guard, "_checkout", lambda: REVISION)
    verifier._activate(auth.VERIFY)
    assert verifier.APPROVED_EXECUTION_REVISION == REVISION
    assert verifier.APPROVED_VERIFIER_REVISION == REVISION
    monkeypatch.setattr(guard, "_checkout", lambda: DIFFERENT)
    with pytest.raises(VerificationDenied):
        verifier._activate(auth.VERIFY)


def test_execution_caller_requires_external_approval_and_matching_one_use_grant(
    owner_record: tuple[Path, dict[str, object]],
    tmp_path: Path,
) -> None:
    """A saved single-use permit cannot itself become independent owner approval."""
    path, approval = owner_record
    root = tmp_path / "fictional-attempt"
    root.mkdir(mode=0o700)
    policy, profile = operator.POLICIES[0], operator.PROFILES[0]
    now = datetime.now(UTC)
    permit = {
        "schema": operator.EXECUTION_GRANT_SCHEMA,
        "action": auth.EXECUTE,
        "decision_url": auth.OWNER_EXECUTION_DECISION,
        "matrix_sha256": approval["matrix_sha256"],
        "revision": REVISION,
        "owner_uid": os.getuid(),
        "attempt_id": root.name,
        "policy": policy,
        "profile": profile,
        "source_generation": "generation-0001",
        "source_audit_sha256": auth.FROZEN_ORIGINAL_AUDIT_SHA256,
        "source_report_sha256": auth.FROZEN_PROVISIONAL_REPORT_SHA256,
        "source_dataset_sha256": auth.FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
        "source_five_minute_sha256": auth.FROZEN_FIVE_MINUTE_CLOSE_SHA256,
        "study_id": auth.STUDY,
        "not_before": (now - timedelta(minutes=1)).isoformat(),
        "expires_at": (now + timedelta(minutes=30)).isoformat(),
        "revoked": False,
    }
    from scripts import sf296_guarded_v2 as guarded

    grant_file = root / (
        operator.PERMIT_PREFIX + policy.lower() + "-" + profile.lower()
        + ".json"
    )
    guarded._json(grant_file, permit)
    expected = hashlib.sha256(canonical_bytes(permit)).hexdigest()
    assert operator._protected_grant(root, REVISION, policy, profile) == expected
    with pytest.raises(VerificationDenied):
        operator._protected_grant(root, DIFFERENT, policy, profile)
    path.parent.joinpath("sf308-protected-v2-authority.revoked").touch(mode=0o600)
    with pytest.raises(VerificationDenied):
        operator._protected_grant(root, REVISION, policy, profile)


def test_revocation_after_worker_stops_blocks_parent_promotion(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """The original protected source is never needed for a stop-boundary test."""
    tmp_path.chmod(0o700)
    policy, profile = operator.POLICIES[0], operator.PROFILES[0]
    name = operator._name(policy, profile)
    monkeypatch.setattr(guard, "_checkout", lambda: REVISION)
    monkeypatch.setattr(operator, "_admit_study_order", lambda *_a: None)
    monkeypatch.setattr(
        auth, "approved_authority",
        lambda _revision, _action: {"matrix_sha256": "d" * 64},
    )
    monkeypatch.setattr(
        operator, "_command", lambda *_a: ["fictional-controlled-worker"],
    )
    monkeypatch.setattr(guard, "_stop", lambda _scope: True)
    monkeypatch.setattr(
        operator, "_original_source_identity",
        lambda: auth.FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
    )
    monkeypatch.setattr(custody := operator.custody,
                        "check_staged_worker", lambda *_a, **_kw: b"")
    calls = 0

    def granted_then_revoked(*_args: object) -> str:
        nonlocal calls
        calls += 1
        if calls > 1:
            raise VerificationDenied("OWNER_REVOKED")
        return "a" * 64

    monkeypatch.setattr(operator, "_protected_grant", granted_then_revoked)

    def artificial_worker(_command: list[str], **_kwargs: object) -> SimpleNamespace:
        marker = guard._record(tmp_path / operator.MARKER, root=tmp_path)
        stage = tmp_path / (name + ".staging")
        guard._json(stage / custody.RECEIPT, {
            "schema": custody.RECEIPT_SCHEMA,
            "revision": REVISION,
            "policy": policy,
            "profile": profile,
            "nonce": marker["nonce"],
            "scope": marker["scope"],
            "source_kind": operator.SCIENCE_KIND,
            "source_identity": auth.FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
        })
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(operator.subprocess, "run", artificial_worker)
    with pytest.raises(VerificationDenied):
        operator._parent(tmp_path, policy, profile, operator.SCIENCE_KIND)
    assert calls == 2
    assert not (tmp_path / name).exists()
    assert (tmp_path / (name + ".staging")).is_dir()
    assert (tmp_path / ("execution-consumed-" + "a" * 64 + ".json")).exists()
