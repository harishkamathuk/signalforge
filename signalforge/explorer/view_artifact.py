"""Ordinary restartable local viewer; no original reader or research imports."""

import os
import secrets
import shutil
import signal
import subprocess
import threading
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path

from signalforge.explorer.artifact import ArtifactStore, ArtifactViewService
from signalforge.explorer.diagnostics import Stage, StartupDiagnostics
from signalforge.explorer.local_logs import LocalLogs
from signalforge.explorer.server import bind_local_server
from signalforge.explorer.startup import wait_for_frontend


def serve_artifact(store: ArtifactStore, case: str, app: Path, logs: LocalLogs,
                   diagnostics: StartupDiagnostics) -> int:
    """Serve only a registered artifact; stop/restart never reads original evidence."""
    child = server = worker = service = None
    capture_threads: list[threading.Thread] = []
    previous_term = signal.getsignal(signal.SIGTERM)
    def interrupted(signum: int, frame: object) -> None:
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    deadline = time.monotonic() + 30
    def check() -> None:
        logs.check()
        if time.monotonic() >= deadline:
            raise TimeoutError("Viewer startup exceeded 30 seconds")
    try:
        with diagnostics.stage(Stage.BACKEND), logs.operation("BACKEND_FAILED"):
            service = ArtifactViewService(store, case)
            token, instance = secrets.token_hex(32), secrets.token_hex(16)
            logs.hide(token)
            server = bind_local_server(
                service, token,
                lambda route, status: logs.event("HTTP", detail=f"{route} {status}"),
            )
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
        with diagnostics.stage(Stage.FRONTEND), logs.operation("FRONTEND_FAILED"):
            entry = (app / ".output/server/index.mjs").resolve(strict=True)
            node_command = shutil.which("node")
            if node_command is None or not entry.is_file():
                raise FileNotFoundError("Build the Explorer and put Node on PATH")
            node = Path(node_command).resolve(strict=True)
            logs.event("SOFTWARE", detail=f"Node: {node}; entry: {entry}")
            env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ}
            env.update({"HOST": "127.0.0.1", "PORT": "4174", "NODE_ENV": "production",
                        "SF335_BACKEND_ORIGIN": f"http://127.0.0.1:{server.server_port}",
                        "SF335_INTERNAL_TOKEN": token, "SF335_STARTUP_ID": instance})
            child = subprocess.Popen([str(node), "--no-global-search-paths", str(entry)],
                                     cwd=entry.parent, env=env, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     start_new_session=True)
            assert child.stdout is not None and child.stderr is not None
            capture_threads = [logs.capture(child.stdout, "NODE_STDOUT"),
                               logs.capture(child.stderr, "NODE_STDERR")]
            wait_for_frontend(child, token, instance, check,
                              lambda: deadline - time.monotonic(), timeout=20)
        logs.event("READY")
        print("http://127.0.0.1:4174/authentic", flush=True)
        with diagnostics.stage(Stage.SERVING):
            while child.poll() is None:
                logs.check()
                time.sleep(0.2)
            logs.event("CHILD_EXIT", detail=str(child.returncode))
            return 0 if child.returncode == 0 else 1
    except KeyboardInterrupt:
        logs.event("STOP_REQUESTED")
        return 0
    except BaseException as exc:
        # IS artifact/software only: messages/stack traces are useful locally.
        # Never pass this error or retained file contents into hosted inference.
        try:
            logs.event("VIEWER_FAILED", error=exc)
        except Exception:
            pass
        print("SF335_VIEWER_UNAVAILABLE — see owner-private retained logs", flush=True)
        return 1
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        old_int = signal.signal(signal.SIGINT, signal.SIG_IGN)
        def cleanup(operation: str, action: Callable[[], object]) -> None:
            try:
                action()
            except BaseException as exc:
                try:
                    logs.event(operation, error=exc)
                except BaseException:
                    pass
        if child is not None:
            cleanup("CHILD_TERM", lambda: os.killpg(child.pid, signal.SIGTERM))
            cleanup("CHILD_WAIT", lambda: child.wait(timeout=5))
            cleanup("CHILD_KILL_REMAINDER", lambda: os.killpg(child.pid, signal.SIGKILL))
            cleanup("CHILD_REAP", lambda: child.wait(timeout=5))
        if service is not None:
            cleanup("SERVICE_CLOSE", service.close)
        if server is not None:
            if worker is not None and worker.is_alive():
                cleanup("SERVER_SHUTDOWN", server.shutdown)
                cleanup("SERVER_JOIN", lambda: worker.join(timeout=5))
            cleanup("SERVER_CLOSE", server.server_close)
        for capture in capture_threads:
            cleanup("LOG_DRAIN", partial(capture.join, timeout=5))
            if capture.is_alive():
                logs.failed.set()
        cleanup("RESTORE_TERM", lambda: signal.signal(signal.SIGTERM, previous_term))
        cleanup("RESTORE_INT", lambda: signal.signal(signal.SIGINT, old_int))
