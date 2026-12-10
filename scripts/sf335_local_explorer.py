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
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from signalforge.explorer.authority import (  # noqa: E402
    AdmissionGuard,
    claim_session,
    clean_revision,
    load_config,
    scope_commitment,
    verify_authority,
)
from signalforge.explorer.contracts import AdapterUnavailable  # noqa: E402
from signalforge.explorer.runtime_identity import (  # noqa: E402
    fingerprint_runtime,
    output_fingerprint,
    prepare_runtime,
    require_disjoint,
    stage_output,
)
from signalforge.explorer.saved_evidence import check_anchors  # noqa: E402
from signalforge.explorer.server import bind_local_server  # noqa: E402
from signalforge.explorer.service import build_approved_view  # noqa: E402


def _timeout(signum: int, frame: object) -> None:
    raise AdapterUnavailable()


def main(argv: list[str] | None = None) -> int:
    """Run one authorised local session; no automatic retry, sync or install."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--decision-url")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--validate-config", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--prepare-runtime", action="store_true")
    mode.add_argument("--commit-scope", action="store_true")
    args = parser.parse_args(argv)
    service = server = worker = child = None
    session = None
    staging = None
    try:
        config = load_config(args.config)
        excluded = (Path(config.control_root), Path(config.custody_root),
                    Path(config.candle_source_root))
        require_disjoint(ROOT, excluded)
        revision = clean_revision(ROOT)
        if args.prepare_runtime:
            print(prepare_runtime(ROOT, revision, excluded))
            return 0
        if args.commit_scope:
            from signalforge.explorer.authority import _private_control
            from signalforge.explorer.scope import ApprovedScope, strict_json

            raw = _private_control(Path(config.scope_file), 64 * 1024)
            ApprovedScope.model_validate(strict_json(raw))
            print(scope_commitment(raw))
            return 0
        if not args.decision_url:
            raise AdapterUnavailable()
        authority = verify_authority(
            config, config_path=args.config, decision_url=args.decision_url,
            now=datetime.now(UTC), running_revision=revision,
        )
        check_anchors(authority.scope)
        guard = AdmissionGuard(authority)
        identity, node, entry, output_digest = fingerprint_runtime(
            ROOT, revision, excluded, guard.check,
        )
        if identity != authority.scope.runtime_sha256:
            raise AdapterUnavailable()
        guard.check()
        if args.validate_config:
            print("SF335_CONTROL_VALID")
            return 0
        # Verify the actual isolated runtime before any original IO. A fresh
        # private software-only staging tree prevents unpinned Node fallback.
        staging = TemporaryDirectory(prefix="sf335-runtime-", dir=config.control_root)
        staged = Path(staging.name) / "output"
        launch_entry = stage_output(entry.parents[1], staged, output_digest, guard.check)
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
        signal.setitimer(signal.ITIMER_REAL, max(0.001, guard.seconds_left()))
        try:
            service = build_approved_view(authority, guard)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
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
        # Check again immediately before using the approved launch target.
        guard.check()
        if (fingerprint_runtime(ROOT, revision, excluded, guard.check)
                != (identity, node, entry, output_digest)
                or output_fingerprint(staged, guard.check) != output_digest):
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
            [str(node), "--no-global-search-paths", str(launch_entry)],
            cwd=launch_entry.parent, env=env,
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
        if staging is not None:
            staging.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
