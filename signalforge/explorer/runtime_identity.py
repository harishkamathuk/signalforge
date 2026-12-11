"""Owner-local build and execution closure pins; not hostile-host attestation."""

import hashlib
import os
import shutil
import stat
import subprocess
import sys
import sysconfig
from collections.abc import Callable
from pathlib import Path

from signalforge.explorer.authority import clean_revision
from signalforge.explorer.contracts import AdapterUnavailable

APP = "apps/backtest-explorer"
MAX_BYTES = 4 * 1024**3
MAX_FILES = 100_000


def require_disjoint(path: Path, excluded: tuple[Path, ...]) -> None:
    """Reject overlap between software trees and original/control roots."""
    if any(path.is_relative_to(p) or p.is_relative_to(path) for p in excluded):
        raise AdapterUnavailable()


def _canonical(path: Path) -> Path:
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise AdapterUnavailable()
    return path


class Fingerprint:
    """Hash actual regular files with bounded reads and no alias traversal."""

    def __init__(self, check: Callable[[], None]) -> None:
        self.hash = hashlib.sha256(b"SF335_RUNTIME_V1\x00")
        self.bytes = 0
        self.files = 0
        self.check = check

    def add(self, label: str, value: str) -> None:
        """Domain-separate each entry and its content digest."""
        for item in (label, value):
            encoded = item.encode("utf-8")
            self.hash.update(len(encoded).to_bytes(8, "big"))
            self.hash.update(encoded)

    def file(self, label: str, path: Path, *, single_link: bool = True) -> None:
        """Reject substituted aliases and unexpected file types."""
        self.check()
        _canonical(path)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            if (not stat.S_ISREG(before.st_mode) or before.st_mode & 0o022
                    or before.st_uid not in (0, os.getuid())
                    or (single_link and before.st_nlink != 1)):
                raise AdapterUnavailable()
            self.files += 1
            self.bytes += before.st_size
            if self.files > MAX_FILES or self.bytes > MAX_BYTES:
                raise AdapterUnavailable()
            digest = hashlib.sha256()
            remaining = before.st_size
            while remaining:
                self.check()
                block = stream.read(min(remaining, 1024**2))
                if not block:
                    raise AdapterUnavailable()
                digest.update(block)
                remaining -= len(block)
            after = os.fstat(stream.fileno())
            if (stream.read(1) or before.st_size != after.st_size
                    or before.st_mtime_ns != after.st_mtime_ns
                    or before.st_ctime_ns != after.st_ctime_ns):
                raise AdapterUnavailable()
        self.add(label, digest.hexdigest())

    def tree(
        self, label: str, root: Path, *, library_root: Path | None = None,
        excluded: tuple[Path, ...] = (),
    ) -> None:
        """Walk software only; explicit library symlinks are pinned, not followed."""
        _canonical(root)
        if not root.is_dir():
            raise AdapterUnavailable()

        def check_dir(path: Path) -> None:
            info = path.stat()
            if info.st_mode & 0o022 or info.st_uid not in (0, os.getuid()):
                raise AdapterUnavailable()

        def onerror(_error: OSError) -> None:
            raise AdapterUnavailable()

        check_dir(root)
        for folder, dirs, names in os.walk(root, followlinks=False, onerror=onerror):
            self.check()
            base = Path(folder)
            for directory in sorted(dirs):
                child = base / directory
                if child.is_symlink():
                    if library_root is None:
                        raise AdapterUnavailable()
                    target = child.resolve(strict=True)
                    require_disjoint(target, excluded)
                    # Only links to another already-walked directory in the
                    # same tree. Never traverse a new dependency root.
                    if not target.is_relative_to(root):
                        raise AdapterUnavailable()
                    self.add(label + "/" + child.relative_to(root).as_posix(),
                             "link:" + os.readlink(child))
                    dirs.remove(directory)
                else:
                    _canonical(child)
                    check_dir(child)
            dirs.sort()
            for name in sorted(names):
                path = base / name
                key = label + "/" + path.relative_to(root).as_posix()
                if path.is_symlink():
                    if library_root is None:
                        raise AdapterUnavailable()
                    target = path.resolve(strict=True)
                    require_disjoint(target, excluded)
                    if not target.is_relative_to(library_root):
                        raise AdapterUnavailable()
                    self.add(key, "link:" + os.readlink(path))
                    self.file(key + ":target", target, single_link=False)
                else:
                    self.file(key, path, single_link=library_root is None)


def fingerprint_runtime(
    root: Path, revision: str, excluded: tuple[Path, ...],
    check: Callable[[], None] = lambda: None,
) -> tuple[str, Path, Path, str]:
    """Bind the actual build, isolated Python closure and canonical Node binary.

    The reviewed checkout and operating system are trusted under T2. This is a
    local byte identity, not a reproducible-build proof or hostile-host sandbox.
    """
    if (not sys.flags.isolated or not sys.dont_write_bytecode
            or sys.prefix == sys.base_prefix or clean_revision(root) != revision):
        raise AdapterUnavailable()
    require_disjoint(root, excluded)
    app = root / APP
    output = _canonical(app / ".output")
    entry = _canonical(output / "server/index.mjs")
    if not entry.is_file():
        raise AdapterUnavailable()
    node_command = shutil.which("node")
    if node_command is None:
        raise AdapterUnavailable()
    node = Path(node_command).resolve(strict=True)
    interpreter = Path(sys.executable).resolve(strict=True)
    stdlib = _canonical(Path(sysconfig.get_path("stdlib")))
    purelib = _canonical(Path(sysconfig.get_path("purelib")))
    platlib = _canonical(Path(sysconfig.get_path("platlib")))
    if not purelib.is_relative_to(Path(sys.prefix)) or not platlib.is_relative_to(Path(sys.prefix)):
        raise AdapterUnavailable()
    # Isolated mode prevents PYTHONPATH/user-site injection. Editable install
    # may add the repository root; any other import root requires new review.
    allowed = {root, stdlib, purelib, platlib, stdlib / "lib-dynload",
               stdlib.parent / f"python{sys.version_info.major}{sys.version_info.minor}.zip"}
    if any(Path(p) not in allowed for p in sys.path):
        raise AdapterUnavailable()
    roots = {root / "signalforge", root / "scripts", stdlib, purelib, platlib}
    zip_path = stdlib.parent / f"python{sys.version_info.major}{sys.version_info.minor}.zip"
    for path in (*roots, output, node, interpreter, zip_path):
        require_disjoint(path, excluded)
    fp = Fingerprint(check)
    fp.add("revision", revision)
    fp.add("python_version", sys.version)
    fp.add("import_path", repr(sys.path))
    fp.add("python_path", str(interpreter))
    fp.add("node_path", str(node))
    fp.file("python", interpreter, single_link=False)
    fp.file("node", node, single_link=False)
    if os.path.lexists(zip_path):
        fp.file("stdlib_zip", zip_path, single_link=False)
    else:
        fp.add("stdlib_zip", "ABSENT")
    for path in sorted(roots):
        library = stdlib.parent if path == stdlib else path if path in (purelib, platlib) else None
        fp.tree(str(path), path, library_root=library, excluded=excluded)
    output_digest = output_fingerprint(output, check)
    fp.add("output", output_digest)
    if clean_revision(root) != revision:
        raise AdapterUnavailable()
    return fp.hash.hexdigest(), node, entry, output_digest


def output_fingerprint(output: Path, check: Callable[[], None] = lambda: None) -> str:
    """Hash exactly the relocatable production tree, without aliases."""
    fp = Fingerprint(check)
    fp.tree("output", output)
    return fp.hash.hexdigest()


def stage_output(
    source: Path, destination: Path, expected: str, check: Callable[[], None],
) -> Path:
    """Stage approved software away from unpinned ancestor node_modules."""
    if os.path.lexists(destination) or output_fingerprint(source, check) != expected:
        raise AdapterUnavailable()
    for parent in destination.parents:
        if os.path.lexists(parent / "node_modules"):
            raise AdapterUnavailable()

    def copy(src: str, dst: str) -> str:
        check()
        return shutil.copy2(src, dst)

    # Preserve a surprise symlink rather than following it; fingerprint then
    # denies it. Same-UID concurrent changes remain outside the T2 threat model.
    shutil.copytree(source, destination, symlinks=True, copy_function=copy)
    if output_fingerprint(destination, check) != expected:
        raise AdapterUnavailable()
    entry = _canonical(destination / "server/index.mjs")
    if not entry.is_file():
        raise AdapterUnavailable()
    return entry


def prepare_runtime(root: Path, revision: str, excluded: tuple[Path, ...]) -> str:
    """Build from the clean checkout into an absent output directory.

    Owner installs frozen frontend dependencies first. This command never
    deletes existing artifacts or reads original sources.
    """
    app = root / APP
    require_disjoint(app, excluded)
    if os.path.lexists(app / ".output") or clean_revision(root) != revision:
        raise AdapterUnavailable()
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ}
    subprocess.run(["npm", "run", "build"], cwd=app, env=env, check=True, timeout=300,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return fingerprint_runtime(root, revision, excluded)[0]
