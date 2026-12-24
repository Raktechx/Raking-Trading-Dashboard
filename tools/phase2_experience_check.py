"""Real Chromium stage-only PWA/experience and throttled first-paint checks."""
from __future__ import annotations

import argparse
import contextlib
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil

from playwright.sync_api import sync_playwright

from tools.next_browser_check import serve, browser_page, _assert_viewport, _assert_contrast

VIEWPORTS = ((360, 800), (768, 1024), (1280, 900))
FCP_LIMIT_MS = 1500
HTML_LIMIT_BYTES = 4 * 1024 * 1024
ZIP_LIMIT_BYTES = 1024 * 1024
SHELL_FILES = {"index.html", "manifest.webmanifest", "icon-192.png", "icon-512.png", "service-worker.js"}
CACHED_FILES = SHELL_FILES - {"service-worker.js"} | {"staging_snapshot.json", "phase2_snapshot.json"}


def _navigate_all(page, width, artifacts):
    ids = page.locator("main section[data-section]").evaluate_all("els=>els.map(x=>({id:x.id,name:x.dataset.section}))")
    assert ids, "Missing stage sections"
    for row in ids:
        section = page.locator(f'#{row["id"]}')
        page.locator(f'#dashboard-nav a[href="#{row["id"]}"]').click()
        section.wait_for(state="visible")
        if row["name"].startswith("phase2-"):
            page.wait_for_function("(el) => el.dataset.p2Rendered === 'yes'", arg=section.element_handle())
        assert page.locator('main section[data-section]:visible').count() == 1
        _assert_viewport(page, width)
        _assert_contrast(page)
        page.screenshot(path=str(artifacts / f'{width}-{row["name"]}.png'))
    return [row["name"] for row in ids]


def _exercise_controls(page):
    dark = page.locator('#p2-theme')
    dark.select_option('dark')
    assert page.locator('html').get_attribute('data-theme') == 'dark'
    dark.select_option('light')
    assert page.locator('html').get_attribute('data-theme') == 'light'
    dark.select_option('auto')
    page.locator('#p2-density').select_option('compact')
    assert page.locator('html').get_attribute('data-p2-density') == 'compact'
    page.locator('#p2-large').check()
    assert page.locator('html').get_attribute('data-p2-large') == 'true'
    _assert_viewport(page, 360)
    page.locator('#p2-large').uncheck()
    page.locator('#p2-density').select_option('comfortable')
    page.locator('h1').click()
    page.keyboard.press('Alt+s')
    assert page.locator('#p2-global-search').evaluate('(el)=>el===document.activeElement')
    page.locator('#p2-global-search').fill('NIFTY')
    page.locator('#p2-search-results button').first.wait_for()
    assert page.locator('#p2-search-results button').count() > 0
    page.locator('#p2-search-results button').first.click()
    target_hash = page.evaluate('location.hash')
    page.locator('#p2-save-view').click()
    page.locator('#dashboard-nav a').last.click()
    page.locator('#p2-restore-view').click()
    page.wait_for_function('(h)=>location.hash===h', arg=target_hash)
    page.reload(wait_until='domcontentloaded')
    page.locator('#p2-restore-view').wait_for()
    assert page.locator('#p2-restore-view').is_enabled()
    page.locator('#p2-clear-view').click()
    assert not page.locator('#p2-restore-view').is_enabled()
    # The current daily report can be printed without unrelated historical
    # sections; the ordinary Phase-1 print action remains unchanged.
    page.evaluate("document.documentElement.dataset.p2Print='today'")
    page.emulate_media(media='print')
    assert page.locator('main section[data-section=today]:visible').count() == 1
    assert page.locator('main section[data-section]:visible').count() == 1
    page.emulate_media(media='screen')
    page.evaluate("delete document.documentElement.dataset.p2Print")
    for link in page.locator('#dashboard-nav a').all():
        link.click()
        buttons = page.locator('.table-card:visible .p2-json-export')
        if buttons.count():
            card = page.locator('.table-card:visible').first
            count = card.locator('tbody tr[data-row]:visible').count()
            with page.expect_download() as download:
                buttons.first.click()
            record = json.loads(Path(download.value.path()).read_text(encoding='utf-8'))
            assert set(record) == {'columns','rows'} and len(record['rows']) == count
            break
    else:
        raise AssertionError('No JSON-exportable table')
    assert page.locator('main .card .p2-freshness').count() > 0


def _throttled_fcp(browser, origin):
    # Fresh Chromium context; 4 Mbps down / 1 Mbps up, 100 ms network latency,
    # 4x CPU slowdown. This is a reproducible emulated environment, not a
    # physical-phone or production-host latency claim.
    context = browser.new_context(viewport={'width':360,'height':800}, is_mobile=True,
                                  has_touch=True, device_scale_factor=2, service_workers='block')
    page, external, errors = browser_page(context, origin)
    cdp = context.new_cdp_session(page)
    cdp.send('Network.enable')
    cdp.send('Network.setCacheDisabled', {'cacheDisabled':True})
    cdp.send('Network.emulateNetworkConditions', {'offline':False,'latency':100,
        'downloadThroughput':4_000_000/8,'uploadThroughput':1_000_000/8,'connectionType':'cellular4g'})
    cdp.send('Emulation.setCPUThrottlingRate', {'rate':4})
    page.goto(origin+'/next/', wait_until='domcontentloaded', timeout=90000)
    page.wait_for_function("() => performance.getEntriesByName('first-contentful-paint').length>0", timeout=20000)
    fcp = page.evaluate("performance.getEntriesByName('first-contentful-paint')[0].startTime")
    assert not external and not errors, f'Unexpected request or runtime error: {external} {errors}'
    context.close()
    return fcp


def _pwa(browser, origin):
    context = browser.new_context(viewport={'width':360,'height':800}, service_workers='allow')
    page, external, errors = browser_page(context, origin)
    page.goto(origin+'/next/',wait_until='domcontentloaded')
    page.wait_for_function('() => Boolean(navigator.serviceWorker.controller)', timeout=30000)
    entries = page.evaluate("""async()=>{const result=[];for(const name of await caches.keys()){
      for(const key of await (await caches.open(name)).keys())result.push(new URL(key.url).pathname);
    }return result.sort();}""")
    assert '/next/index.html' in entries
    assert all(path.startswith('/next/') and path.split('/')[-1] in CACHED_FILES for path in entries), 'Non-stage cache entry'
    assert {'/next/'+f for f in SHELL_FILES-{'service-worker.js'}}.issubset(set(entries))
    context.set_offline(True)
    page.reload(wait_until='domcontentloaded')
    page.locator('#p2-network-status').wait_for()
    assert 'Offline' in page.locator('#p2-network-status').inner_text()
    assert page.locator('main section[data-section]').count() > 0
    context.set_offline(False)
    assert not external and not errors, f'Unexpected request or runtime error: {external} {errors}'
    context.close()
    return entries


def run(site_dir: Path, artifacts: Path, chromium_executable: str | None = None) -> dict:
    """Test exact stage artifacts in a local isolated /next/ scope; write evidence."""
    artifacts.mkdir(parents=True, exist_ok=True)
    html = (site_dir / 'index.html').read_bytes()
    zipped = gzip.compress(html, compresslevel=6)
    report = {'status':'failed','html_bytes':len(html),'html_cap_bytes':HTML_LIMIT_BYTES,
              'gzip_bytes':len(zipped),'gzip_cap_bytes':ZIP_LIMIT_BYTES,
              'fcp_target_ms':FCP_LIMIT_MS,'profile':'4 Mbps down, 1 Mbps up, 100 ms latency, CPU 4x, 360x800',
              'fcp_ms':None,'viewports':[], 'cached_paths':[]}
    try:
        assert SHELL_FILES.issubset({p.name for p in site_dir.iterdir()}), 'PWA shell assets missing'
        assert len(html) <= HTML_LIMIT_BYTES and len(zipped) <= ZIP_LIMIT_BYTES, 'Stage HTML bundle budget exceeded'
        with TemporaryDirectory(prefix='p2-experience-') as directory:
            root=Path(directory)
            # Only copy named public PWA files into the temporary local server.
            (root/'next').mkdir()
            for name in SHELL_FILES | CACHED_FILES:
                source=site_dir/name
                if source.is_file() and not source.is_symlink():
                    shutil.copyfile(source, root/'next'/name)
            with serve(root) as origin, sync_playwright() as playwright:
                kwargs={'executable_path':chromium_executable} if chromium_executable else {}
                browser=playwright.chromium.launch(**kwargs)
                try:
                    for width,height in VIEWPORTS:
                        context=browser.new_context(viewport={'width':width,'height':height},service_workers='block',accept_downloads=True)
                        page,external,errors=browser_page(context,origin)
                        page.goto(origin+'/next/',wait_until='domcontentloaded')
                        page.locator('#p2-global-search').wait_for()
                        pages=_navigate_all(page,width,artifacts)
                        if width==360:_exercise_controls(page)
                        assert not external and not errors, f'Unexpected request or runtime error: {external} {errors}'
                        report['viewports'].append({'width':width,'height':height,'sections':pages})
                        context.close()
                    report['fcp_ms']=_throttled_fcp(browser,origin)
                    report['cached_paths']=_pwa(browser,origin)
                    assert report['fcp_ms']<FCP_LIMIT_MS, 'Throttled first contentful paint budget exceeded'
                finally:
                    with contextlib.suppress(Exception):browser.close()
        report['status']='passed'
    finally:
        (artifacts/'phase2-experience.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return report


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site-dir',type=Path,default=Path('docs/next'))
    parser.add_argument('--artifacts-dir',type=Path,default=Path('phase2-browser-artifacts'))
    parser.add_argument('--chromium-executable')
    args=parser.parse_args()
    print(json.dumps(run(args.site_dir.resolve(),args.artifacts_dir.resolve(),args.chromium_executable),indent=2))


if __name__=='__main__':main()
