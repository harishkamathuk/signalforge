"""SF-308 owner-controlled external revision approval (single-user T2).

The sole trust anchor is a private, fixed-location, owner-UID record created
AFTER FIN. Neither the checkout, a CLI/env path, nor scenario permits can
select or mint its contents. No original source is read in this module.
"""
from __future__ import annotations

import hashlib
import json
import os
import pwd
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from signalforge.research.btc_raw_diagnostic_input import (
    FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH,
    FROZEN_FIVE_MINUTE_CLOSE_SHA256,
    FROZEN_ORIGINAL_AUDIT_SHA256,
    FROZEN_PROVISIONAL_REPORT_SHA256,
)
from signalforge.research.sf308_protected_v2_authority import (
    VerificationDenied,
    _hex,
    _time,
    canonical_bytes,
)

OWNER_EXECUTION_DECISION = (
    "https://github.com/harishkamathuk/signalforge/issues/308"
    "#issuecomment-7486985770"
)
OWNER_COR_DECISION = (
    "https://github.com/harishkamathuk/signalforge/issues/308"
    "#issuecomment-7487250978"
)
SCHEMA = "sf308-external-owner-revision-authority-v1"
EXECUTE = "RUN_ONE_PROTECTED_V2_SCENARIO"
VERIFY = "VERIFY_SAVED_SET_SOURCE_REPLAY_ONLY"
FOUR = "VERIFY_FOUR_SAVED_SETS_ONLY"
ACTIONS = (EXECUTE, VERIFY, FOUR)
STUDY = "SF308_HISTORICAL_IS_GROSS_R_V1"
REPO_ROOT = Path(__file__).resolve().parents[2]
MATRIX_REL = "docs/research/sf308-gross-modeled-r-study-prereg-v1.md"
SOURCE_REL = ".signalforge-data/sf088/evidence/evidence-only/generation-0001"
FIELDS = frozenset((
    "schema", "owner_decision", "corrective_decision",
    "execution_revision", "verifier_revision", "owner_uid",
    "study_id", "source_generation", "source_audit_sha256",
    "source_report_sha256", "source_dataset_sha256",
    "source_five_minute_sha256", "source_path", "matrix_sha256",
    "actions", "not_before", "expires_at", "revoked",
))


def _deny(condition: bool) -> None:
    if not condition:
        raise VerificationDenied("SF308_EXTERNAL_AUTHORITY_DENIED")


def authority_path() -> Path:
    """Fixed owner-home trust anchor, never read from environment or CLI."""
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    return home / ".config" / "signalforge" / "sf308-protected-v2-authority.json"


def _private_dir(path: Path, mode: int) -> None:
    _deny(not path.is_symlink())
    info = path.lstat()
    _deny(stat.S_ISDIR(info.st_mode)
          and stat.S_IMODE(info.st_mode) == mode
          and info.st_uid == os.getuid())


def _load_record(path: Path, *, revision: str, action: str) -> dict[str, Any]:
    """Validate owner custody, exact approved content and live revocation.

    Path is injected only by unit tests. Production calls authority_path().
    """
    _deny(_hex(revision, 40) and action in ACTIONS)
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    _deny(path == home / ".config" / "signalforge" / path.name
          and path.name == "sf308-protected-v2-authority.json")
    _deny(not home.is_symlink() and home.lstat().st_uid == os.getuid())
    config = home / ".config"
    _deny(not config.is_symlink())
    config_info = config.lstat()
    _deny(stat.S_ISDIR(config_info.st_mode)
          and config_info.st_uid == os.getuid()
          and not (stat.S_IMODE(config_info.st_mode) & 0o022))
    _private_dir(config / "signalforge", 0o700)
    _deny(not path.is_symlink())
    info = path.lstat()
    _deny(stat.S_ISREG(info.st_mode)
          and stat.S_IMODE(info.st_mode) == 0o600
          and info.st_uid == os.getuid() and info.st_nlink == 1
          and 0 < info.st_size <= 8192)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        before = os.fstat(fd)
        _deny(before.st_ino == info.st_ino and before.st_size == info.st_size)
        with os.fdopen(fd, "rb", closefd=False) as source:
            raw = source.read(8193)
        after = os.fstat(fd)
        _deny(len(raw) == before.st_size and
              before.st_ino == after.st_ino and
              before.st_mtime_ns == after.st_mtime_ns)
    finally:
        os.close(fd)
    try:
        value: dict[str, Any] = json.loads(raw)
    except (UnicodeDecodeError, ValueError) as exc:
        raise VerificationDenied("SF308_EXTERNAL_AUTHORITY_DENIED") from exc
    _deny(type(value) is dict and set(value) == FIELDS)
    _deny(raw == canonical_bytes(value))
    _deny(
        value["schema"] == SCHEMA
        and value["owner_decision"] == OWNER_EXECUTION_DECISION
        and value["corrective_decision"] == OWNER_COR_DECISION
        and type(value["owner_uid"]) is int
        and value["owner_uid"] == os.getuid()
        and value["study_id"] == STUDY
        and value["source_generation"] == "generation-0001"
        and value["source_audit_sha256"] == FROZEN_ORIGINAL_AUDIT_SHA256
        and value["source_report_sha256"] == FROZEN_PROVISIONAL_REPORT_SHA256
        and value["source_dataset_sha256"]
        == FROZEN_DIAGNOSTIC_DATASET_CONTENT_HASH
        and value["source_five_minute_sha256"]
        == FROZEN_FIVE_MINUTE_CLOSE_SHA256
        and value["source_path"] == str(REPO_ROOT / SOURCE_REL)
        and _hex(value["execution_revision"], 40)
        and _hex(value["verifier_revision"], 40)
        and _hex(value["matrix_sha256"], 64)
        and type(value["actions"]) is list
        and value["actions"] == list(ACTIONS)
        and value["revoked"] is False
    )
    _deny(revision == (
        value["execution_revision"] if action == EXECUTE
        else value["verifier_revision"]
    ))
    now = datetime.now(UTC)
    beginning = _time(value["not_before"])
    expiry = _time(value["expires_at"])
    _deny(beginning <= now < expiry and beginning < expiry
          and (expiry - beginning).total_seconds() <= 86400)
    _deny(not (path.parent / "sf308-protected-v2-authority.revoked").exists())
    matrix = REPO_ROOT / MATRIX_REL
    _deny(matrix.is_file()
          and hashlib.sha256(matrix.read_bytes()).hexdigest()
          == value["matrix_sha256"])
    return value


def approved_authority(revision: str, action: str) -> dict[str, Any]:
    """Read independent local owner approval; never issue a grant."""
    try:
        return _load_record(authority_path(), revision=revision, action=action)
    except (OSError, TypeError, KeyError, OverflowError) as exc:
        raise VerificationDenied("SF308_EXTERNAL_AUTHORITY_DENIED") from exc
