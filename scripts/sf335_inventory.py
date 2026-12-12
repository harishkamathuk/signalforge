"""Owner-local inventory candidate; use only after scoped review and merge.

No market-candle read, original mutation, strategy execution or browser API.
The report is private and bound to the existing registered qualification.
"""

import argparse
import os
import resource
import secrets
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from signalforge.explorer.artifact import (  # noqa: E402
    ArtifactStore,
    Registration,
    digest,
    encoded,
    metadata,
    read_private,
    sync_dir,
    write_new,
)
from signalforge.explorer.contracts import AdapterUnavailable  # noqa: E402
from signalforge.explorer.create_artifact import (  # noqa: E402
    publication_lock,
    retained_selection,
)
from signalforge.explorer.inventory import decision_inventory  # noqa: E402
from signalforge.explorer.local_logs import LocalLogs  # noqa: E402
from signalforge.explorer.private_io import ApprovedReader, PinnedFileRef, ReadBudget  # noqa: E402
from signalforge.explorer.runtime_identity import require_disjoint  # noqa: E402
from signalforge.explorer.saved_evidence import admit_saved_lanes  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """Produce one exclusive, private count report; print only coarse status."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--retained-config", type=Path, required=True)
    parser.add_argument("--qualification", type=Path, required=True)
    args = parser.parse_args(argv)
    logs = None
    try:
        selection, custody, candles, qualification = retained_selection(
            args.retained_config, args.qualification,
        )
        for path in (args.store, custody, candles, args.retained_config.parent,
                     args.qualification.parent):
            if not path.is_absolute() or path.resolve(strict=True) != path:
                raise AdapterUnavailable()
        require_disjoint(args.store, (custody, candles, args.retained_config.parent,
                                      args.qualification.parent, ROOT))
        store = ArtifactStore(args.store)
        # Validate the current case and its independent registration before
        # using the retained pins for any mixed-window original read.
        store.load(args.case)
        registration_path = store.root / "registrations" / (args.case + ".json")
        registration_raw = read_private(registration_path, 4096)
        registration = Registration.model_validate(metadata(registration_raw))
        if (registration.qualification_sha256 != digest(qualification)
                or registration.selection_sha256 !=
                digest(encoded(selection.model_dump(by_alias=True)))):
            raise AdapterUnavailable()
        target = store.root / ("inventory-" + args.case + ".json")
        logs = LocalLogs(store.root / "logs")
        with publication_lock(store.root):
            if os.path.lexists(target):
                raise AdapterUnavailable()
            limits = selection.limits
            deadline = time.monotonic() + limits.wall_seconds

            def check() -> None:
                assert logs is not None
                logs.check()
                if (time.monotonic() >= deadline
                        or os.path.lexists(store.root / "projection.revoked")
                        or os.path.lexists(store.root / "view.revoked")):
                    raise AdapterUnavailable()

            def current() -> None:
                check()
                store.load(args.case)
                if read_private(registration_path, 4096) != registration_raw:
                    raise AdapterUnavailable()

            def interrupted(signum: int, frame: object) -> None:
                raise AdapterUnavailable()

            # Dedicated CLI process only; resource controls are restored for
            # test callers, and original protected-study limits are unchanged.
            old_as = resource.getrlimit(resource.RLIMIT_AS)
            old_cpu = resource.getrlimit(resource.RLIMIT_CPU)
            old_core = resource.getrlimit(resource.RLIMIT_CORE)
            handlers = {sig: signal.getsignal(sig) for sig in (signal.SIGALRM, signal.SIGXCPU)}
            try:
                resource.setrlimit(resource.RLIMIT_CORE, (0, old_core[1]))
                memory = limits.memory_bytes if old_as[0] == -1 else min(
                    old_as[0], limits.memory_bytes,
                )
                cpu = int(time.process_time()) + limits.cpu_seconds + 1
                if old_cpu[0] != -1:
                    cpu = min(cpu, old_cpu[0])
                resource.setrlimit(resource.RLIMIT_AS, (memory, old_as[1]))
                resource.setrlimit(resource.RLIMIT_CPU, (cpu, old_cpu[1]))
                for sig in handlers:
                    signal.signal(sig, interrupted)
                signal.setitimer(signal.ITIMER_REAL, limits.wall_seconds)
                current()
                membership = {}
                markers = {".sf308-protected-active.json", ".sf308-verifier-active.json"}
                for lane in selection.sets:
                    membership[lane.name] = frozenset({
                        "source-quality.json", "strict-reference.json", "scenario-result.json",
                        "actionable-decisions.json", "science-worker-receipt.json",
                    })
                    membership[lane.name + ".verified"] = frozenset({
                        "source-replay-attestation.json",
                    })
                    markers.add(lane.name + ".staging")
                reader = ApprovedReader(
                    custody,
                    tuple(PinnedFileRef(ref.relative_path, ref.sha256, ref.size_bytes)
                          for lane in selection.sets for ref in lane.refs()),
                    ReadBudget(limits.max_total_read_bytes, 40, limits.max_component_bytes),
                    membership=membership, absent=frozenset(markers), check=check,
                )
                lanes, _ = admit_saved_lanes(selection, reader)
                # Admission already reconciled every row against the common
                # oracle; recover that exact partition, not a timestamp guess.
                first = lanes[sorted(lanes)[0]]
                oracle = {
                    row[key]
                    for role, key in (("outcomes", "signal_interval_end"),
                                      ("blocked_decisions", "interval_end"))
                    for row in first[role]
                }
                report = decision_inventory(lanes, oracle)
                del lanes, first, oracle
                current()
                revision = subprocess.run(
                    ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                    check=True, capture_output=True, text=True, timeout=5,
                ).stdout.strip()
                report["private_provenance"] = {
                    "registration_sha256": digest(registration_raw),
                    "qualification_sha256": digest(qualification),
                    "selection_sha256": registration.selection_sha256,
                    "inventory_revision": revision,
                }
                raw = encoded(report)
                temp = store.root / ("pending-inventory-" + secrets.token_hex(16))
                try:
                    write_new(temp, raw)
                    current()
                    os.link(temp, target, follow_symlinks=False)
                finally:
                    if temp.exists():
                        temp.unlink()
                sync_dir(store.root)
                logs.event("INVENTORY_PUBLISHED")
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
                resource.setrlimit(resource.RLIMIT_AS, old_as)
                resource.setrlimit(resource.RLIMIT_CPU, old_cpu)
                resource.setrlimit(resource.RLIMIT_CORE, old_core)
                for sig, previous in handlers.items():
                    signal.signal(sig, previous)
        print("SF335_INVENTORY_PUBLISHED")
        return 0
    except BaseException as exc:
        if logs is not None:
            try:
                logs.event("INVENTORY_FAILED", error=exc, mixed=True)
            except Exception:
                pass
        print("SF335_INVENTORY_UNAVAILABLE")
        return 1
    finally:
        if logs is not None:
            logs.close()


if __name__ == "__main__":
    raise SystemExit(main())
