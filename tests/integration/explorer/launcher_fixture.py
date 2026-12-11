"""Synthetic-only actual launcher driver; no production fixture mode exists.

Substitute original trust anchors, remote approval and the local installation
fingerprint. Actual pinned synthetic admission, resource limits, single-use
claim, stage journal, output staging, backend, Node and readiness remain real.
The real runtime fingerprint stays independently tested by runtime_proof.py.
"""

import shutil
import signal
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests/unit/explorer"))

from test_saved_admission import generated_service  # noqa: E402

from scripts import sf335_local_explorer as launcher  # noqa: E402
from signalforge.explorer.runtime_identity import output_fingerprint  # noqa: E402


def main() -> int:
    """Run the actual launcher with generated four-lane science and built Node."""
    with TemporaryDirectory(prefix="sf335-synthetic-launcher-") as temp:
        with pytest.MonkeyPatch.context() as patch:
            initial, _, _ = generated_service(Path(temp), patch)
            live = initial._authority
            initial.close()
            patch.setattr(launcher, "clean_revision", lambda root: live.scope.software_revision)
            def verified(*a, **k):
                live.refresh(launcher.datetime.now(launcher.UTC))
                return live
            patch.setattr(launcher, "verify_authority", verified)
            patch.setattr(launcher, "check_anchors", lambda scope: None)
            output = ROOT / "apps/backtest-explorer/.output"
            node = Path(shutil.which("node")).resolve(strict=True)
            def synthetic_identity(*a, **k):
                return (live.scope.runtime_sha256, node, output / "server/index.mjs",
                        output_fingerprint(output))
            patch.setattr(launcher, "fingerprint_runtime", synthetic_identity)
            services = []
            original = launcher.build_approved_view
            def build(*a, **k):
                service = original(*a, **k)
                services.append(service)
                return service
            patch.setattr(launcher, "build_approved_view", build)
            # Test-only denial stimulus after visible chart; never a launcher API.
            signal.signal(signal.SIGUSR1, lambda *_: [s.close() for s in services])
            return launcher.main(["--config", str(live.config_path),
                                  "--decision-url", live.decision_url])


if __name__ == "__main__":
    raise SystemExit(main())
