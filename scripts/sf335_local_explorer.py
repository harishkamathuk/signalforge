"""Owner-local launcher; no original access without a new exact SF-335 grant."""

import argparse
import os
import resource
import secrets
import signal
import subprocess
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from signalforge.explorer.authority import (  # noqa: E402
    claim_session,
    clean_revision,
    load_config,
    verify_authority,
)
from signalforge.explorer.contracts import AdapterUnavailable  # noqa: E402
from signalforge.explorer.saved_evidence import check_anchors  # noqa: E402
from signalforge.explorer.server import bind_local_server  # noqa: E402
from signalforge.explorer.service import build_approved_view  # noqa: E402


def _timeout(signum: int, frame: object) -> None:
    raise AdapterUnavailable()


def main(argv: list[str] | None = None) -> int:
    """Run one authorised local session; no automatic retry, sync or install."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--validate-config", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    service = server = worker = child = None
    session = None
    try:
        config = load_config(args.config)
        authority = verify_authority(
            config, config_path=args.config, now=datetime.now(UTC),
            running_revision=clean_revision(ROOT),
        )
        check_anchors(authority.scope)
        if args.validate_config:
            print("SF335_CONTROL_VALID")
            return 0
        session = claim_session(authority)
        limits = authority.scope.limits
        # Bound original admission in the dedicated launcher process. Disable
        # core files before handling protected bytes; never escalate limits.
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        original_memory = resource.getrlimit(resource.RLIMIT_AS)
        soft, hard = original_memory
        memory = limits.max_decoded_memory_bytes
        if soft != resource.RLIM_INFINITY:
            memory = min(memory, soft)
        resource.setrlimit(resource.RLIMIT_AS, (memory, hard))
        original_cpu = resource.getrlimit(resource.RLIMIT_CPU)
        soft, hard = original_cpu
        cpu = limits.max_cpu_seconds
        if soft != resource.RLIM_INFINITY:
            cpu = min(cpu, soft)
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, hard))
        signal.signal(signal.SIGXCPU, _timeout)
        signal.signal(signal.SIGALRM, _timeout)
        signal.alarm(limits.max_startup_seconds)
        try:
            service = build_approved_view(authority)
        finally:
            signal.alarm(0)
            # The bounded admission is over; Node must not inherit the Python
            # admission-only virtual address space and CPU limits.
            resource.setrlimit(resource.RLIMIT_AS, original_memory)
            resource.setrlimit(resource.RLIMIT_CPU, original_cpu)
        if args.check:
            print("SF335_ADMISSION_COMPLETE")
            return 0
        token = secrets.token_hex(32)
        server = bind_local_server(service, token)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        entry = ROOT / "apps/backtest-explorer/.output/server/index.mjs"
        if not entry.is_file():
            raise AdapterUnavailable()
        # Only pass runtime essentials, never the owner's GitHub credentials or
        # protected config path. SSR receives the private transport token only.
        env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ}
        env.update({
            "HOST": "127.0.0.1", "PORT": "4174", "NODE_ENV": "production",
            "SF335_BACKEND_ORIGIN": f"http://127.0.0.1:{server.server_port}",
            "SF335_INTERNAL_TOKEN": token,
        })
        child = subprocess.Popen(
            ["node", str(entry)], cwd=entry.parent, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        print("http://127.0.0.1:4174/authentic", flush=True)
        return 0 if child.wait() == 0 else 1
    except KeyboardInterrupt:
        return 0
    except Exception:
        print("SF335_EVIDENCE_UNAVAILABLE", file=sys.stderr)
        return 1
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        if service is not None:
            service.close()
        if server is not None:
            if worker is not None:
                server.shutdown()
                worker.join(timeout=5)
            server.server_close()
        if session is not None:
            os.close(session)


if __name__ == "__main__":
    raise SystemExit(main())
