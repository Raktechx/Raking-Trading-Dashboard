"""Optional Chromium smoke test using an isolated, synthetic storage origin."""
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright


def check():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page(viewport={"width": 320, "height": 800})
        requests = []

        def serve(route):
            req = route.request
            requests.append((req.method, req.url, req.post_data))
            if req.url == "https://fixture.invalid/snapshot.json":
                route.fulfill(path="docs/snapshot.json")
            elif req.url == "https://fixture.invalid/index.html":
                route.fulfill(path="docs/index.html")
            else:
                route.abort()

        page.route("**/*", serve)
        page.goto("https://fixture.invalid/index.html#jrn")
        page.locator("summary").click()
        page.fill("#note-date", "2021-01-01")
        for button, expected in [("day", "rk-jd-2021-01-01"), ("week", "rk-jw-2020-W53")]:
            page.click(f"#{button}-note")
            assert page.input_value("#period") == expected
            page.fill("#entry", f"synthetic {button}")
            page.click("#save-note")
        page.reload()
        page.locator("summary").click()
        page.select_option("#period", "rk-jw-2020-W53")
        assert page.input_value("#entry") == "synthetic week"
        page.evaluate("""()=>{
            localStorage.setItem('unrelated','exclude');
            localStorage.setItem('rk-jd-2021-01-01',JSON.stringify({n:'old',m:'OK',c1:true}));
        }""")
        page.select_option("#period", "rk-jd-2021-01-01")
        page.fill("#entry", "synthetic edit")
        page.click("#save-note")
        with page.expect_download() as download:
            page.click("#export-notes")
        records = json.loads(Path(download.value.path()).read_text())["records"]
        assert records == [
            {"key": "rk-jd-2021-01-01", "day": {"n": "synthetic edit", "m": "OK", "c1": True}},
            {"key": "rk-jw-2020-W53", "week": "synthetic week"},
        ]
        page.evaluate("localStorage.setItem('rk-jd-2021-01-01','{}')")
        page.click("#save-note")
        assert "another tab" in page.inner_text("#note-status")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert all(method == "GET" and not body and url in {
            "https://fixture.invalid/index.html", "https://fixture.invalid/snapshot.json"
        } for method, url, body in requests), requests
        browser.close()


if __name__ == "__main__":
    check()
