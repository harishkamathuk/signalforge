"""SF-308 Stage 6: prospective, non-operative detached-verifier authority.

This isolated contract does NOT read a protected source, issue grants, launch
workers, enable historical replay, or provide an economic-release interface.
Authentic protected verification remains hard-disabled until a later owner gate.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

PERMIT_SCHEMA = "sf308-protected-detached-verification-permit-v1"
ATTESTATION_SCHEMA = "sf308-protected-source-replay-attestation-v1"
VERIFY_ACTION = "VERIFY_SAVED_SET_SOURCE_REPLAY_ONLY"
SCIENCE_CONTRACT = "sf308-scenario-conditioned-science-v2"
POLICIES = frozenset(("BTC_OHLC_PATH_V1", "BTC_OLHC_PATH_V1"))
PROFILES = frozenset(("REFERENCE_RAW", "ADVERSE_RAW"))
SOURCE_GENERATION = "generation-0001"
MEMORY_MAX = 3 * 1024**3
ADDRESS_MAX = 4 * 1024**3
FILE_MAX = 512 * 1024**2
CPU_MAX = 3600
WALL_MAX = 5400
TASKS_MAX = 64

# There is deliberately no enabled owner decision or source-reading entry point.
PROTECTED_VERIFY_DECISION: str | None = None

_FIELDS = frozenset((
    "schema", "action", "decision_url", "study_id", "science_contract",
    "source_generation", "source_audit_sha256", "source_report_sha256",
    "source_dataset_sha256", "source_five_minute_sha256",
    "source_object_id", "source_path", "matrix_sha256",
    "execution_revision", "verifier_revision", "owner_uid",
    "attempt_id", "set_id", "set_path", "policy", "profile",
    "receipt_sha256", "ack_sha256", "worker_nonce", "worker_scope",
    "verifier_nonce", "verifier_scope", "not_before", "expires_at",
    "memory_bytes", "swap_bytes", "tasks_max", "address_bytes",
    "file_size_bytes", "cpu_seconds", "wall_seconds", "recipient",
))


class VerificationDenied(ValueError):
    """No protected science or source access is authorised on admission error."""


def _require(condition: bool) -> None:
    if not condition:
        raise VerificationDenied("SF308_VERIFICATION_DENIED")


def _hex(value: object, length: int) -> bool:
    return (
        type(value) is str
        and len(value) == length
        and all(character in "0123456789abcdef" for character in value)
    )


def _nonempty(value: object) -> bool:
    return type(value) is str and 0 < len(value) <= 1024


def _time(value: object) -> datetime:
    _require(type(value) is str)
    assert isinstance(value, str)
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise VerificationDenied("SF308_VERIFICATION_DENIED") from exc
    offset = result.utcoffset()
    _require(offset is not None and offset.total_seconds() == 0)
    return result.astimezone(UTC)


def canonical_bytes(value: Mapping[str, Any]) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
            + "\n").encode("utf-8")


def validate_permit(
    value: Mapping[str, Any],
    *,
    decision_url: str,
    execution_revision: str,
    verifier_revision: str,
    owner_uid: int,
    expected: Mapping[str, str],
    now: datetime,
    revoked: bool = False,
) -> str:
    """Validate a fully pinned prospective permit without opening any source.

    The caller MUST independently attest 'expected' from approved source,
    matrix, completed receipt and parent ACK, rather than from permit contents.
    This function is a pure contract check; it never confers source privileges.
    Returns the immutable permit digest used for exclusive consumption.
    """
    _require(type(value) is dict and set(value) == _FIELDS)
    _require(not revoked)
    _require(
        value["schema"] == PERMIT_SCHEMA
        and value["action"] == VERIFY_ACTION
        and value["science_contract"] == SCIENCE_CONTRACT
        and value["source_generation"] == SOURCE_GENERATION
        and value["decision_url"] == decision_url
        and _nonempty(decision_url)
        and value["execution_revision"] == execution_revision
        and value["verifier_revision"] == verifier_revision
        and _hex(execution_revision, 40)
        and _hex(verifier_revision, 40)
        and type(owner_uid) is int and owner_uid >= 0
        and type(value["owner_uid"]) is int
        and value["owner_uid"] == owner_uid
    )
    for key in ("source_audit_sha256", "source_report_sha256",
                "source_dataset_sha256", "source_five_minute_sha256",
                "matrix_sha256", "receipt_sha256", "ack_sha256"):
        _require(_hex(value[key], 64))
    for key in ("study_id", "source_object_id", "source_path", "attempt_id",
                "set_id", "set_path", "worker_nonce", "worker_scope",
                "verifier_nonce", "verifier_scope", "recipient"):
        _require(_nonempty(value[key]))
    _require(value["policy"] in POLICIES and value["profile"] in PROFILES)
    _require(type(value["policy"]) is str and type(value["profile"]) is str)
    _require(type(expected) is dict)
    _require(set(expected) == {
        "source_audit_sha256", "source_report_sha256",
        "source_dataset_sha256", "source_five_minute_sha256",
        "source_object_id", "source_path", "matrix_sha256",
        "study_id", "attempt_id", "set_id", "set_path",
        "policy", "profile", "receipt_sha256", "ack_sha256",
        "worker_nonce", "worker_scope", "verifier_nonce", "verifier_scope",
        "recipient",
    })
    _require(all(value[key] == wanted for key, wanted in expected.items()))
    _require(
        type(value["cpu_seconds"]) is int and 0 < value["cpu_seconds"] <= CPU_MAX
        and type(value["wall_seconds"]) is int
        and 0 < value["wall_seconds"] <= WALL_MAX
        and type(value["memory_bytes"]) is int
        and 0 < value["memory_bytes"] <= MEMORY_MAX
        and type(value["swap_bytes"]) is int and value["swap_bytes"] == 0
        and type(value["tasks_max"]) is int and 0 < value["tasks_max"] <= TASKS_MAX
        and type(value["address_bytes"]) is int
        and 0 < value["address_bytes"] <= ADDRESS_MAX
        and type(value["file_size_bytes"]) is int
        and 0 < value["file_size_bytes"] <= FILE_MAX
    )
    begin, end = _time(value["not_before"]), _time(value["expires_at"])
    _require(now.utcoffset() is not None)
    current = now.astimezone(UTC)
    _require(begin <= current < end and begin < end)
    _require((end - begin).total_seconds() <= 7200)
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def verify_only_action(action: str) -> None:
    """A verification-only permit may never be used to start a worker."""
    _require(type(action) is str and action == VERIFY_ACTION)


def consume_once(
    *, root: Path, permit_sha256: str, verifier_nonce: str,
    kind: str = "verify",
) -> Path:
    """Irreversibly consume in existing 0700 fictional/private T2 custody.

    This helper is NOT a grant issuer. It may be called only after independent
    validation, scope/worker inactivity checks and owner authorisation.
    O_EXCL/O_NOFOLLOW and fsync provide a single winner across invocations.
    A crash after creation MUST NOT delete or retry the consumption marker.
    """
    _require(_hex(permit_sha256, 64) and _nonempty(verifier_nonce))
    _require(kind in ("verify", "execution"))
    _require(root.is_dir() and not root.is_symlink())
    metadata = root.stat()
    _require(
        stat.S_IMODE(metadata.st_mode) == 0o700
        and metadata.st_uid == os.getuid()
    )
    marker = root / (kind + "-consumed-" + permit_sha256 + ".json")
    content = canonical_bytes({
        "schema": "sf308-protected-permit-consumption-v1",
        "kind": kind,
        "permit_sha256": permit_sha256,
        "verifier_nonce": verifier_nonce,
    })
    try:
        descriptor = os.open(
            marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600,
        )
    except OSError as exc:
        raise VerificationDenied("SF308_VERIFICATION_DENIED") from exc
    with os.fdopen(descriptor, "wb") as file:
        os.fchmod(file.fileno(), 0o600)
        file.write(content)
        file.flush()
        os.fsync(file.fileno())
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    return marker


def require_protected_activation() -> None:
    """Hard deny authentic source reads until a SEPARATE future owner decision."""
    _require(PROTECTED_VERIFY_DECISION is not None)
