"""Test-only connected saved-science admission. No original mode or data."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests/unit/explorer"))

from test_saved_admission import generated_service  # noqa: E402

from signalforge.explorer.server import bind_local_server  # noqa: E402

if __name__ == "__main__":
    with TemporaryDirectory() as temp, pytest.MonkeyPatch.context() as patch:
        service, _, _ = generated_service(Path(temp), patch)
        try:
            with bind_local_server(service, "a" * 64) as server:
                print(server.server_port, flush=True)
                server.serve_forever()
        finally:
            service.close()
