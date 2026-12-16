"""SF-308 S6-M1 fictional-only authority and fail-closed consumption tests."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from signalforge.research import sf308_protected_v2_authority as authority

NOW = datetime(2026, 12, 7, tzinfo=UTC)
EXECUTION_REVISION = "a" * 40
VERIFIER_REVISION = "b" * 40
DECISION = "https://github.com/harishkamathuk/signalforge/issues/308#issuecomment-fictional"
EXPECTED = {
    "source_audit_sha256": "1" * 64,
    "source_report_sha256": "2" * 64,
    "source_dataset_sha256": "3" * 64,
    "source_five_minute_sha256": "4" * 64,
    "source_object_id": "fictional-source",
    "source_path": "/fake/fictional/source",
    "matrix_sha256": "5" * 64,
    "study_id": "fictional-stage6",
    "attempt_id": "fictional-attempt",
    "set_id": "fictional-set",
    "set_path": "/fake/fictional/set",
    "policy": "BTC_OHLC_PATH_V1",
    "profile": "REFERENCE_RAW",
    "receipt_sha256": "6" * 64,
    "ack_sha256": "7" * 64,
    "worker_nonce": "fictional-worker-nonce",
    "worker_scope": "fictional-worker.scope",
    "verifier_nonce": "fictional-verifier-nonce",
    "verifier_scope": "fictional-verifier.scope",
    "recipient": "fictional-owner",
}


def _permit() -> dict[str, object]:
    return {
        **EXPECTED,
        "schema": authority.PERMIT_SCHEMA,
        "action": authority.VERIFY_ACTION,
        "science_contract": authority.SCIENCE_CONTRACT,
        "decision_url": DECISION,
        "source_generation": authority.SOURCE_GENERATION,
        "execution_revision": EXECUTION_REVISION,
        "verifier_revision": VERIFIER_REVISION,
        "owner_uid": 1000,
        "recipient": "fictional-owner",
        "not_before": (NOW - timedelta(minutes=1)).isoformat(),
        "expires_at": (NOW + timedelta(minutes=5)).isoformat(),
        "memory_bytes": authority.MEMORY_MAX,
        "swap_bytes": 0,
        "tasks_max": authority.TASKS_MAX,
        "address_bytes": authority.ADDRESS_MAX,
        "file_size_bytes": authority.FILE_MAX,
        "cpu_seconds": authority.CPU_MAX,
        "wall_seconds": authority.WALL_MAX,
    }


def _check(permit: dict[str, object], **overrides: object) -> str:
    kwargs = dict(
        decision_url=DECISION,
        execution_revision=EXECUTION_REVISION,
        verifier_revision=VERIFIER_REVISION,
        owner_uid=1000,
        expected=EXPECTED,
        now=NOW,
    )
    kwargs.update(overrides)
    return authority.validate_permit(permit, **kwargs)


def test_s6_m1_positive_fictional_authority_is_pure_contract() -> None:
    digest = _check(_permit())
    assert len(digest) == 64
    assert digest == _check(_permit())
    authority.verify_only_action(authority.VERIFY_ACTION)
    with pytest.raises(authority.VerificationDenied):
        authority.require_protected_activation()


@pytest.mark.parametrize(("field", "wrong"), [
    ("schema", "sf296-worker-receipt-v1"),
    ("action", "RUN_ORIGINAL_SOURCE"),
    ("source_generation", "generation-0002"),
    ("science_contract", "sf308-scenario-conditioned-science-v1"),
    ("decision_url", "https://example.invalid/unknown"),
    ("source_audit_sha256", "9" * 64),
    ("source_dataset_sha256", "8" * 64),
    ("matrix_sha256", "0" * 64),
    ("execution_revision", "c" * 40),
    ("verifier_revision", "c" * 40),
    ("source_path", "/fake/substituted"),
    ("source_object_id", "foreign"),
    ("set_id", "foreign-set"),
    ("set_path", "/fake/foreign"),
    ("policy", "UNKNOWN_PATH"),
    ("profile", "UNKNOWN_RAW"),
    ("receipt_sha256", "a" * 64),
    ("ack_sha256", "b" * 64),
    ("worker_nonce", "different"),
    ("worker_scope", "foreign.scope"),
    ("verifier_nonce", "different"),
    ("verifier_scope", "foreign.scope"),
    ("owner_uid", 1001),
    ("recipient", "other-owner"),
    ("memory_bytes", authority.MEMORY_MAX + 1),
    ("cpu_seconds", authority.CPU_MAX + 1),
    ("wall_seconds", authority.WALL_MAX + 1),
    ("swap_bytes", 1),
    ("tasks_max", authority.TASKS_MAX + 1),
    ("file_size_bytes", authority.FILE_MAX + 1),
    ("address_bytes", authority.ADDRESS_MAX + 1),
])
def test_s6_m1_mismatched_permit_denied(field: str, wrong: object) -> None:
    permit = _permit()
    permit[field] = wrong
    with pytest.raises(authority.VerificationDenied):
        _check(permit)


@pytest.mark.parametrize("change", ["missing", "extra", "expired", "future", "reversed"])
def test_s6_m1_missing_extra_and_expiry_denied(change: str) -> None:
    permit = _permit()
    if change == "missing":
        permit.pop("receipt_sha256")
    elif change == "extra":
        permit["allow_execution"] = True
    elif change == "expired":
        permit["expires_at"] = (NOW - timedelta(seconds=1)).isoformat()
    elif change == "future":
        permit["not_before"] = (NOW + timedelta(seconds=1)).isoformat()
    else:
        permit["not_before"] = (NOW + timedelta(minutes=2)).isoformat()
        permit["expires_at"] = (NOW + timedelta(minutes=1)).isoformat()
    with pytest.raises(authority.VerificationDenied):
        _check(permit)


def test_s6_m1_revoked_and_wrong_approved_revision_denied() -> None:
    with pytest.raises(authority.VerificationDenied):
        _check(_permit(), revoked=True)
    with pytest.raises(authority.VerificationDenied):
        _check(_permit(), verifier_revision="c" * 40)
    with pytest.raises(authority.VerificationDenied):
        _check(_permit(), execution_revision="c" * 40)


def test_s6_m1_verifier_cannot_repurpose_permit_for_worker() -> None:
    with pytest.raises(authority.VerificationDenied):
        authority.verify_only_action("RUN_HISTORICAL_SCENARIO")
    with pytest.raises(authority.VerificationDenied):
        authority.verify_only_action("DISCLOSE_ECONOMICS")


def test_s6_m1_atomic_single_use_and_crash_no_rollback(tmp_path) -> None:
    tmp_path.chmod(0o700)
    digest = _check(_permit())
    consumed = authority.consume_once(
        root=tmp_path, permit_sha256=digest, verifier_nonce="fictional-once",
    )
    assert consumed.exists()
    assert consumed.stat().st_mode & 0o777 == 0o600
    original = consumed.read_bytes()
    with pytest.raises(authority.VerificationDenied):
        authority.consume_once(
            root=tmp_path, permit_sha256=digest, verifier_nonce="fictional-retry",
        )
    assert consumed.read_bytes() == original


def test_s6_m1_symlink_and_nonprivate_custody_denied(tmp_path) -> None:
    digest = _check(_permit())
    alias = tmp_path.parent / (tmp_path.name + "-alias")
    tmp_path.chmod(0o700)
    alias.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(authority.VerificationDenied):
        authority.consume_once(
            root=alias, permit_sha256=digest, verifier_nonce="fictional-once",
        )
    tmp_path.chmod(0o755)
    with pytest.raises(authority.VerificationDenied):
        authority.consume_once(
            root=tmp_path, permit_sha256=digest, verifier_nonce="fictional-once",
        )


def test_s6_m1_concurrent_duplicate_consumption_has_exactly_one_winner(tmp_path) -> None:
    """N02: atomic exclusive creation denies the second concurrent verifier."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    tmp_path.chmod(0o700)
    digest = _check(_permit())
    start = Barrier(2)

    def invoke(nonce: str) -> str:
        start.wait(timeout=10)
        try:
            authority.consume_once(
                root=tmp_path, permit_sha256=digest, verifier_nonce=nonce,
            )
            return "CONSUMED"
        except authority.VerificationDenied:
            return "DENIED"

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(invoke, "fictional-worker-1")
        second = pool.submit(invoke, "fictional-worker-2")
        outcomes = [first.result(), second.result()]
    assert sorted(outcomes) == ["CONSUMED", "DENIED"]
    marker = tmp_path / ("verify-consumed-" + digest + ".json")
    assert marker.is_file()
    assert marker.stat().st_mode & 0o777 == 0o600
