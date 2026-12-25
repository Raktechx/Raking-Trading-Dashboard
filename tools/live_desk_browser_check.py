"""Offline Playwright evidence for owner-approved Design D at 360/390/768/1280."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from raking.live_desk_data import build_live_model
from raking.live_desk_html import render_live_desk
from raking.staging_snapshot import build_staging_snapshot
from tools.next_browser_check import serve, browser_page, _assert_viewport

WIDTHS = (360, 390, 768, 1280)


def fixture_html():
    """Synthetic screenshot only, conspicuously marked TEST FIXTURE, never stored in docs."""
    now = datetime(2026, 12, 24, 5, 15, tzinfo=timezone.utc)
    raw = dict(id="a", index="NIFTY", group="INDEX", side="CE", day="2026-12-24",
               signal_time="10:20", result="OPEN", expiry="2026-12-31", opt_entry=100,
               opt_sl=90, opt_tp=140, option="NIFTY 26000 CE", strike=26000, lot_size=65,
               grade="A", score=82, ltp=110, ltp_time="10:44", sent_tg=True)
    health = dict(market_closed=False, cycle_finished_at=now.isoformat(), last_scan_at=now.isoformat(),
                  components={"scan": "ok"}, sources={k: dict(status="ok",last_recorded_check=now.isoformat())
                  for k in ("NIFTY","BANKNIFTY","SENSEX","STOCKS")})
    checks = {"checked_at":now.isoformat(),"observed_at":now.isoformat(),"indexes":{}}
    for index,met in (("NIFTY",1),("BANKNIFTY",5),("SENSEX",3)):
        names=("Trend (VWAP + EMA20/50)","ATM long build-up","Put writing","Range high break","Volume > 20-candle avg","Wide opening range (ATR)")
        conditions=[{"name":name,"met":i<met,"measured_atr":(.50 if i<met else .30) if i==5 else None,
                     "threshold_atr":.43 if i==5 else None} for i,name in enumerate(names)]
        checks["indexes"][index]={"bar_time_ist":"10:40","sides":{"CE":conditions,"PE":[]}}
    snapshot = build_staging_snapshot({"a":raw},generated_at=now,source_observed_at=now,health=health,index_checks=checks)
    model = build_live_model(snapshot,{"a":raw},{},{"content_sha256":"b"*64,"packages":{}},now=now)
    return render_live_desk(model).replace("STAGING · PAPER ONLY","TEST FIXTURE · SYNTHETIC VALUES"),now


def closed_fixture_html(now, *, prior_scan):
    """Synthetic closed status, with or without actual same-session scan evidence."""
    scan = now - timedelta(days=1) if prior_scan else now - timedelta(hours=1)
    health = dict(market_closed=True, cycle_finished_at=now.isoformat(), last_scan_at=scan.isoformat(),
                  components={"scan": "ok"}, sources={k: dict(status="market_closed",last_recorded_check=now.isoformat())
                  for k in ("NIFTY","BANKNIFTY","SENSEX","STOCKS")})
    snapshot = build_staging_snapshot({},generated_at=now,source_observed_at=now,health=health)
    model = build_live_model(snapshot,{}, {},{"content_sha256":"b"*64,"packages":{}},now=now)
    return render_live_desk(model).replace("STAGING · PAPER ONLY","TEST FIXTURE · SYNTHETIC VALUES")


def run(site_dir: Path, artifacts: Path):
    source=site_dir/"live-desk.html"
    assert source.is_file(),"Live Desk staging HTML missing"
    artifacts.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory() as tmp:
        directory=Path(tmp)
        (directory/"live-desk.html").write_bytes(source.read_bytes())
        fixture,now=fixture_html()
        (directory/"fixture.html").write_text(fixture,encoding="utf-8")
        for name, prior in (("prior-scan",True),("same-session-close",False)):
            (directory/f"{name}.html").write_text(closed_fixture_html(now,prior_scan=prior),encoding="utf-8")
        with serve(directory) as origin, sync_playwright() as p:
            browser=p.chromium.launch(headless=True)
            for width in WIDTHS:
                context=browser.new_context(viewport={"width":width,"height":850},device_scale_factor=1)
                page,external,errors=browser_page(context,origin)
                page.goto(origin+"/live-desk.html",wait_until="load")
                assert page.get_by_role("heading",name="ACT NOW").is_visible()
                assert page.locator("nav.bottom a").count()==4
                assert page.locator(".group.act").is_visible()
                _assert_viewport(page,width)
                page.screenshot(path=str(artifacts/f"live-desk-{width}.png"),full_page=False)
                page.screenshot(path=str(artifacts/f"live-desk-full-{width}.png"),full_page=True)
                for tab in ("trades","review","more","live"):
                    page.locator(f'nav.bottom a[href="#{tab}"]').click()
                    assert page.locator(f"#{tab}").is_visible()
                    _assert_viewport(page,width)
                    if tab=="review":
                        for sub in ("reports","filters","playbook","journal"):
                            page.locator(f'[data-review="{sub}"]').click()
                            assert page.locator(f'[data-review-panel="{sub}"]').is_visible()
                        page.screenshot(path=str(artifacts/f"live-desk-journal-{width}.png"),full_page=True)
                        date_buttons=page.locator('[data-journal-date]')
                        if date_buttons.count():
                            date_buttons.first.click()
                            assert page.locator('[data-journal-detail]:visible').count()==1
                context.close()
                assert not external and not errors, (width,external,errors)
                context=browser.new_context(viewport={"width":width,"height":850},device_scale_factor=1)
                page,external,errors=browser_page(context,origin)
                page.clock.install(time=now)
                page.goto(origin+"/fixture.html",wait_until="load")
                assert page.locator('#market-state').inner_text()=="MARKET OPEN"
                assert page.locator(".signal").is_visible()
                assert page.locator(".marker").is_visible()
                assert page.locator("#today-metrics").is_visible()
                assert not page.locator("#today-stale").is_visible()
                _assert_viewport(page,width)
                page.screenshot(path=str(artifacts/f"design-test-fixture-{width}.png"),full_page=False)
                page.screenshot(path=str(artifacts/f"design-test-fixture-full-{width}.png"),full_page=True)
                page.clock.fast_forward(181_000)
                assert page.locator('#market-state').inner_text()=="DATA MAY BE OLD"
                assert not page.locator(".signal").is_visible()
                assert not page.locator(".marker").is_visible()
                assert not page.locator("#today-metrics").is_visible()
                assert "may be old" in page.locator("#today-stale").inner_text()
                page.goto(origin+"/prior-scan.html",wait_until="load")
                assert page.locator("#market-state").inner_text()=="MARKET CLOSED"
                assert not page.locator("#today-metrics").is_visible()
                assert "No scan recorded today" in page.locator("#today-stale").inner_text()
                page.goto(origin+"/same-session-close.html",wait_until="load")
                assert page.locator("#market-state").inner_text()=="MARKET CLOSED"
                assert page.locator("#today-metrics").is_visible()
                assert "₹0" in page.locator("#today-metrics").inner_text()
                assert not external and not errors
                context.close()
            browser.close()
    print("Design D: closed/current view, nav, 360/390/768/1280, synthetic active/stale and zero external requests verified.")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site-dir",type=Path,default=Path("docs/next"))
    parser.add_argument("--artifacts-dir",type=Path,default=Path("browser-artifacts/live-desk"))
    args=parser.parse_args()
    run(args.site_dir,args.artifacts_dir)


if __name__=="__main__":
    main()
