"""CI-only Chromium proof of one generated synthetic saved decision.

No protected data, runtime approval or local owner credentials are used.
"""

import select
import signal
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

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
        [sys.executable, str(ROOT / "tests/integration/explorer/launcher_fixture.py")],
        cwd=ROOT, stdout=subprocess.PIPE,
    )
    try:
        assert fixture.stdout is not None
        readable, _, _ = select.select([fixture.stdout], [], [], 30)
        if not readable:
            raise RuntimeError("Synthetic provider startup timeout")
        assert fixture.stdout.readline().decode().strip() == ORIGIN + "/authentic"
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
            # Closing the synthetic service represents denial while the view is visible.
            # The short client lease must clear the mounted chart even if polling
            # is delayed. No fictional fallback is acceptable.
            fixture.send_signal(signal.SIGUSR1)
            expect(page.get_by_text("Authentic evidence unavailable.", exact=True)
                   ).to_be_visible(timeout=20_000)
            expect(chart).to_have_count(0)
            assert errors == [] and external == []
            browser.close()
        print("SF335_SYNTHETIC_CHROMIUM_CONNECTED_PASS")
    finally:
        stop(fixture)


if __name__ == "__main__":
    main()
