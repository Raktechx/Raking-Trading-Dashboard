"""Presentation-only release safety. All network calls are mocked."""
from datetime import datetime, timezone
import hashlib
import base64
from pathlib import Path
import re

import pytest

from raking import live_dashboard as route
from raking.live_pages_release import stage
from raking.next_dashboard_data import build_view
from raking.next_static import render_html
from raking.next_release import build_pair
from test_next_release import fixture_root

ROOT = Path(__file__).resolve().parents[1]


def test_existing_root_routes_and_hash_pinned_script():
    page = route.route_html()
    script = re.search(r"<script>(.*?)</script>", page, re.S).group(1)
    assert base64.b64encode(hashlib.sha256(script.encode()).digest()).decode() in page
    assert "./next/#" in script and "./legacy.html" in page
    assert "Object.hasOwn" in script and "location.replace" in script
    assert (ROOT / "app.py").read_text().endswith("main(live=True)\n")
    assert "def load_signals()" in (ROOT / "app_legacy.py").read_text()


def test_live_pair_requires_matched_source_without_overwriting_old(tmp_path):
    root = fixture_root(tmp_path)
    now = datetime(2026, 12, 24, 6, tzinfo=timezone.utc)
    html, data = build_pair(root, now=now)
    before = html.read_bytes(), data.read_bytes()
    with pytest.raises(ValueError, match="matched source observation"):
        build_pair(root, now=now, live=True)
    assert before == (html.read_bytes(), data.read_bytes())
    assert (root / "docs/index.html").read_text() == "legacy untouched"


def test_paired_fetch_immutable_and_local_fallback(monkeypatch):
    captured = ROOT / "docs/next"
    sha = "c" * 40
    calls = []
    def fake_get(session, url, *, limit, accept):
        calls.append(url)
        if url == route.API:
            return sha.encode()
        assert url.startswith(route.RAW.format(sha, ""))
        return (captured / url.rsplit("/", 1)[-1]).read_bytes()

    monkeypatch.setattr(route, "_get", fake_get)
    revision, first, second = route.fetch_pair()
    assert revision == sha and (first, second) == route.read_pair(captured)
    assert calls == [route.API, *(route.RAW.format(sha, name) for name in route.PAIR)]
    monkeypatch.setattr(route, "_get", lambda *a, **kw: b"main")
    with pytest.raises(ValueError, match="revision"):
        route.fetch_pair()


def test_live_render_preserves_model_and_staging_default():
    first, phase = route.read_pair(ROOT / "docs/next")
    now = datetime.fromisoformat(first["generated_at"])
    view = build_view(first, now=now, research_dir=ROOT / "docs/research")
    live = render_html(view, phase2=phase, live=True)
    staging = render_html(view, phase2=phase)
    assert "Refresh data" in live and "Original dashboard" in live
    assert "Staging preview only" in staging and "Refresh data" not in staging
    assert "no order execution" in live
    assert "id=\"refresh-live\"" not in render_html(view, phase2=phase, live=True, include_manifest=False)
    assert live.count("data-metric=") == staging.count("data-metric=")


def test_public_release_refuses_existing_destination(tmp_path):
    with pytest.raises(FileExistsError):
        stage(ROOT, tmp_path, now=datetime.now(timezone.utc))


def test_actual_streamlit_entrypoint_public_pair_and_fallback(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from raking import next_streamlit
    first, phase = route.read_pair(ROOT / "docs/next")
    next_streamlit._remote_pair.clear()
    monkeypatch.setattr(route, "fetch_pair", lambda: ("c" * 40, first, phase))
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=45).run()
    assert not app.exception
    assert app.title[0].value == "Raking Trading Dashboard"
    assert any("Public repository revision" in c.value for c in app.caption)
    next_streamlit._remote_pair.clear()
    def fail():
        raise OSError("mock public source unavailable")
    monkeypatch.setattr(route, "fetch_pair", fail)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=45).run()
    assert not app.exception
    assert any("bundled capture" in w.value for w in app.warning)
    next_streamlit._remote_pair.clear()
