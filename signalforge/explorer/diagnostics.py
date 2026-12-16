"""Owner-private operational telemetry; never serialize evidence or exceptions."""

import json
import os
import resource
import stat
import time
from collections.abc import Iterator
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path
from typing import TextIO

from signalforge.explorer.contracts import AdapterUnavailable


class Stage(StrEnum):
    """Fixed vocabulary, independent of any selected source or decision."""

    CONFIGURATION = "CONFIGURATION"
    AUTHORITY = "AUTHORITY"
    SOFTWARE = "SOFTWARE"
    STAGING = "STAGING"
    CLAIM = "CLAIM"
    RESOURCES = "RESOURCES"
    EVIDENCE = "EVIDENCE"
    CANDLES = "CANDLES"
    PROJECTION = "PROJECTION"
    BACKEND = "BACKEND"
    FINAL_SOFTWARE = "FINAL_SOFTWARE"
    FRONTEND = "FRONTEND"
    SERVING = "SERVING"


class Category(StrEnum):
    """Safe operational families, not assertions about scientific validity."""

    AUTHORITY_UNAVAILABLE = "AUTHORITY_UNAVAILABLE"
    CONFIGURATION_RUNTIME = "CONFIGURATION_RUNTIME"
    ADMISSION_CONSUMED = "ADMISSION_CONSUMED"
    SESSION_UNAVAILABLE = "SESSION_UNAVAILABLE"
    ADMISSION_TIMEOUT = "ADMISSION_TIMEOUT"
    RESOURCE_EXHAUSTED = "RESOURCE_EXHAUSTED"
    EVIDENCE_VALIDATION = "EVIDENCE_VALIDATION"
    CANDLE_CONTEXT = "CANDLE_CONTEXT"
    PROJECTION_UNAVAILABLE = "PROJECTION_UNAVAILABLE"
    BACKEND_STARTUP = "BACKEND_STARTUP"
    FRONTEND_STARTUP = "FRONTEND_STARTUP"
    FRONTEND_EXIT = "FRONTEND_EXIT"
    INTERRUPTED = "INTERRUPTED"
    DIAGNOSTICS_UNAVAILABLE = "DIAGNOSTICS_UNAVAILABLE"


class OperationalFailure(AdapterUnavailable):
    """Typed internal reason; external evidence interfaces remain generic."""

    def __init__(self, category: Category) -> None:
        super().__init__()
        self.category = category


class AdmissionAbort(BaseException):
    """Signal-only cancellation that scientific ValueError handlers cannot swallow.

    Converted to a safe OperationalFailure at the stage/launcher boundary.
    Never use this for ordinary evidence validation or as a retry mechanism.
    """

    def __init__(self, category: Category) -> None:
        self.category = category


DEFAULT_CATEGORY = {
    Stage.CONFIGURATION: Category.CONFIGURATION_RUNTIME,
    Stage.AUTHORITY: Category.AUTHORITY_UNAVAILABLE,
    Stage.SOFTWARE: Category.CONFIGURATION_RUNTIME,
    Stage.STAGING: Category.CONFIGURATION_RUNTIME,
    Stage.CLAIM: Category.SESSION_UNAVAILABLE,
    Stage.RESOURCES: Category.RESOURCE_EXHAUSTED,
    Stage.EVIDENCE: Category.EVIDENCE_VALIDATION,
    Stage.CANDLES: Category.CANDLE_CONTEXT,
    Stage.PROJECTION: Category.PROJECTION_UNAVAILABLE,
    Stage.BACKEND: Category.BACKEND_STARTUP,
    Stage.FINAL_SOFTWARE: Category.CONFIGURATION_RUNTIME,
    Stage.FRONTEND: Category.FRONTEND_STARTUP,
    Stage.SERVING: Category.FRONTEND_EXIT,
}


class StartupDiagnostics:
    """Append fixed-schema metrics to an exclusive private file, stage by stage.

    Console output contains only fixed labels. Timing, CPU, peak RSS and budget
    counters are source-dependent and MUST remain owner-local. No raw child
    output, exception repr, source names, timestamps, IDs or payloads are stored.
    fsync preserves completed records on ordinary crashes; SIGKILL/power loss
    cannot promise a terminal reason. An unfinished START is not a timeout.
    """

    def __init__(self, console: TextIO) -> None:
        self.console = console
        self.fd: int | None = None
        self.last = Stage.CONFIGURATION
        self.sequence = 0
        self.overhead_seconds = 0.0

    def open(self, root: Path) -> None:
        """Create a fresh diagnostic, never overwrite or follow an existing file."""
        import secrets

        try:
            if root.resolve(strict=True) != root:
                raise OSError()
            info = root.stat()
            if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
                raise OSError()
            path = root / ("sf335-diagnostic-" + secrets.token_hex(8) + ".jsonl")
            self.fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                              0o600)
            # Persist the new directory entry before original admission begins.
            parent = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(parent)
            finally:
                os.close(parent)
        except OSError:
            raise OperationalFailure(Category.DIAGNOSTICS_UNAVAILABLE) from None

    def record(self, status: str, stage: Stage, *, category: Category | None = None,
               wall: float = 0, cpu: float = 0, debited_bytes: int = 0,
               debited_reads: int = 0, child_exit: int | None = None) -> None:
        """Write allowlisted primitives only; callers cannot attach arbitrary text."""
        started = time.monotonic()
        self.sequence += 1
        row = {"schema": "sf335-local-diagnostic-v1", "sequence": self.sequence,
               "stage": stage.value, "status": status,
               "wall_seconds": round(wall, 6), "python_cpu_seconds": round(cpu, 6),
               "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
               "debited_bytes": debited_bytes, "debited_reads": debited_reads,
               "diagnostic_io_seconds": round(self.overhead_seconds, 6)}
        if category is not None:
            row["category"] = category.value
        if child_exit is not None:
            row["child_exit"] = child_exit
        try:
            if self.fd is not None:
                data = (json.dumps(row, separators=(",", ":")) + "\n").encode()
                while data:
                    written = os.write(self.fd, data)
                    if written <= 0:
                        raise OSError()
                    data = data[written:]
                os.fsync(self.fd)
            print("SF335", stage.value, status,
                  *([category.value] if category else []), file=self.console, flush=True)
        except (OSError, ValueError):
            raise OperationalFailure(Category.DIAGNOSTICS_UNAVAILABLE) from None
        finally:
            self.overhead_seconds += time.monotonic() - started

    @contextmanager
    def stage(self, stage: Stage) -> Iterator[None]:
        """Record start, completion or coarse failure, retaining prior stages."""
        self.last = stage
        wall, cpu = time.monotonic(), time.process_time()
        self.record("START", stage)
        try:
            yield
        except BaseException as exc:
            category = (exc.category if isinstance(exc, (OperationalFailure, AdmissionAbort)) else
                        Category.RESOURCE_EXHAUSTED if isinstance(exc, MemoryError) else
                        Category.INTERRUPTED if isinstance(exc, KeyboardInterrupt) else
                        DEFAULT_CATEGORY[stage])
            try:
                self.record("FAILED", stage, category=category,
                            wall=time.monotonic() - wall, cpu=time.process_time() - cpu)
            except Exception:
                pass  # Preserve the primary denial; previous START remains durable.
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            raise OperationalFailure(category) from None
        else:
            self.record("COMPLETE", stage, wall=time.monotonic() - wall,
                        cpu=time.process_time() - cpu)

    def close(self) -> None:
        """Close telemetry without masking a primary admission failure."""
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
