"""Browser check: the page overlay colors OCR lines by agreement, for Surya and PaddleOCR.
Run with the API on :8000 and Vite on :5173."""
from playwright.sync_api import expect, sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width":1600,"height":950})
    pg.goto("http://localhost:5173/")
    pg.locator("nav.sidebar-nav button", has_text="Pipeline").click(); expect(pg.get_by_role("group", name="Read the text with")).to_be_visible(timeout=30000)
    pg.get_by_role("combobox").first.select_option("prescription_handwritten_devanagari.png")
    tg = pg.get_by_role("group", name="Read the text with")
    for name in ("Surya", "PaddleOCR"):
        if tg.get_by_role("button", name=name, exact=True).get_attribute("aria-pressed") != "true":
            tg.get_by_role("button", name=name, exact=True).click()
    pg.get_by_role("button", name="Run pipeline").click()
    expect(pg.get_by_role("button", name="Running…")).to_be_visible(timeout=10000)
    expect(pg.get_by_role("button", name="Run pipeline")).to_be_visible(timeout=300000)
    pg.locator(".react-flow__node[data-id='ocr_surya_devanagari']").click(force=True)
    expect(pg.get_by_text("Lines on the page")).to_be_visible(timeout=10000)
    svg = pg.locator("svg[aria-label='Detected text lines']")
    print("surya polygons:", svg.locator("polygon").count())
    pg.get_by_text("Lines on the page").scroll_into_view_if_needed()
    pg.wait_for_timeout(500); pg.screenshot(path="/tmp/ui_check/overlay_surya.png")
    pg.get_by_role("button", name="Close").click()
    pg.locator(".react-flow__node[data-id='ocr_paddle_devanagari']").click(force=True)
    expect(pg.get_by_text("Lines on the page")).to_be_visible(timeout=10000)
    print("paddle polygons:", pg.locator("svg[aria-label='Detected text lines']").locator("polygon").count())
    pg.get_by_text("Lines on the page").scroll_into_view_if_needed(); pg.wait_for_timeout(500)
    pg.screenshot(path="/tmp/ui_check/overlay_paddle.png")
    b.close()
