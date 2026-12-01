"""Checks the photo-reader picker in the UI: one reader, then all readers.

Run with the API on :8000 and Vite on :5173:
    python3 scripts/ui_check_model_picker.py
"""

import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

OUT = Path("/tmp/ui_check")
OUT.mkdir(exist_ok=True)


def run_pipeline(page) -> None:
    page.get_by_role("button", name="Run pipeline").click()
    expect(page.get_by_role("button", name="Running…")).to_be_visible(timeout=10000)
    expect(page.get_by_role("button", name="Run pipeline")).to_be_visible(timeout=900000)


def open_agreement(page) -> None:
    page.get_by_text("Field agreement").first.click()
    expect(page.get_by_role("table")).to_be_visible(timeout=10000)


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1600, "height": 950})
        page.goto("http://localhost:5173/")
        page.locator("nav.sidebar-nav button", has_text="Pipeline").click()
        expect(page.get_by_role("group", name="Read the photo with")).to_be_visible(timeout=20000)

        for name in ("MedGemma",):
            expect(page.get_by_role("button", name=name, exact=True)).to_have_attribute("aria-pressed", "true")
            page.get_by_role("button", name=name, exact=True).click()
            expect(page.get_by_role("button", name=name, exact=True)).to_have_attribute("aria-pressed", "false")
        expect(page.get_by_role("button", name="Qwen2.5-VL", exact=True)).to_have_attribute("aria-pressed", "true")
        page.screenshot(path=str(OUT / "picker_qwen_only.png"))

        run_pipeline(page)
        open_agreement(page)
        expect(page.get_by_role("columnheader", name="Qwen2.5-VL")).to_be_visible()
        expect(page.get_by_role("columnheader", name="MedGemma")).to_have_count(0)
        page.screenshot(path=str(OUT / "picker_qwen_only_agreement.png"))
        page.get_by_role("button", name="Close").click()

        page.get_by_role("group", name="Read the photo with").get_by_role("button", name="All", exact=True).click()
        expect(page.get_by_role("group", name="Read the photo with").get_by_role("button", name="All", exact=True)).to_have_attribute("aria-pressed", "true")
        run_pipeline(page)
        open_agreement(page)
        for name in ("MedGemma", "Qwen2.5-VL"):
            expect(page.get_by_role("columnheader", name=name)).to_be_visible()
        page.screenshot(path=str(OUT / "picker_all_agreement.png"))

        browser.close()
    print(f"Picker check passed; screenshots in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
