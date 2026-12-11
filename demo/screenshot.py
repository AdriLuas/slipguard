"""Take real UI screenshots with Playwright (headless Chromium).

Usage: PYTHONPATH=~/.local/lib/python3.12/site-packages python3 demo/screenshot.py [BASE_URL]
(Playwright is only needed for screenshots, not to run SlipGuard.)
Writes PNGs to demo/: landing, BONK plan (thin exit), SOL plan (deep exit).
"""
import glob
import os
import sys

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8001"
OUT = os.path.dirname(os.path.abspath(__file__))
_candidates = sorted(glob.glob(os.path.expanduser(
    "~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome")))
CHROME = _candidates[-1] if _candidates else None


def main():
    from playwright.sync_api import sync_playwright
    os.makedirs(OUT, exist_ok=True)
    with sync_playwright() as p:
        launch = {"args": ["--no-sandbox"]}
        if CHROME:
            launch["executable_path"] = CHROME
        b = p.chromium.launch(**launch)
        pg = b.new_page(viewport={"width": 1280, "height": 900})
        pg.goto(BASE, wait_until="networkidle")
        pg.wait_for_timeout(800)
        pg.screenshot(path=os.path.join(OUT, "01-landing.png"))
        print("01-landing.png ok")

        pg.click("button.chip[data-q='BONK']")
        pg.wait_for_selector("#results:not(.hidden)", timeout=120000)
        pg.wait_for_timeout(1200)
        pg.screenshot(path=os.path.join(OUT, "02-bonk-exit-plan.png"), full_page=True)
        print("02-bonk-exit-plan.png ok")

        pg.click("button.chip[data-q='SOL']")
        pg.wait_for_function(
            "document.querySelector('.verdict') && "
            "document.querySelector('.verdict').textContent.includes('SOL')",
            timeout=120000)
        pg.wait_for_timeout(1200)
        pg.screenshot(path=os.path.join(OUT, "03-sol-exit-plan.png"), full_page=True)
        print("03-sol-exit-plan.png ok")
        b.close()


if __name__ == "__main__":
    main()
