"""Private fixed-path HTTP transport for the bounded local view."""

import hmac
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Protocol

ERROR = b'{"schema":"sf335-error-v1","code":"EVIDENCE_UNAVAILABLE"}'


class ViewService(Protocol):
    """Minimal server-facing interface; no admission or path arguments."""

    def get_snapshot(self) -> tuple[bytes, int]:
        """Return one current authorised view."""
        ...


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    request_queue_size = 4

    def __init__(self, service: ViewService | None, token: str,
                 observe: Callable[[str, int], None] | None = None,
                 research: Callable[[str], tuple[int, bytes]] | None = None) -> None:
        self.observe = observe
        self.research = research
        self.service = service
        self.token = token
        self.slots = threading.BoundedSemaphore(4)
        super().__init__(("127.0.0.1", 0), _Handler)

    def process_request(self, request: Any, client_address: Any) -> None:
        # Use the socket server's native request objects without retaining them.
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request: Any, client_address: Any) -> None:
        # Never print path-bearing request or exception content.
        return


class _Handler(BaseHTTPRequestHandler):
    timeout = 5
    server_version = "SignalForge"
    sys_version = ""

    def log_message(self, format: str, *args: object) -> None:
        return

    def _reply(self, status: int, payload: bytes = ERROR, ttl_ms: int | None = None) -> None:
        if isinstance(self.server, _Server) and self.server.observe is not None:
            route = self.path if self.path in ("/v1/view", "/v1/ready") else "INVALID_ROUTE"
            self.server.observe(route, status)
        if (status in (404, 405) and isinstance(self.server, _Server)
                and self.server.research is not None and self.path.startswith("/v2/")):
            payload = b""
        self.send_response(status)
        for name, value in (
            ("Content-Type", "application/json"),
            ("Content-Length", str(len(payload))),
            ("Cache-Control", "no-store, private"),
            ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"),
            ("X-Frame-Options", "DENY"),
            ("Connection", "close"),
        ):
            self.send_header(name, value)
        if ttl_ms is not None:
            self.send_header("X-SF335-View-TTL-Ms", str(ttl_ms))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)
        self.close_connection = True

    def send_error(self, code: int, message: str | None = None,
                   explain: str | None = None) -> None:
        self._reply(code)

    def do_GET(self) -> None:
        server = self.server
        if not isinstance(server, _Server):
            self._reply(503)
            return
        if (self.requestline.split(" ")[1:2] != [self.path]
                or len(self.headers.get_all("Host", [])) != 1
                or len(self.headers.get_all("Authorization", [])) != 1
                or self.headers.get("Origin") is not None
                or self.headers.get("Host") != f"127.0.0.1:{server.server_port}"
                or self.headers.get("Content-Length") not in (None, "0")
                or (server.research is not None and self.path.startswith("/v2/")
                    and len(self.headers.get_all("Content-Length", [])) > 1)
                or self.headers.get("Transfer-Encoding") is not None
                or not hmac.compare_digest(self.headers.get("Authorization", "").encode(),
                                           ("Bearer " + server.token).encode())):
            self._reply(404)
            return
        if server.research is not None and self.path not in ("/v1/view", "/v1/ready"):
            try:
                status, payload = server.research(self.path)
                if not 0 < len(payload) <= 256 * 1024:
                    raise ValueError()
            except Exception:
                self._reply(503)
                return
            self._reply(status, payload)
            return
        if self.path not in ("/v1/view", "/v1/ready"):
            self._reply(404)
            return
        if self.path == "/v1/ready":
            self._reply(200, b'{"schema":"sf335-backend-ready-v1"}')
            return
        try:
            if server.service is None:
                self._reply(404)
                return
            payload, ttl = server.service.get_snapshot()
            if not 0 < len(payload) <= 256 * 1024 or not 0 < ttl <= 15_000:
                self._reply(503)
                return
        except Exception:
            self._reply(503)
            return
        self._reply(200, payload, ttl)

    def do_POST(self) -> None:
        self._reply(405)

    do_HEAD = do_POST
    do_PUT = do_POST
    do_PATCH = do_POST
    do_DELETE = do_POST
    do_OPTIONS = do_POST


def bind_local_server(
    service: ViewService | None, token: str, observe: Callable[[str, int], None] | None = None,
    *, research: Callable[[str], tuple[int, bytes]] | None = None,
) -> ThreadingHTTPServer:
    """Bind only loopback; no original paths or arbitrary request selection."""
    if len(token) != 64 or any(c not in "0123456789abcdef" for c in token):
        raise ValueError("SF335_EVIDENCE_UNAVAILABLE")
    return _Server(service, token, observe, research)
