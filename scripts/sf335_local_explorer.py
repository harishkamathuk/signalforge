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
from signalforge.explorer.diagnostics import (  # noqa: E402
    DEFAULT_CATEGORY,
    AdmissionAbort,
    Category,
    OperationalFailure,
    Stage,
    StartupDiagnostics,
)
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
from signalforge.explorer.startup import wait_for_frontend  # noqa: E402


def _timeout(signum: int, frame: object) -> None:
    raise AdmissionAbort(
        Category.RESOURCE_EXHAUSTED if signum == signal.SIGXCPU else Category.ADMISSION_TIMEOUT,
    )


def _interrupt(signum: int, frame: object) -> None:
    raise KeyboardInterrupt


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
    session = staging = None
    diagnostics = StartupDiagnostics(sys.stderr)
    old_term = signal.signal(signal.SIGTERM, _interrupt)
    try:
        with diagnostics.stage(Stage.CONFIGURATION):
            config = load_config(args.config)
            diagnostics.open(Path(config.control_root))
            excluded = (Path(config.control_root), Path(config.custody_root),
                        Path(config.candle_source_root))
            require_disjoint(ROOT, excluded)
            revision = clean_revision(ROOT)
        if args.prepare_runtime:
            with diagnostics.stage(Stage.SOFTWARE):
                print(prepare_runtime(ROOT, revision, excluded))
            return 0
        if args.commit_scope:
            from signalforge.explorer.authority import _private_control
            from signalforge.explorer.scope import ApprovedScope, strict_json

            with diagnostics.stage(Stage.CONFIGURATION):
                raw = _private_control(Path(config.scope_file), 64 * 1024)
                ApprovedScope.model_validate(strict_json(raw))
                print(scope_commitment(raw))
            return 0
        with diagnostics.stage(Stage.AUTHORITY):
            if not args.decision_url:
                raise AdapterUnavailable()
            authority = verify_authority(
                config, config_path=args.config, decision_url=args.decision_url,
                now=datetime.now(UTC), running_revision=revision,
            )
            check_anchors(authority.scope)
            guard = AdmissionGuard(authority)
        with diagnostics.stage(Stage.SOFTWARE):
            identity, node, entry, output_digest = fingerprint_runtime(
                ROOT, revision, excluded, guard.check,
            )
            if identity != authority.scope.runtime_sha256:
                raise AdapterUnavailable()
            guard.check()
        if args.validate_config:
            print("SF335_CONTROL_VALID")
            return 0
        with diagnostics.stage(Stage.STAGING):
            staging = TemporaryDirectory(prefix="sf335-runtime-", dir=config.control_root)
            staged = Path(staging.name) / "output"
            launch_entry = stage_output(entry.parents[1], staged, output_digest, guard.check)
        with diagnostics.stage(Stage.CLAIM):
            session = claim_session(authority)
        original_memory = resource.getrlimit(resource.RLIMIT_AS)
        original_cpu = resource.getrlimit(resource.RLIMIT_CPU)
        old_alarm = signal.getsignal(signal.SIGALRM)
        old_cpu = signal.getsignal(signal.SIGXCPU)
        try:
            with diagnostics.stage(Stage.RESOURCES):
                limits = authority.scope.limits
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
            # Nested service stages distinguish evidence, candles and projection.
            # Typed operational failures survive the generic evidence boundary.
            diagnostics.last = Stage.EVIDENCE
            service = build_approved_view(authority, guard, diagnostics=diagnostics)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            resource.setrlimit(resource.RLIMIT_AS, original_memory)
            resource.setrlimit(resource.RLIMIT_CPU, original_cpu)
            signal.signal(signal.SIGALRM, old_alarm)
            signal.signal(signal.SIGXCPU, old_cpu)
        if args.check:
            print("SF335_ADMISSION_COMPLETE")
            return 0
        token, instance = secrets.token_hex(32), secrets.token_hex(16)
        with diagnostics.stage(Stage.BACKEND):
            server = bind_local_server(service, token)
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
        with diagnostics.stage(Stage.FINAL_SOFTWARE):
            guard.check()
            if (fingerprint_runtime(ROOT, revision, excluded, guard.check)
                    != (identity, node, entry, output_digest)
                    or output_fingerprint(staged, guard.check) != output_digest):
                raise AdapterUnavailable()
        with diagnostics.stage(Stage.FRONTEND):
            env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG") if k in os.environ}
            env.update({
                "HOST": "127.0.0.1", "PORT": "4174", "NODE_ENV": "production",
                "SF335_BACKEND_ORIGIN": f"http://127.0.0.1:{server.server_port}",
                "SF335_INTERNAL_TOKEN": token, "SF335_STARTUP_ID": instance,
            })
            # Raw child stderr can contain protected request/response data. Keep
            # it suppressed; exit status, stage and readiness are sufficient.
            child = subprocess.Popen(
                [str(node), "--no-global-search-paths", str(launch_entry)],
                cwd=launch_entry.parent, env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            wait_for_frontend(child, token, instance, guard.check, guard.seconds_left)
        print("http://127.0.0.1:4174/authentic", flush=True)
        with diagnostics.stage(Stage.SERVING):
            code = child.wait()
            diagnostics.record("CHILD_EXIT", Stage.SERVING, child_exit=code)
            if code:
                raise OperationalFailure(Category.FRONTEND_EXIT)
        return 0
    except KeyboardInterrupt:
        print("SF335_EVIDENCE_UNAVAILABLE INTERRUPTED", file=sys.stderr, flush=True)
        return 130
    except (Exception, AdmissionAbort) as exc:
        category = (exc.category if isinstance(exc, (OperationalFailure, AdmissionAbort)) else
                    Category.RESOURCE_EXHAUSTED if isinstance(exc, MemoryError) else
                    DEFAULT_CATEGORY[diagnostics.last])
        # Never interpolate exception messages, paths or private identifiers.
        try:
            diagnostics.record("STOPPED", diagnostics.last, category=category)
        except Exception:
            pass
        print("SF335_EVIDENCE_UNAVAILABLE", category.value, file=sys.stderr, flush=True)
        return 1
    finally:
        # Finish cleanup after the first interrupt; do not leave a child because
        # a second Ctrl+C/TERM interrupted teardown.
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        old_int = signal.signal(signal.SIGINT, signal.SIG_IGN)
        if child is not None:
            try:
                code = child.poll()
                if code is not None:
                    diagnostics.record("CHILD_EXIT", diagnostics.last, child_exit=code)
            except Exception:
                pass
        # Each cleanup is attempted independently. No raw cleanup traceback may
        # disclose paths or mask the primary failure, even under resource denial.
        if child is not None:
            try:
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=5)
                finally:
                    # Also stop descendants after an early parent exit.
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
            except (OSError, subprocess.TimeoutExpired):
                pass
            try:
                child.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                pass
        actions = []
        if service is not None:
            actions.append(service.close)
        if server is not None:
            if worker is not None and worker.is_alive():
                actions.append(server.shutdown)
                actions.append(lambda: worker.join(timeout=5))
            actions.append(server.server_close)
        if session is not None:
            actions.append(lambda: os.close(session))
        if staging is not None:
            actions.append(staging.cleanup)
        for action in actions:
            try:
                action()
            except Exception:
                # No relaxation or retry; cleanup failure is owner-local status.
                print("SF335 CLEANUP INCOMPLETE", file=sys.stderr, flush=True)
        diagnostics.close()
        signal.signal(signal.SIGTERM, old_term)
        signal.signal(signal.SIGINT, old_int)


if __name__ == "__main__":
    raise SystemExit(main())
