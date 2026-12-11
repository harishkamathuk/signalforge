"""Authenticate a finite owner scope before any original resource is accessed."""

import fcntl
import hashlib
import os
import re
import stat
import subprocess
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.diagnostics import Category, OperationalFailure
from signalforge.explorer.scope import ApprovedScope, LocalConfig, strict_json, utc

API = "https://api.github.com/repos/harishkamathuk/signalforge"
DECISION = "APPROVE_SF335_IS_SINGLE_DECISION_READ_ONLY_V1"
COMMENT = re.compile(
    r"https://github\.com/harishkamathuk/signalforge/issues/335#issuecomment-([0-9]+)"
)


def _private_control(path: Path, maximum: int) -> bytes:
    # Control reads cannot follow path aliases or read a device/FIFO.
    if not path.is_absolute() or path.resolve(strict=True) != path or os.getuid() == 0:
        raise AdapterUnavailable()
    for parent in path.parents:
        info = parent.stat()
        if info.st_uid not in (0, os.getuid()) or (
            info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX
        ):
            raise AdapterUnavailable()
    parent_info = path.parent.stat()
    if parent_info.st_uid != os.getuid() or stat.S_IMODE(parent_info.st_mode) != 0o700:
        raise AdapterUnavailable()
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid()
                or stat.S_IMODE(before.st_mode) != 0o600 or before.st_nlink != 1
                or not 0 < before.st_size <= maximum):
            raise AdapterUnavailable()
        raw = stream.read(maximum + 1)
        after = os.fstat(stream.fileno())
        if (len(raw) != before.st_size or before.st_size != after.st_size
                or before.st_mtime_ns != after.st_mtime_ns
                or before.st_ctime_ns != after.st_ctime_ns):
            raise AdapterUnavailable()
        return raw


def load_config(config_path: Path) -> LocalConfig:
    """Load only private control configuration; do not inspect original paths."""
    config = LocalConfig.model_validate(strict_json(_private_control(config_path, 16 * 1024)))
    control, scope, custody, candles = (
        Path(config.control_root), Path(config.scope_file),
        Path(config.custody_root), Path(config.candle_source_root),
    )
    if (not all(p.is_absolute() and ".." not in p.parts
                for p in (control, scope, custody, candles))
            or scope.parent != control or scope == config_path
            or config_path.parent != control):
        raise AdapterUnavailable()
    roots = (control, custody, candles)
    if any(a.is_relative_to(b) or b.is_relative_to(a)
           for i, a in enumerate(roots) for b in roots[i + 1:]):
        raise AdapterUnavailable()
    return config


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        raise AdapterUnavailable()


def github_get(path: str) -> dict[str, Any]:
    """Fetch only fixed repository API routes, bounded and without redirects."""
    if not re.fullmatch(r"/(?:issues/comments|pulls)/[0-9]+", path):
        raise AdapterUnavailable()
    request = urllib.request.Request(API + path, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "SignalForge-local-explorer",
    })
    # Reuse the local authenticated gh session for a private repo without
    # placing credentials in config, command arguments or browser state.
    token = subprocess.run(
        ["gh", "auth", "token"], capture_output=True, check=True, timeout=3,
    ).stdout.decode("utf-8").strip()
    if not token or len(token) > 4096 or any(c.isspace() for c in token):
        raise AdapterUnavailable()
    request.add_header("Authorization", "Bearer " + token)
    opener = urllib.request.build_opener(_NoRedirect())
    with opener.open(request, timeout=3) as response:
        data = response.read(65537)
    if len(data) > 65536:
        raise AdapterUnavailable()
    payload = strict_json(data)
    if not isinstance(payload, dict):
        raise AdapterUnavailable()
    return payload


@dataclass
class LiveAuthority:
    """Keep only control state and bounded approval lease, never original bytes."""

    config: LocalConfig
    config_path: Path
    scope: ApprovedScope
    scope_digest: str
    commitment: str
    decision_url: str
    checked_until: datetime
    get: Callable[[str], dict[str, Any]]
    lease_deadline: float = field(default=0.0, init=False)
    grant_deadline: float = field(init=False)

    def __post_init__(self) -> None:
        self.grant_deadline = time.monotonic() + max(
            0.0, (utc(self.scope.expires_at) - datetime.now(UTC)).total_seconds(),
        )

    def seconds_left(self) -> float:
        """Bound authority by both UTC and monotonic grant/lease deadlines."""
        now = datetime.now(UTC)
        monotonic = time.monotonic()
        return min((utc(self.scope.expires_at) - now).total_seconds(),
                   (self.checked_until - now).total_seconds(),
                   self.grant_deadline - monotonic, self.lease_deadline - monotonic)

    def _check_local(self, now: datetime) -> None:
        if (time.monotonic() >= self.grant_deadline
                or now.tzinfo is None or not utc(self.scope.not_before) <= now
                < utc(self.scope.expires_at)
                or os.getuid() != self.scope.owner_uid
                or os.path.lexists(Path(self.config.control_root) / "sf335.revoked")
                or hashlib.sha256(_private_control(
                    self.config_path, 16 * 1024,
                )).hexdigest() != self.scope.config_sha256
                or hashlib.sha256(_private_control(
                    Path(self.config.scope_file), 64 * 1024,
                )).hexdigest() != self.scope_digest):
            raise AdapterUnavailable()

    def refresh(self, now: datetime) -> None:
        """Check live private scope and renew the short remote lease if due."""
        self._check_local(now)
        if now >= self.checked_until or time.monotonic() >= self.lease_deadline:
            started = time.monotonic()
            _check_comment(self.scope, self.commitment, self.decision_url, self.get)
            finished = now + timedelta(seconds=time.monotonic() - started)
            # A local revocation during remote IO must not permit one last view.
            self._check_local(finished)
            deadline = min(
                utc(self.scope.expires_at),
                now + timedelta(seconds=self.scope.public_approval_lease_seconds),
            )
            if finished >= deadline:
                raise AdapterUnavailable()
            self.checked_until = deadline
            self.lease_deadline = min(self.grant_deadline, started +
                                      self.scope.public_approval_lease_seconds)


def scope_commitment(raw: bytes) -> str:
    """Commit exact scope bytes; a secret 256-bit nonce inside prevents guessing."""
    return hashlib.sha256(b"SF335_PRIVATE_SCOPE_V1\x00" + raw).hexdigest()


def _check_comment(
    scope: ApprovedScope, commitment: str, decision_url: str,
    get: Callable[[str], dict[str, Any]],
) -> None:
    match = COMMENT.fullmatch(decision_url)
    if match is None:
        raise AdapterUnavailable()
    comment = get("/issues/comments/" + match[1])
    body = comment.get("body")
    if (not isinstance(body, str)
            or comment.get("issue_url") != API + "/issues/335"
            or comment.get("user", {}).get("login") != scope.owner_login):
        raise AdapterUnavailable()
    required = (
        f"decision: {DECISION}",
        f"software_revision: {scope.software_revision}",
        f"implementation_pr: {scope.implementation_pr_number}",
        f"approval_slot: {scope.approval_slot}",
        f"scope_commitment: {commitment}",
        "scope: ONE_PRIVATE_IS_DECISION",
        "allow_mixed_saved_authentication: true",
        "allow_full_saved_structure_checks: true",
        "candle_binding: OWNER_RETAINED_ACCEPTED_ORIGINAL_AUDIT",
        "display: OWNER_PRIVATE_LOOPBACK_ONLY",
        "private_scope: OWNER_RETAINED_EXACT_FILES_FIELDS_LIMITS",
    )
    lines = body.splitlines()
    if len(lines) != len(required) or set(lines) != set(required):
        raise AdapterUnavailable()
    pr = get(f"/pulls/{scope.implementation_pr_number}")
    merged = pr.get("merged_at")
    created = comment.get("created_at")
    if (pr.get("merged") is not True or pr.get("merge_commit_sha") != scope.software_revision
            or pr.get("base", {}).get("ref") != "develop"
            or pr.get("base", {}).get("repo", {}).get("full_name") != "harishkamathuk/signalforge"
            or not isinstance(merged, str) or not isinstance(created, str)
            or comment.get("updated_at") != created
            or datetime.fromisoformat(created) < datetime.fromisoformat(merged)):
        raise AdapterUnavailable()


def verify_authority(
    config: LocalConfig, *, config_path: Path, decision_url: str,
    now: datetime, running_revision: str,
    get: Callable[[str], dict[str, Any]] = github_get,
) -> LiveAuthority:
    """Authenticate exact owner scope and reviewed merged revision, before original IO."""
    config_raw = _private_control(config_path, 16 * 1024)
    if LocalConfig.model_validate(strict_json(config_raw)) != config:
        raise AdapterUnavailable()
    raw = _private_control(Path(config.scope_file), 64 * 1024)
    scope = ApprovedScope.model_validate(strict_json(raw))
    if (scope.software_revision != running_revision or scope.owner_uid != os.getuid()
            or scope.config_sha256 != hashlib.sha256(config_raw).hexdigest()):
        raise AdapterUnavailable()
    live = LiveAuthority(
        config, config_path, scope, hashlib.sha256(raw).hexdigest(),
        scope_commitment(raw), decision_url, now, get,
    )
    live.refresh(now)
    return live


class AdmissionGuard:
    """One nonrenewable admission budget, checked before and after every IO."""

    def __init__(self, authority: LiveAuthority) -> None:
        self.authority = authority
        now = datetime.now(UTC)
        self.until = min(utc(authority.scope.expires_at), authority.checked_until)
        self.deadline = time.monotonic() + min(
            authority.scope.limits.max_startup_seconds, (self.until - now).total_seconds(),
            authority.seconds_left(),
        )
        self.failed = False
        self.check()

    def seconds_left(self) -> float:
        """Conservative remaining budget without renewal."""
        return min(self.deadline - time.monotonic(),
                   (self.until - datetime.now(UTC)).total_seconds())

    def check(self) -> None:
        """Deny before or after IO when expiry, lease or revocation applies."""
        try:
            if self.failed:
                raise AdapterUnavailable()
            if self.seconds_left() <= 0:
                raise OperationalFailure(Category.ADMISSION_TIMEOUT)
            self.authority._check_local(datetime.now(UTC))
            if self.seconds_left() <= 0:
                raise OperationalFailure(Category.ADMISSION_TIMEOUT)
        except OperationalFailure:
            self.failed = True
            raise
        except Exception:
            self.failed = True
            raise OperationalFailure(Category.AUTHORITY_UNAVAILABLE) from None


def clean_revision(root: Path) -> str:
    """Verify exact clean tracked software without synchronising the checkout."""
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(root), *args], check=True, capture_output=True,
            text=True, timeout=5,
        ).stdout.strip()

    if git("status", "--porcelain", "--untracked-files=all"):
        raise AdapterUnavailable()
    revision = git("rev-parse", "HEAD")
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise AdapterUnavailable()
    return revision

def claim_session(authority: LiveAuthority) -> int:
    """Claim one local session; a nonrestartable grant is consumed before IO.

    The marker is separate control metadata, never a mutation of original
    custody, evidence or the approval record. It survives admission failure.
    """
    authority.refresh(datetime.now(UTC))
    root = Path(authority.config.control_root)
    lock = root / "sf335.session.lock"
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
            raise AdapterUnavailable()
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not authority.scope.allow_manual_same_scope_restart:
            marker = root / ("sf335.consumed-" + authority.scope.approval_slot)
            try:
                used = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            except FileExistsError:
                raise OperationalFailure(Category.ADMISSION_CONSUMED) from None
            try:
                os.fsync(used)
            finally:
                os.close(used)
            parent = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(parent)
            finally:
                os.close(parent)
        return fd
    except BaseException:
        os.close(fd)
        raise
