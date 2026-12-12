"""Durable owner-local logs retained beyond software staging and process exit."""

import json
import os
import re
import secrets
import threading
import time
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO

from pydantic import ValidationError

from signalforge.explorer.artifact import private_dir, sync_dir, write_new


class LocalLogs:
    """Keep useful logs, redact credentials and quarantine mixed evidence errors.

    No automatic deletion or upload. Disk/size failure is latched so the caller
    stops instead of pretending logs were retained. No locals or environment
    dumps. Unknown mixed-container exception strings/chains are never recorded.
    """

    def __init__(self, root: Path, *, secrets_to_hide: tuple[str, ...] = (),
                 maximum_bytes: int = 32 * 1024**2) -> None:
        private_dir(root)
        self.directory = root / ("session-" + secrets.token_hex(8))
        self.directory.mkdir(mode=0o700)
        self._secrets = list(secrets_to_hide)
        # Use values only for redaction, never enumerate/dump the environment.
        for key, value in os.environ.items():
            if (re.search(r"(?i)token|secret|password|credential|api.?key|access.?key", key)
                    and value):
                self._secrets.append(value)
        self._maximum = maximum_bytes
        self._written = 0
        self._lock = threading.Lock()
        self.failed = threading.Event()
        self.fd = os.open(self.directory / "operations.jsonl",
                          os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        write_new(self.directory / "retention.txt", b"Owner-private. No automatic deletion.\n")
        sync_dir(self.directory)
        sync_dir(root)

    def hide(self, value: str) -> None:
        """Register a runtime transport secret before a child can emit it."""
        with self._lock:
            self._secrets.append(value)

    def _redact(self, value: str) -> str:
        for secret in self._secrets:
            if secret:
                value = value.replace(secret, "[REDACTED]")
        value = re.sub(r"(?im)((?:authorization|cookie|set-cookie)\s*:)[^\r\n]*",
                       r"\1 [REDACTED]", value)
        value = re.sub(r"(?i)bearer\s+[^\s,;\"']+", "Bearer [REDACTED]", value)
        value = re.sub(r"(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]+", "[REDACTED]", value)
        return re.sub(
            r"(?i)((?:[\"']?[\w.-]*(?:token|secret|password|authorization|cookie|"
            r"api[_-]?key|access[_-]?key)[\w.-]*[\"']?)\s*[:=]\s*)"
            r"(?:\"[^\"]*\"|'[^']*'|[^\s,;}]+)", r"\1[REDACTED]", value,
        )

    def event(self, operation: str, *, detail: str = "", error: BaseException | None = None,
              mixed: bool = False) -> None:
        """Retain software detail or frames-only mixed failure, never exception locals."""
        with self._lock:
            try:
                row: dict[str, object] = {"operation": operation,
                                          "monotonic_seconds": time.monotonic()}
                if error is not None:
                    if mixed or isinstance(error, (ValidationError, json.JSONDecodeError)):
                        # Format frame locations only: source lines, messages,
                        # exception chains and decoder input can contain OOS data.
                        frames: list[dict[str, object]] = []
                        current: BaseException | None = error
                        seen: set[int] = set()
                        while current is not None and id(current) not in seen and len(seen) < 32:
                            seen.add(id(current))
                            frames.extend({"file": f.filename, "line": f.lineno,
                                           "function": f.name}
                                          for f in traceback.extract_tb(current.__traceback__))
                            current = current.__cause__ or current.__context__
                        row["frames"] = frames
                        row["detail"] = "MIXED_EVIDENCE_EXCEPTION_WITHHELD"
                    else:
                        row["detail"] = self._redact("".join(traceback.format_exception(
                            type(error), error, error.__traceback__, chain=False,
                        )))
                else:
                    row["detail"] = self._redact(detail)
                data = (json.dumps(row, separators=(",", ":")) + "\n").encode()
                if self._written + len(data) > self._maximum:
                    raise OSError("Local diagnostic budget exhausted")
                self._written += len(data)
                while data:
                    written = os.write(self.fd, data)
                    if written <= 0:
                        raise OSError("Diagnostic storage unavailable")
                    data = data[written:]
                os.fsync(self.fd)
            except Exception:
                self.failed.set()
                raise

    @contextmanager
    def operation(self, component: str) -> Iterator[None]:
        """Retain original software error before a coarse stage wrapper replaces it."""
        try:
            yield
        except BaseException as exc:
            try:
                self.event(component, error=exc)
            except BaseException:
                pass
            raise

    def capture(self, stream: IO[bytes], component: str) -> threading.Thread:
        """Drain and preserve redacted child output without inherited terminal logs."""
        def drain() -> None:
            reason = "READ_FAILURE"
            try:
                while line := stream.readline(64 * 1024):
                    if len(line) == 64 * 1024 and not line.endswith(b"\n"):
                        # Never split an unknown secret across redaction chunks.
                        reason = "OVERSIZE_LINE"
                        raise OSError("Oversize child log line; stopping child")
                    self.event(component, detail=line.decode("utf-8", errors="replace"))
            except Exception:
                try:
                    self.event("CAPTURE_STOPPED", detail=component + ":" + reason)
                except Exception:
                    pass
                self.failed.set()
            finally:
                stream.close()
        worker = threading.Thread(target=drain, daemon=True)
        worker.start()
        return worker

    def check(self) -> None:
        """Stop on logging failure rather than continue unobserved."""
        if self.failed.is_set():
            raise OSError("Local diagnostics unavailable; process stopped")

    def close(self) -> None:
        """Keep all files; close only the current descriptor."""
        os.close(self.fd)
