"""Test-only transport entry; no real-data mode, config or source access."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests/unit/explorer"))

from explorer_fixtures import view_bytes  # noqa: E402

from signalforge.explorer.server import bind_local_server  # noqa: E402


class SyntheticService:
    def __init__(self) -> None:
        self.payload = view_bytes()

    def get_snapshot(self) -> tuple[bytes, int]:
        return self.payload, 15000


if __name__ == "__main__":
    with bind_local_server(SyntheticService(), "a" * 64) as server:
        print(server.server_port, flush=True)
        server.serve_forever()
