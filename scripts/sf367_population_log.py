"""Owner-local, synchronous population progress and sanitised diagnostics."""

import json
import os
import re
import resource
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path


def safe_token(value):
    return (
        value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.<>-]{1,100}", value)
        else "REDACTED"
    )


def safe_errors(exc):
    result, seen = [], set()
    while exc is not None and id(exc) not in seen and len(result) < 8:
        seen.add(id(exc))
        frames = []
        tb = exc.__traceback__
        while tb is not None:
            code = tb.tb_frame.f_code
            frames.append({
                "module": safe_token(tb.tb_frame.f_globals.get("__name__")),
                "function": safe_token(code.co_name),
                "line": tb.tb_lineno,
            })
            tb = tb.tb_next
        result.append({"type": safe_token(type(exc).__name__), "frames": frames})
        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    return result


class RunLog:
    def __init__(self, mode, revision, root=None, interval=30):
        self.mode, self.interval = mode, interval
        self.start = time.monotonic()
        self.run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:12]
        self.root = root or Path.home() / ".local/state/signalforge/sf367"
        self.phase = "INITIALISE"
        self.last_heartbeat = self.start
        self.checks = 0
        self.counters = {}
        for directory in (self.root, self.root / "logs", self.root / "runs"):
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            st = directory.lstat()
            if (directory.is_symlink() or not directory.is_dir()
                    or st.st_uid != os.getuid() or st.st_mode & 0o077):
                raise PermissionError("unsafe diagnostic directory")
        self.path = self.root / "logs" / f"{self.run_id}.log"
        self.summary = self.root / "runs" / f"{self.run_id}.json"
        self.file = os.fdopen(
            os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "w"
        )
        self.emit("RUN_STARTED", revision=revision, mode=mode)

    def emit(self, event, **fields):
        row = dict(time=datetime.now(UTC).isoformat(), run_id=self.run_id,
                   event=event, phase=self.phase,
                   elapsed_s=round(time.monotonic() - self.start, 2), **fields)
        line = json.dumps(row, ensure_ascii=True)
        self.file.write(line + "\n")
        self.file.flush()
        print(line, flush=True)
        return row

    def stage(self, phase):
        self.phase = safe_token(phase)
        self.emit("CHECKPOINT")
        self.heartbeat()

    def progress(self, stage, done, total):
        stage = safe_token(stage)
        previous = self.counters.get(stage)
        if (stage == "REDACTED" or type(done) is not int or type(total) is not int
                or not 0 <= done <= total
                or (previous is None and done != 0)
                or (previous is not None and (done < previous[0] or total != previous[1]))):
            raise ValueError("invalid progress")
        self.counters[stage] = (done, total)
        self.emit("PROGRESS", stage=stage, completed=done, total=total)
        self.heartbeat()

    def gate_passed(self):
        self.checks += 1
        if self.checks == 1 or self.checks % 100 == 0:
            self.emit("GATE_PASSED", gate_checks=self.checks)
        self.heartbeat()

    def heartbeat(self):
        now = time.monotonic()
        if now - self.last_heartbeat >= self.interval:
            self.emit("HEARTBEAT", gate_checks=self.checks)
            self.last_heartbeat = now

    def finish(self, status, code, exc=None):
        usage = resource.getrusage(resource.RUSAGE_SELF)
        fields = dict(
            status=status, exit_code=code, mode=self.mode, gate_checks=self.checks,
            user_cpu_s=round(usage.ru_utime, 2), system_cpu_s=round(usage.ru_stime, 2),
            peak_rss_kib=usage.ru_maxrss, runtime_acceptance="NOT_VERIFIED",
            recovery="INSPECT_LOCAL_NO_AUTOMATIC_RETRY" if code else "FOLLOW_MODE_ACCEPTANCE",
            progress=self.counters,
        )
        if exc is not None:
            fields["errors"] = safe_errors(exc)
        try:
            row = self.emit("RUN_TERMINAL", **fields)
            os.fsync(self.file.fileno())
            with os.fdopen(os.open(
                self.summary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
            ), "w") as f:
                json.dump(row, f, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
        finally:
            self.file.close()
