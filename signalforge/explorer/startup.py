"""Bounded loopback readiness probes without reading the approved view."""

import http.client
import json
import subprocess
import time
from collections.abc import Callable

from signalforge.explorer.diagnostics import Category, OperationalFailure


def wait_for_frontend(
    child: subprocess.Popen[bytes], token: str, instance: str,
    check: Callable[[], None], seconds_left: Callable[[], float],
    *, timeout: float = 10,
) -> None:
    """Verify this child and its backend plus the real HTML route, without redirects.

    A fresh instance challenge prevents an unrelated process on 4174 from
    appearing ready. Never fetch /api/atlas/evidence or retain response text.
    All probes share the original nonrenewable admission deadline.
    """
    deadline = time.monotonic() + min(timeout, seconds_left())
    while True:
        check()
        if child.poll() is not None:
            raise OperationalFailure(Category.FRONTEND_STARTUP)
        remaining = min(deadline - time.monotonic(), seconds_left())
        if remaining <= 0:
            check()  # Distinguish admission expiry from the shorter readiness timeout.
            raise OperationalFailure(Category.FRONTEND_STARTUP)
        connection = http.client.HTTPConnection("127.0.0.1", 4174,
                                              timeout=min(0.5, remaining))
        try:
            connection.request("GET", "/api/atlas/ready", headers={"X-SF335-Ready": token})
            response = connection.getresponse()
            ready = response.read(257)
            if (response.status == 200 and len(ready) <= 256
                    and json.loads(ready) == {"schema": "sf335-ready-v1", "instance": instance}):
                connection.close()
                check()
                connection = http.client.HTTPConnection(
                    "127.0.0.1", 4174, timeout=min(0.5, max(0.001, seconds_left())),
                )
                connection.request("GET", "/authentic")
                page = connection.getresponse()
                # Probe headers only; no view/data request and no HTML logging.
                if (page.status == 200
                        and page.getheader("Content-Type", "").startswith("text/html")):
                    check()
                    if child.poll() is None:
                        return
        except OperationalFailure:
            raise
        except (OSError, http.client.HTTPException, ValueError):
            pass
        finally:
            connection.close()
        time.sleep(min(0.1, max(0, deadline - time.monotonic())))
