"""Drives the pipeline UI end to end and checks the Qwen and Sarvam nodes.

Run with the API on :8000 and Vite on :5173:
    python3 scripts/ui_check_qwen_sarvam.py
"""

import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

OUT = Path("/tmp/ui_check")
OUT.mkdir(exist_ok=True)


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1600, "height": 950})
        page.goto("http://localhost:5173/")
        expect(page.get_by_text("Qwen2.5-VL").first).to_be_visible(timeout=20000)
        page.screenshot(path=str(OUT / "1_loaded.png"))

        page.get_by_role("button", name="Run pipeline").click()
        expect(page.get_by_role("button", name="Running…")).to_be_visible(timeout=10000)
        expect(page.get_by_role("button", name="Run pipeline")).to_be_visible(timeout=900000)
        page.screenshot(path=str(OUT / "2_finished.png"))

        page.get_by_text("Extract from page image (Qwen)").first.click()
        expect(page.get_by_text("राज कुमार").first).to_be_visible(timeout=10000)
        page.screenshot(path=str(OUT / "3_qwen_extract.png"))
        page.get_by_role("button", name="Close").click()

        page.get_by_text("Translate to English (Sarvam)").first.click()
        expect(page.get_by_text("Original", exact=True)).to_be_visible(timeout=10000)
        expect(page.get_by_text("Raj Kumar").first).to_be_visible(timeout=10000)
        expect(page.get_by_text("Sarvam-Translate", exact=False).first).to_be_visible()
        page.screenshot(path=str(OUT / "4_sarvam_translate.png"))
        page.get_by_role("button", name="Close").click()

        page.get_by_text("Field agreement").first.click()
        expect(page.get_by_text("Qwen image").first).to_be_visible(timeout=10000)
        page.screenshot(path=str(OUT / "5_agreement.png"))

        browser.close()
    print(f"UI check passed; screenshots in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
