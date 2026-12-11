"""CI-only Chromium proof of one generated synthetic saved decision.

No protected data, runtime approval or local owner credentials are used.
"""

import os
import select
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from signalforge.explorer.runtime_identity import (  # noqa: E402
    output_fingerprint,
    stage_output,
)

APP = ROOT / "apps/backtest-explorer"
ORIGIN = "http://127.0.0.1:4174"


def stop(child: subprocess.Popen | None) -> None:
    """Always terminate the owned fixture or built server."""
    if child is not None and child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def main() -> None:
    """Use real Chromium, production API, chart canvas and selection controls."""
    fixture = subprocess.Popen(
        [sys.executable, str(ROOT / "tests/integration/explorer/fixture_server.py")],
        cwd=ROOT, stdout=subprocess.PIPE,
    )
    node = None
    staging = TemporaryDirectory(prefix="sf335-synthetic-runtime-")
    try:
        assert fixture.stdout is not None
        readable, _, _ = select.select([fixture.stdout], [], [], 30)
        if not readable:
            raise RuntimeError("Synthetic provider startup timeout")
        port = int(fixture.stdout.readline().decode().strip())
        env = dict(os.environ)
        env.update({
            "HOST": "127.0.0.1", "PORT": "4174", "NODE_ENV": "production",
            "SF335_BACKEND_ORIGIN": f"http://127.0.0.1:{port}",
            "SF335_INTERNAL_TOKEN": "a" * 64,
        })
        output = APP / ".output"
        entry = stage_output(output, Path(staging.name) / "output",
                             output_fingerprint(output), lambda: None)
        node = subprocess.Popen(
            ["node", "--no-global-search-paths", str(entry)], cwd=entry.parent, env=env,
        )
        deadline = time.monotonic() + 15
        while True:
            try:
                with urllib.request.urlopen(ORIGIN + "/authentic", timeout=1) as response:
                    assert response.status == 200
                break
            except urllib.error.URLError:
                if time.monotonic() >= deadline or node.poll() is not None:
                    raise
                time.sleep(0.1)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            errors: list[str] = []
            external: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda req: external.append(req.url)
                    if not req.url.startswith(ORIGIN + "/") else None)
            page.goto(ORIGIN + "/authentic")
            chart = page.get_by_test_id("price-chart")
            expect(chart.locator("canvas").first).to_be_visible(timeout=15_000)
            expect(page.get_by_text("One approved IS decision", exact=True)).to_be_visible()
            # Confirm painted chart pixels, not merely a placeholder canvas.
            assert chart.locator("canvas").first.evaluate(
                """canvas => canvas.width > 0 && canvas.height > 0 &&
                   new Uint32Array(canvas.getContext('2d')
                     .getImageData(0, 0, canvas.width, canvas.height).data.buffer)
                     .some(pixel => pixel !== 0)"""
            )
            adverse = page.get_by_role("radio", name="Adverse")
            adverse.click()
            expect(adverse).to_have_attribute("aria-checked", "true")
            comparison = page.get_by_role("region", name="Outcome comparison")
            alternate = comparison.get_by_role("button").nth(1)
            alternate.click()
            expect(alternate).to_have_attribute("aria-pressed", "true")
            expect(chart.locator("canvas").first).to_be_visible()
            expect(comparison.get_by_text("Withheld — not approved", exact=False).first
                   ).to_be_visible()
            # Backend termination represents a denial while the view is visible.
            # The short client lease must clear the mounted chart even if polling
            # is delayed. No fictional fallback is acceptable.
            stop(fixture)
            expect(page.get_by_text("Authentic evidence unavailable.", exact=True)
                   ).to_be_visible(timeout=20_000)
            expect(chart).to_have_count(0)
            assert errors == [] and external == []
            browser.close()
        print("SF335_SYNTHETIC_CHROMIUM_CONNECTED_PASS")
    finally:
        stop(node)
        stop(fixture)
        staging.cleanup()


if __name__ == "__main__":
    main()
