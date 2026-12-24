"""Headless, local-only staging dashboard checks (requires optional Playwright)."""
from __future__ import annotations

import argparse
import contextlib
import csv
import functools
import http.server
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

SECTIONS = ("today", "signals", "paper", "strategies", "swing", "research", "system")
VIEWPORTS = ((360, 800), (768, 1024), (1280, 900))
TARGET_MS = 1000


class LocalHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        if self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        super().do_GET()


@contextlib.contextmanager
def serve(directory: Path):
    handler = functools.partial(LocalHandler, directory=str(directory))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(timeout=5)


def browser_page(context, origin: str):
    """Fail even if an external request has been correctly blocked by the checker."""
    external, errors = [], []

    def guard(route):
        url = route.request.url
        if url.startswith(origin + "/") or url.startswith(("data:", "blob:")):
            route.continue_()
        else:
            external.append(url.split(":", 1)[0])  # never log URL query strings
            route.abort()

    context.route("**/*", guard)
    page = context.new_page()
    page.on("pageerror", lambda _exc: errors.append("uncaught JavaScript exception"))
    page.on("console", lambda msg: errors.append("console error") if msg.type == "error" else None)
    return page, external, errors


def _assert_viewport(page, width: int):
    layout = page.evaluate("""() => ({
      viewport: document.documentElement.clientWidth,
      actual: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),
      overflowing: [...document.querySelectorAll("main *,header *")].filter(e => e.getClientRects().length && e.getBoundingClientRect().right > document.documentElement.clientWidth + 1 && !e.closest(".tablewrap")).slice(0,6).map(e=>[e.tagName,e.className?.baseVal||e.className,e.getBoundingClientRect().right])
    })""")
    assert layout["actual"] <= layout["viewport"] + 1, f"{width}px: horizontal viewport overflow {layout}"


def _nav(page, section: str):
    # Native fragment links support keyboard navigation and meaningful deep links.
    target = page.locator(f'[data-section="{section}"]')
    assert target.count() == 1, f"Missing/duplicate section {section}"
    target_id = target.get_attribute("id")
    assert target_id, f"No fragment ID for {section}"
    link = page.locator(f'nav a[href="#{target_id}"]')
    assert link.count() == 1, f"Missing/duplicate navigation link: {section}"
    return link


def _assert_accessible_structure(page):
    assert page.locator("html").get_attribute("lang"), "Missing document language"
    assert page.title().strip(), "Missing document title"
    assert page.get_by_role("heading", level=1).count() == 1, "Expected a single page heading"
    assert page.get_by_role("navigation").count() >= 1, "Missing navigation landmark"
    assert page.get_by_role("main").count() == 1, "Missing main landmark"
    declared = page.locator("main section[data-section]").evaluate_all("(els) => els.map(el => el.dataset.section)")
    assert len(declared) == len(set(declared)) and set(SECTIONS) <= set(declared)
    for section in declared:
        target = page.locator(f'[data-section="{section}"]')
        assert target.count() == 1, f"Missing/duplicate section {section}"
        link = _nav(page, section)
        assert link.inner_text().strip() or link.get_attribute("aria-label"), f"Unnamed navigation {section}"
        assert target.get_by_role("heading", include_hidden=True).count() >= 1, f"Section {section} has no heading"
    assert page.locator("[data-metric]").count() > 0, "No metric hooks present"


def _assert_navigation(page, width: int):
    declared = page.locator("main section[data-section]").evaluate_all("(els) => els.map(el => el.dataset.section)")
    for section in declared:
        link = _nav(page, section)
        link.focus()
        assert link.evaluate("(el) => document.activeElement === el"), f"Link {section} not focusable"
        link.press("Enter")
        target = page.locator(f'[data-section="{section}"]')
        page.wait_for_function("(id) => location.hash === '#' + id", arg=target.get_attribute("id"))
        target.wait_for(state="visible")
        if section.startswith("phase2-"):
            page.wait_for_function("(el) => el.dataset.p2Rendered === 'yes'", arg=target.element_handle())
        page.wait_for_function("(link) => link.getAttribute('aria-current') === 'page'", arg=link.element_handle())
        assert page.locator("[data-section]:visible").count() == 1, f"Multiple tabs visible at once: {section}"
        _assert_viewport(page, width)
        _assert_contrast(page)


def _assert_contrast(page):
    """Sample opaque text on real computed background; not a full WCAG audit."""
    violations = page.evaluate("""() => {
      const parse = s => {
        const m = s.match(/^rgba?\\(([^)]+)\\)$/);
        if (!m) return null;
        const p = m[1].split(',').map(Number);
        return p.length >= 3 && p.every(Number.isFinite) ? p : null;
      };
      const lum = c => c.slice(0, 3).map(v => {
        v /= 255;
        return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4;
      }).reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0);
      const bad = [];
      for (const el of document.querySelectorAll('h1,h2,h3,nav a,button,label,[data-metric] p,th,td')) {
        if (!el.getClientRects().length || !el.textContent.trim()) continue;
        const st = getComputedStyle(el), fg = parse(st.color);
        if (!fg || (fg[3] !== undefined && fg[3] !== 1)) continue;
        let bg = null, ambiguous = false;
        for (let parent = el; parent; parent = parent.parentElement) {
          const ps = getComputedStyle(parent), c = parse(ps.backgroundColor);
          if (ps.backgroundImage !== 'none' || Number(ps.opacity) !== 1 || !c ||
              (c[3] !== undefined && c[3] > 0 && c[3] < 1)) {
            ambiguous = true; break;
          }
          if (c[3] === undefined || c[3] === 1) { bg = c; break; }
        }
        if (ambiguous || !bg) continue;
        const a = lum(fg), b = lum(bg), ratio = (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
        const large = parseFloat(st.fontSize) >= 24 ||
          (parseFloat(st.fontSize) >= 18.66 && Number(st.fontWeight) >= 700);
        if (ratio < (large ? 3 : 4.5)) bad.push({tag: el.tagName, ratio: ratio.toFixed(2)});
      }
      return bad.slice(0, 20);
    }""")
    assert not violations, f"Computed text contrast below WCAG AA threshold: {violations}"


def _assert_csv(page, artifacts: Path):
    control = page.get_by_role("button", name="CSV", exact=False)
    if not control.count():
        control = page.get_by_role("link", name="CSV", exact=False)
    assert control.count(), "Missing CSV export control"
    with page.expect_download() as download_info:
        control.first.click()
    download = download_info.value
    assert download.suggested_filename.lower().endswith(".csv"), "Unexpected export filename"
    with TemporaryDirectory() as tmp:
        file = Path(tmp) / "export.csv"
        download.save_as(file)
        with file.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle))
        assert rows and any(rows[0]), "CSV export has no header"
        assert all(len(row) == len(rows[0]) for row in rows), "Malformed CSV column counts"
    # Report shape only: avoid uploading exported financial records as test artifacts.
    (artifacts / "csv-check.json").write_text(
        json.dumps({"columns": len(rows[0]), "data_rows": len(rows) - 1}, indent=2) + "\n",
        encoding="utf-8")


def _timings(page) -> dict:
    timings = page.evaluate("""() => {
      const n = performance.getEntriesByType('navigation')[0];
      return {dom_content_loaded_ms: n.domContentLoadedEventEnd,
              load_ms: n.loadEventEnd,
              ready_observed_ms: performance.now()};
    }""")
    return {key: round(value, 2) for key, value in timings.items()}


def _render_error(path: Path):
    from raking.next_dashboard_data import build_view
    from raking.next_static import render_html

    view = build_view(None, now=datetime.now(timezone.utc), status="unavailable",
                      reason="staging_snapshot_invalid_or_missing")
    path.write_text(render_html(view), encoding="utf-8")


def run(site_dir: Path, artifacts: Path, chromium_executable: str | None = None):
    assert (site_dir / "index.html").is_file(), "Staging HTML not generated"
    assert (site_dir / "staging_snapshot.json").is_file(), "Staging snapshot not generated"
    artifacts.mkdir(parents=True, exist_ok=True)
    report = {"benchmark": "Local loopback HTTP; Chromium, cold browser context; no device/network emulation.",
              "target_ms": TARGET_MS, "measurements": [], "status": "failed"}
    launch = {"executable_path": chromium_executable} if chromium_executable else {}
    try:
        with sync_playwright() as p, serve(site_dir) as origin:
            browser = p.chromium.launch(**launch)
            try:
                for width, height in VIEWPORTS:
                    for scheme in ("light", "dark"):
                        label = f"{width}-{scheme}"
                        context = browser.new_context(viewport={"width": width, "height": height},
                                                      color_scheme=scheme, service_workers="block",
                                                      accept_downloads=True)
                        page, external, errors = browser_page(context, origin)
                        try:
                            page.goto(origin + "/index.html", wait_until="load")
                            page.locator("main").wait_for()
                            measurements = _timings(page)
                            report["measurements"].append(
                                {"width": width, "height": height, "scheme": scheme, **measurements,
                                 "local_target_met": measurements["ready_observed_ms"] < TARGET_MS})
                            _assert_accessible_structure(page)
                            _assert_viewport(page, width)
                            _assert_contrast(page)
                            page.screenshot(path=artifacts / f"dashboard-{label}.png", full_page=True)
                            _assert_navigation(page, width)
                            # Theme switch must change actual document UI, not merely a label.
                            initial_theme = page.locator("html").get_attribute("data-theme")
                            page.locator("#theme-toggle").click()
                            assert page.locator("html").get_attribute("data-theme") != initial_theme
                            _assert_contrast(page)
                            page.locator("#theme-toggle").click()
                            assert page.locator("html").get_attribute("data-theme") == initial_theme
                            assert not external, f"External network requested: {external}"
                            assert not errors, f"Browser errors: {errors}"
                            if width == 1280 and scheme == "light":
                                _nav(page, "signals").click()
                                page.locator('[data-section="signals"]').wait_for(state="visible")
                                _assert_csv(page, artifacts)
                                # Filtering on screen must not omit records from the full paper report.
                                signals = page.locator('[data-section="signals"]')
                                search = signals.locator('input[type="search"]').first
                                search.fill("zzzz-no-matching-paper-row-zzzz")
                                page.wait_for_function("""() => {
                                    return [...document.querySelectorAll('[data-section="signals"] .table-card')]
                                      .some(t => t.querySelector('tr[data-row][hidden]'));
                                }""")
                                # Preserve the exact Phase 1 full-report contract while
                                # additionally verifying every newly declared Phase 2 section.
                                # Phase 2 lazily builds its own selected-data tables on print.
                                phase1_rows = "main section:not([data-p2]) tr[data-row]"
                                print_rows = page.locator(phase1_rows).count()
                                visible_before_print = page.locator(phase1_rows + ":visible").count()
                                planned_sections = page.locator("main section[data-section]").count()
                                page.emulate_media(media="print")
                                assert page.get_by_role("main").is_visible(), "Main hidden in print"
                                page.wait_for_function("n => [...document.querySelectorAll('[data-section]')].filter(e => e.getBoundingClientRect().height>0).length === n", arg=planned_sections)
                                assert page.locator("[data-section]:visible").count() == planned_sections, "Print omits declared sections"
                                page.wait_for_function("""expected => [...document.querySelectorAll('main section:not([data-p2]) tr[data-row]')]
                                    .filter(row => !row.hidden && row.getBoundingClientRect().height > 0).length === expected
                                    """, arg=print_rows)
                                assert page.locator(phase1_rows + ":visible").count() == print_rows, "Print omits filtered rows"
                                page.pdf(path=artifacts / "print-preview.pdf", format="A4", print_background=True)
                                page.emulate_media(media="screen")
                                page.wait_for_function("""expected => [...document.querySelectorAll('[data-section]')]
                                    .filter(section => !section.hidden && section.getBoundingClientRect().height > 0).length === expected
                                    """, arg=1)
                                signals.wait_for(state="visible")
                                page.wait_for_function("""expected => [...document.querySelectorAll('main section:not([data-p2]) tr[data-row]')]
                                    .filter(row => row.getBoundingClientRect().height > 0).length === expected
                                    """, arg=visible_before_print)
                                assert search.input_value() == "zzzz-no-matching-paper-row-zzzz"
                                assert not external and not errors, "Export triggered external network or browser error"
                        except Exception:
                            page.screenshot(path=artifacts / f"failed-{label}.png", full_page=True)
                            raise
                        finally:
                            context.close()
                with TemporaryDirectory() as tmp:
                    path = Path(tmp)
                    _render_error(path / "index.html")
                    with serve(path) as error_origin:
                        context = browser.new_context(viewport={"width": 360, "height": 800}, service_workers="block")
                        page, external, errors = browser_page(context, error_origin)
                        try:
                            page.goto(error_origin + "/index.html", wait_until="load")
                            banner = page.locator('.banner[data-status="unavailable"]')
                            assert banner.is_visible() and banner.inner_text().strip(), "Missing unavailable banner"
                            _assert_viewport(page, 360)
                            assert not external and not errors
                            page.screenshot(path=artifacts / "error-state-360.png", full_page=True)
                        finally:
                            context.close()
            finally:
                browser.close()
        report["status"] = "passed"
    finally:
        (artifacts / "performance.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site-dir", type=Path, default=Path("docs/next"))
    parser.add_argument("--artifacts-dir", type=Path, default=Path("browser-artifacts"))
    parser.add_argument("--chromium-executable", help="Optional local Chromium executable")
    args = parser.parse_args()
    run(args.site_dir.resolve(), args.artifacts_dir.resolve(), args.chromium_executable)


if __name__ == "__main__":
    main()
