"""Descriptor-relative, pinned reads for explicitly approved local resources."""

import hashlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from signalforge.explorer.contracts import AdapterUnavailable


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
        """Reject a read before allocating bytes if its budget is inadequate."""
        if (type(size) is not int or not 0 < size <= self.max_component_bytes
                or size > self.remaining_bytes or self.remaining_reads <= 0):
            raise AdapterUnavailable()
        self.remaining_bytes -= size
        self.remaining_reads -= 1


class ApprovedReader:
    """Read only exact pinned files under a trusted owner-private root.

    Construction and reads must occur only after external authority succeeds.
    The owner UID remains trusted; this is not a hostile-host sandbox.
    """

    def __init__(
        self, root: Path, refs: tuple[PinnedFileRef, ...], budget: ReadBudget,
    ) -> None:
        if not root.is_absolute() or os.getuid() == 0:
            raise AdapterUnavailable()
        self._root = root
        self._refs = {ref.relative_path: ref for ref in refs}
        if len(self._refs) != len(refs):
            raise AdapterUnavailable()
        self._budget = budget

    def read(self, relative_path: str) -> bytes:
        """Open a pinned file without following aliases or returning partial data."""
        ref = self._refs.get(relative_path)
        parts = relative_path.split("/")
        if ref is None or any(p in ("", ".", "..") or "\\" in p for p in parts):
            raise AdapterUnavailable()
        self._budget.debit(ref.size_bytes)
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fd = os.open("/", flags)
        try:
            for part in self._root.parts[1:]:
                if part in (".", ".."):
                    raise AdapterUnavailable()
                child = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = child
                info = os.fstat(fd)
                # Sticky /tmp is allowed as an ancestor, not as the private root.
                if info.st_uid not in (0, os.getuid()) or (
                    info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX
                ):
                    raise AdapterUnavailable()
            self._require_private_dir(fd)
            for part in parts[:-1]:
                child = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = child
                self._require_private_dir(fd)
            file_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                              dir_fd=fd)
            with os.fdopen(file_fd, "rb") as stream:
                before = os.fstat(stream.fileno())
                if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid()
                        or stat.S_IMODE(before.st_mode) != 0o600 or before.st_nlink != 1
                        or before.st_size != ref.size_bytes):
                    raise AdapterUnavailable()
                data = stream.read(ref.size_bytes + 1)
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
        except OSError:
            raise AdapterUnavailable() from None
        finally:
            os.close(fd)

    @staticmethod
    def _require_private_dir(fd: int) -> None:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise AdapterUnavailable()
