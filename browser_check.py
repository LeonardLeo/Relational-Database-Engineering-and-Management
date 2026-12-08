"""Test real database transactions through the local console, then capture screenshots."""
import json
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright, expect

BASE = "http://127.0.0.1:8000"
ROOT = Path("results/screenshots")


def state():
    with urlopen(BASE+"/api/state",timeout=10) as response:
        return json.load(response)


def run():
    ROOT.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for label,width,height in (("desktop",1440,1000),("mobile",390,844)):
            page = browser.new_page(viewport={"width":width,"height":height},device_scale_factor=1)
            errors = []
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(BASE)
            expect(page.locator("#commit")).to_be_visible()
            before = state()
            page.locator("#quantity").fill("2")
            page.locator("#rollback").click()
            expect(page.locator("#message")).to_contain_text("rolled back")
            assert state() == before
            if label == "desktop":
                page.screenshot(path=str(ROOT/"desktop-rollback.jpg"),type="jpeg",quality=78,full_page=True)
            page.locator("#quantity").fill("99")
            page.locator("#commit").click()
            expect(page.locator("#message")).to_contain_text("insufficient stock")
            assert state() == before
            if label == "desktop":
                page.screenshot(path=str(ROOT/"desktop-rejected.jpg"),type="jpeg",quality=78,full_page=True)
            page.locator("#quantity").fill("2")
            page.locator("#commit").click()
            expect(page.locator("#message")).to_contain_text("committed successfully")
            after = state()
            assert after["totals"]["orders"] == before["totals"]["orders"]+1
            assert after["totals"]["events"] == before["totals"]["events"]+1
            assert after["inventory"][0]["stock"] == before["inventory"][0]["stock"]-2
            for view in ("inventory","audit","schema","plans"):
                page.locator(f'button[data-view="{view}"]').click()
                expect(page.locator(f'button[data-view="{view}"]')).to_have_attribute("aria-pressed","true")
                assert page.locator(".panel").count() >= 2
                assert "Stock rule: passed" in page.locator("#health").inner_text()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),(label,view)
                page.screenshot(path=str(ROOT/f"{label}-{view}.jpg"),type="jpeg",quality=78,full_page=True)
            assert not errors,errors
            page.close()
        browser.close()


if __name__=="__main__":
    run()
