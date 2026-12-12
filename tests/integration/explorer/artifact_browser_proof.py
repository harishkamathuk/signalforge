"""Actual standing-local create -> artifact -> browser -> ordinary restart proof."""

import select
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests/unit/explorer"))

from test_artifact import make_registered_artifact  # noqa: E402

ORIGIN = "http://127.0.0.1:4174"


def stop(child: subprocess.Popen) -> None:
    """Ordinary shutdown must complete, not leave a serving child."""
    child.terminate()
    try:
        assert child.wait(timeout=12) == 0
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()
        raise


def main() -> None:
    """Generate once, remove original fixtures, view twice, revoke and verify clearing."""
    with TemporaryDirectory(prefix="sf335-artifact-browser-") as temp:
        folder = Path(temp)
        with pytest.MonkeyPatch.context() as patch:
            store = make_registered_artifact(folder, patch)
        # Move generated original input trees out of reach before either viewer.
        # The viewer only receives the store, never this path or a creation flag.
        (folder / "inputs").rename(folder / "sealed-test-inputs")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            for attempt in range(2):
                child = subprocess.Popen([
                    sys.executable, "-I", "-B", str(ROOT / "scripts/sf335_inspection.py"),
                    "view", "--store", str(store.root), "--case", "case",
                ], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                try:
                    assert child.stdout is not None
                    ready, _, _ = select.select([child.stdout], [], [], 30)
                    assert ready
                    assert child.stdout.readline().decode().strip() == ORIGIN + "/authentic"
                    page = browser.new_page()
                    errors, external = [], []
                    page.on("pageerror", lambda error, errors=errors: errors.append(str(error)))
                    page.on("request", lambda req, external=external: external.append(req.url)
                            if not req.url.startswith(ORIGIN + "/") else None)
                    page.goto(ORIGIN + "/authentic")
                    chart = page.get_by_test_id("price-chart")
                    expect(chart.locator("canvas").first).to_be_visible(timeout=15000)
                    expect(page.get_by_text("One approved IS decision", exact=True)).to_be_visible()
                    if attempt:
                        page.get_by_role("radio", name="Adverse").click()
                        store.set_status("case", permission="REVOKED", qualification="VALID")
                        expect(page.get_by_text("Authentic evidence unavailable.", exact=True)
                               ).to_be_visible(timeout=20000)
                        expect(chart).to_have_count(0)
                    assert not errors and not external
                    page.close()
                finally:
                    stop(child)
            browser.close()
        assert len(list((store.root / "logs").glob("session-*"))) == 3
        assert not list(store.root.rglob("*consumed*"))
        # Signals, child streams and metrics remain in every session directory.
        assert all((p / "operations.jsonl").exists()
                   for p in (store.root / "logs").glob("session-*"))
        print("SF335_STANDING_ARTIFACT_RESTART_CHROMIUM_PASS")


if __name__ == "__main__":
    main()
