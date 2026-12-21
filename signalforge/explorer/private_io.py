"""Descriptor-relative, pinned reads under the approved owner-UID T2 model."""

import errno
import hashlib
import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.diagnostics import Category, OperationalFailure


@dataclass(frozen=True)
class PinnedFileRef:
    """Exact private role reference, with independently retained size and digest."""

    relative_path: str
    sha256: str
    size_bytes: int


@dataclass
class ReadBudget:
    """Count each actual read, including repeated reads."""

    remaining_bytes: int
    remaining_reads: int
    max_component_bytes: int

    def debit(self, size: int) -> None:
        """Reject a read before allocation if its budget is inadequate."""
        if type(size) is not int or not 0 < size <= self.max_component_bytes:
            raise AdapterUnavailable()
        if size > self.remaining_bytes or self.remaining_reads <= 0:
            raise OperationalFailure(Category.RESOURCE_EXHAUSTED)
        self.remaining_bytes -= size
        self.remaining_reads -= 1


@dataclass
class TrustedLocalReadMeter:
    """Measure authorised owner-private LOCAL reads without legacy quotas.

    This is not source or scientific authority. Only SF367 representative
    admission may select it; ordinary ReadBudget callers remain unchanged.
    """

    bytes_read: int = 0
    reads: int = 0
    parent_bytes_read: int = 0
    parent_hash_bytes: int = 0
    parent_copy_bytes: int = 0
    verified_snapshot_bytes: int = 0
    completed_structural_bytes: int = 0

    def debit(self, size: int) -> None:
        """One completed bounded metadata or saved-evidence read."""
        if type(size) is not int or size <= 0:
            raise AdapterUnavailable()
        self.bytes_read += size
        self.reads += 1

    def begin_saved(self) -> None:
        """Count one pinned saved-evidence read attempt."""
        self.reads += 1

    def saved_chunk(self, size: int) -> None:
        """Count only bytes consumed from the accepted saved-evidence file."""
        if type(size) is not int or size <= 0:
            raise AdapterUnavailable()
        self.bytes_read += size

    def begin_parent(self) -> None:
        """Count one physical parent open, including failed attempts."""
        self.reads += 1

    def parent_chunk(self, size: int) -> None:
        """Account exact parent bytes actually copied and hashed in one pass."""
        if type(size) is not int or size <= 0:
            raise AdapterUnavailable()
        self.bytes_read += size
        self.parent_bytes_read += size
        self.parent_hash_bytes += size

    def parent_written(self, size: int) -> None:
        """Count only bytes successfully written to the immutable parent snapshot."""
        if type(size) is not int or size <= 0:
            raise AdapterUnavailable()
        self.parent_copy_bytes += size

    def snapshot_verified(self, size: int) -> None:
        """Measure completed immutable-snapshot SHA verification."""
        if type(size) is not int or size <= 0:
            raise AdapterUnavailable()
        self.verified_snapshot_bytes += size

    def structure_completed(self, size: int) -> None:
        """Measure completed timestamp/structural scan, even if projection later fails."""
        if type(size) is not int or size <= 0:
            raise AdapterUnavailable()
        self.completed_structural_bytes += size


class ApprovedReader:
    """Read only pinned resources; exact membership/marker checks are separate.

    Construct only after external authority succeeds. The owner UID is trusted,
    not a hostile-host sandbox. No original mutation, discovery or repair.
    """

    def __init__(
        self, root: Path, refs: tuple[PinnedFileRef, ...],
        budget: ReadBudget | TrustedLocalReadMeter,
        *, accepted_modes: frozenset[int] = frozenset({0o600}),
        membership: dict[str, frozenset[str]] | None = None,
        absent: frozenset[str] = frozenset(),
        check: Callable[[], None] = lambda: None,
    ) -> None:
        if not root.is_absolute() or os.getuid() == 0:
            raise AdapterUnavailable()
        if not accepted_modes or not accepted_modes <= {0o600, 0o644}:
            raise AdapterUnavailable()
        self._root = root
        self._refs = {ref.relative_path: ref for ref in refs}
        if len(self._refs) != len(refs):
            raise AdapterUnavailable()
        self._budget = budget
        self._modes = accepted_modes
        self._membership = dict(membership or {})
        self._absent = absent
        self._check = check

    @staticmethod
    def _parts(path: str) -> list[str]:
        parts = path.split("/")
        if any(p in ("", ".", "..") or "\\" in p for p in parts):
            raise AdapterUnavailable()
        return parts

    def _open_dir(self, parts: list[str]) -> int:
        self._check()
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fd = os.open("/", flags)
        try:
            for part in self._root.parts[1:]:
                self._check()
                if part in (".", ".."):
                    raise AdapterUnavailable()
                child = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = child
                info = os.fstat(fd)
                # Sticky /tmp is permitted as an ancestor, not the private root.
                if info.st_uid not in (0, os.getuid()) or (
                    info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX
                ):
                    raise AdapterUnavailable()
            self._require_private_dir(fd)
            for part in parts:
                self._check()
                child = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = child
                self._require_private_dir(fd)
            return fd
        except BaseException:
            os.close(fd)
            raise

    def check_membership(self, relative_path: str) -> None:
        """List only the exact set directory expressly approved for membership."""
        expected = self._membership.get(relative_path)
        if expected is None:
            raise AdapterUnavailable()
        try:
            fd = self._open_dir(self._parts(relative_path))
            try:
                self._check()
                if frozenset(os.listdir(fd)) != expected:
                    raise AdapterUnavailable()
                self._check()
            finally:
                os.close(fd)
        except OSError:
            raise AdapterUnavailable() from None

    def require_absent(self, relative_path: str) -> None:
        """Reject an active/staging marker, including a dangling symlink."""
        if relative_path not in self._absent:
            raise AdapterUnavailable()
        parts = self._parts(relative_path)
        try:
            fd = self._open_dir(parts[:-1])
            try:
                self._check()
                try:
                    os.stat(parts[-1], dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    self._check()
                    return
                raise AdapterUnavailable()
            finally:
                os.close(fd)
        except OSError:
            raise AdapterUnavailable() from None

    def read(self, relative_path: str) -> bytes:
        """Open one exact pinned file without following aliases."""
        ref = self._refs.get(relative_path)
        if ref is None:
            raise AdapterUnavailable()
        parts = self._parts(relative_path)
        meter = self._budget
        if isinstance(meter, TrustedLocalReadMeter):
            meter.begin_saved()
        else:
            meter.debit(ref.size_bytes)
        try:
            fd = self._open_dir(parts[:-1])
            try:
                self._check()
                file_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                                  dir_fd=fd)
                with os.fdopen(file_fd, "rb") as stream:
                    before = os.fstat(stream.fileno())
                    if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid()
                            or stat.S_IMODE(before.st_mode) not in self._modes
                            or before.st_nlink != 1 or before.st_size != ref.size_bytes):
                        raise AdapterUnavailable()
                    self._check()
                    remaining = ref.size_bytes
                    buffer = bytearray()
                    while remaining:
                        self._check()
                        block = stream.read(min(remaining, 1024**2))
                        if not block:
                            raise AdapterUnavailable()
                        if isinstance(meter, TrustedLocalReadMeter):
                            meter.saved_chunk(len(block))
                        buffer.extend(block)
                        remaining -= len(block)
                    self._check()
                    if stream.read(1):
                        raise AdapterUnavailable()
                    data = bytes(buffer)
                    self._check()
                    after = os.fstat(stream.fileno())
                    if (len(data) != ref.size_bytes or before.st_ino != after.st_ino
                            or before.st_dev != after.st_dev or before.st_size != after.st_size
                            or before.st_mode != after.st_mode or before.st_uid != after.st_uid
                            or before.st_nlink != after.st_nlink
                            or before.st_mtime_ns != after.st_mtime_ns
                            or before.st_ctime_ns != after.st_ctime_ns
                            or hashlib.sha256(data).hexdigest() != ref.sha256):
                        raise AdapterUnavailable()
                    return data
            finally:
                os.close(fd)
        except OSError as exc:
            if (isinstance(meter, TrustedLocalReadMeter)
                    and exc.errno in (errno.ENOMEM, errno.ENOSPC, errno.EDQUOT)):
                raise OperationalFailure(Category.RESOURCE_EXHAUSTED) from None
            raise AdapterUnavailable() from None

    @staticmethod
    def _require_private_dir(fd: int) -> None:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise AdapterUnavailable()
