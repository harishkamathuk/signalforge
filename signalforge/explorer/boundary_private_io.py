"""Conditional SF367 descriptor-observed size reader; original v1 reader unchanged."""

import errno
import fcntl
import hashlib
import mmap
import os
import re
import stat
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.diagnostics import Category, OperationalFailure
from signalforge.explorer.private_io import ApprovedReader, ReadBudget, TrustedLocalReadMeter


@dataclass(frozen=True)
class ObservedSizeRef:
    """Independently pinned raw digest; observed size is NOT historical evidence."""

    relative_path: str
    sha256: str


class ApprovedObservedReader(ApprovedReader):
    """Explicit branch B for exact preauthorised mixed-parent files only."""

    def __init__(
        self, root: Path, refs: tuple[ObservedSizeRef, ...],
        budget: ReadBudget | TrustedLocalReadMeter,
        *, accepted_modes: frozenset[int] = frozenset({0o600}),
        check: Callable[[], None],
    ) -> None:
        super().__init__(root, tuple(), budget, accepted_modes=accepted_modes, check=check)
        self._observed_refs = {ref.relative_path: ref for ref in refs}
        if len(self._observed_refs) != len(refs) or any(
            not isinstance(ref.relative_path, str)
            or not ref.relative_path
            or not isinstance(ref.sha256, str)
            or re.fullmatch(r"[0-9a-f]{64}", ref.sha256) is None
            for ref in refs
        ):
            raise AdapterUnavailable()

    @contextmanager
    def mapped_observed(self, relative_path: str) -> Iterator[tuple[mmap.mmap, int]]:
        """Authenticate into sealed anonymous storage before structural parsing.

        Never map the mutable original: an in-place rewrite could change the
        classified timestamp before economic decoding; truncation can SIGBUS.
        The kernel-sealed memfd is an immutable byte snapshot, not a new source.
        Only the accepted owner-private LOCAL representative uses this route.
        """
        meter = self._budget
        if not isinstance(meter, TrustedLocalReadMeter):
            raise AdapterUnavailable()
        ref = self._observed_refs.get(relative_path)
        if ref is None:
            raise AdapterUnavailable()
        try:
            parts = self._parts(relative_path)
            directory_fd = self._open_dir(parts[:-1])
            try:
                self._check()
                file_fd = os.open(
                    parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                    dir_fd=directory_fd,
                )
                with os.fdopen(file_fd, "rb", buffering=0) as stream:
                    before = os.fstat(stream.fileno())
                    if (not stat.S_ISREG(before.st_mode)
                            or before.st_uid != os.getuid()
                            or stat.S_IMODE(before.st_mode) not in self._modes
                            or before.st_nlink != 1 or before.st_size <= 0):
                        raise AdapterUnavailable()
                    size = before.st_size
                    meter.begin_parent()
                    # Linux-only trusted LOCAL path. Sealing is compulsory:
                    # unsupported kernels fail closed; there is no mutable fallback.
                    snapshot_fd = os.memfd_create(
                        "sf367-private-snapshot",
                        os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING,
                    )
                    with os.fdopen(snapshot_fd, "wb", buffering=0) as snapshot:
                        digest = hashlib.sha256()
                        remaining = size
                        while remaining:
                            self._check()
                            chunk = stream.read(min(remaining, 1024**2))
                            if not chunk:
                                raise AdapterUnavailable()
                            digest.update(chunk)
                            meter.parent_chunk(len(chunk))
                            written = 0
                            while written < len(chunk):
                                self._check()
                                count = os.write(snapshot.fileno(), chunk[written:])
                                if count <= 0:
                                    raise OperationalFailure(Category.RESOURCE_EXHAUSTED)
                                written += count
                                meter.parent_written(count)
                            remaining -= len(chunk)
                        self._check()
                        if stream.read(1):
                            raise AdapterUnavailable()
                        after = os.fstat(stream.fileno())
                        if (before.st_dev != after.st_dev
                                or before.st_ino != after.st_ino
                                or before.st_uid != after.st_uid
                                or before.st_mode != after.st_mode
                                or before.st_nlink != after.st_nlink
                                or before.st_size != after.st_size
                                or before.st_mtime_ns != after.st_mtime_ns
                                or before.st_ctime_ns != after.st_ctime_ns
                                or digest.hexdigest() != ref.sha256):
                            raise AdapterUnavailable()
                        seals = (fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW
                                 | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL)
                        fcntl.fcntl(snapshot.fileno(), fcntl.F_ADD_SEALS, seals)
                        if fcntl.fcntl(snapshot.fileno(), fcntl.F_GET_SEALS) & seals != seals:
                            raise AdapterUnavailable()
                        self._check()
                        with mmap.mmap(
                            snapshot.fileno(),
                            size,
                            flags=mmap.MAP_PRIVATE,
                            prot=mmap.PROT_READ,
                        ) as authenticated:
                            yield authenticated, size
                            self._check()
            finally:
                os.close(directory_fd)
        except OSError as exc:
            if exc.errno in (errno.ENOMEM, errno.ENOSPC, errno.EDQUOT):
                raise OperationalFailure(Category.RESOURCE_EXHAUSTED) from None
            raise AdapterUnavailable() from None

    def read_observed(self, relative_path: str) -> tuple[bytes, int]:
        """Return SHA-authenticated bytes and descriptor-observed resource length."""
        ref = self._observed_refs.get(relative_path)
        if ref is None:
            raise AdapterUnavailable()
        try:
            parts = self._parts(relative_path)
            directory_fd = self._open_dir(parts[:-1])
            try:
                self._check()
                file_fd = os.open(
                    parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                    dir_fd=directory_fd,
                )
                with os.fdopen(file_fd, "rb", buffering=0) as stream:
                    before = os.fstat(stream.fileno())
                    if (not stat.S_ISREG(before.st_mode)
                            or before.st_uid != os.getuid()
                            or stat.S_IMODE(before.st_mode) not in self._modes
                            or before.st_nlink != 1):
                        raise AdapterUnavailable()
                    size = before.st_size
                    # Existing bounded branch-B semantics are unchanged.
                    legacy_budget = self._budget
                    if not isinstance(legacy_budget, ReadBudget):
                        raise AdapterUnavailable()
                    legacy_budget.debit(size)
                    if legacy_budget.remaining_bytes < 1:
                        raise OperationalFailure(Category.RESOURCE_EXHAUSTED)
                    legacy_budget.remaining_bytes -= 1
                    self._check()
                    payload = bytearray()
                    digest = hashlib.sha256()
                    remaining = size
                    while remaining:
                        self._check()
                        chunk = stream.read(min(remaining, 1024**2))
                        if not chunk:
                            raise AdapterUnavailable()
                        digest.update(chunk)
                        payload.extend(chunk)
                        remaining -= len(chunk)
                    if stream.read(1) or digest.hexdigest() != ref.sha256:
                        raise AdapterUnavailable()
                    self._check()
                    after = os.fstat(stream.fileno())
                    if (before.st_dev != after.st_dev
                            or before.st_ino != after.st_ino
                            or before.st_uid != after.st_uid
                            or before.st_mode != after.st_mode
                            or before.st_nlink != after.st_nlink
                            or before.st_size != after.st_size
                            or before.st_mtime_ns != after.st_mtime_ns
                            or before.st_ctime_ns != after.st_ctime_ns):
                        raise AdapterUnavailable()
                    self._check()
                    return bytes(payload), size
            finally:
                os.close(directory_fd)
        except OSError:
            raise AdapterUnavailable() from None
