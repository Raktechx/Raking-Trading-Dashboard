"""Exercise the actual Pages root and historical bookmarks in local Chromium."""
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil

from raking.live_dashboard import route_html

from playwright.sync_api import sync_playwright

from tools.next_browser_check import browser_page, serve, _assert_viewport

ROUTES = {"": "section-0", "ov": "section-0", "idx": "section-0",
          "stk": "section-1", "swg": "section-4", "trd": "section-2",
          "jrn": "phase2-journal", "rep": "phase2-analytics",
          "flt": "section-3", "pbk": "section-3", "phase2-lab": "phase2-lab"}


def main() -> None:
    root = Path(__file__).resolve().parents[1] / "docs"
    # Simulate the exact output of the next original site builder without
    # touching the bot-managed root file in the checkout.
    with TemporaryDirectory(prefix="switch-browser-") as directory:
        site = Path(directory)
        shutil.copytree(root / "next", site / "next")
        shutil.copyfile(root / "legacy.html", site / "legacy.html")
        (site / "index.html").write_text(route_html(), encoding="utf-8")
        check(site)


def check(site: Path) -> None:
    with serve(site) as origin, sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width in (360, 768, 1280):
            context = browser.new_context(viewport={"width": width, "height": 900}, service_workers="block")
            page, external, errors = browser_page(context, origin)
            for key, dest in ROUTES.items():
                page.goto(f"{origin}/#{key}")
                page.wait_for_url(f"{origin}/next/#{dest}")
                page.locator(f"#{dest}").wait_for(state="visible")
                assert page.get_by_role("heading", level=1).inner_text() == "Raking Trading Dashboard"
                assert page.get_by_role("button", name="Refresh data").is_visible()
                _assert_viewport(page, width)
            page.get_by_role("link", name="Original dashboard").click()
            page.wait_for_url(f"{origin}/legacy.html*")
            assert page.get_by_text("Trading journal", exact=False).count()
            assert not errors and not external, (errors, external)
            context.close()
        browser.close()
    print("Verified public root, all legacy bookmarks, refresh and original link at 360/768/1280px")


if __name__ == "__main__":
    main()
