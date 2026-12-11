"""Actual Python loopback transport with a synthetic in-memory view."""

import http.client
import threading

from signalforge.explorer.contracts import AdapterUnavailable
from signalforge.explorer.server import bind_local_server


def test_loopback_transport_and_revocation() -> None:
    class SyntheticService:
        revoked = False
        def get_snapshot(self) -> tuple[bytes, int]:
            if self.revoked:
                raise AdapterUnavailable()
            return b'{"synthetic_transport_test":true}', 1000
    service = SyntheticService()
    token = "a" * 64
    server = bind_local_server(service, token)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()

    def request(path: str, method: str = "GET", headers: dict | None = None):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        try:
            connection.request(method, path, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.getheader("Cache-Control"), response.read()
        finally:
            connection.close()

    try:
        good = {"Authorization": "Bearer " + token}
        status, cache, body = request("/v1/view", headers=good)
        assert status == 200 and cache == "no-store, private"
        assert body == b'{"synthetic_transport_test":true}'
        for path, method, headers in (
            ("/v1/view", "GET", {}),
            ("/v1/view?file=anything", "GET", good),
            ("/anything", "GET", good),
            ("/v1/view", "POST", good),
            ("/v1/view", "GET", {**good, "Origin": "https://outside.invalid"}),
        ):
            denied, _, payload = request(path, method, headers)
            assert denied in (404, 405)
            assert b"synthetic_transport_test" not in payload
        service.revoked = True
        assert request("/v1/view", headers=good)[0] == 503
    finally:
        server.shutdown()
        worker.join(timeout=5)
        server.server_close()
