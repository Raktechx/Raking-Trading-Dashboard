"""Staging static view renders safely, offline, and with visible data provenance."""
from html.parser import HTMLParser

from raking.next_static import get_tokens, render_html


def _view():
    return {
        "meta": {"status": "stale", "reason": "<script>alert(9)</script>",
                 "source_observed_at": "2026-01-01T00:00:00+00:00", "generated_at": "2026-01-02T00:00:00+00:00"},
        "sections": [{
            "id": "today", "title": "<Today>", "description": "Paper", "notes": ["Missing"],
            "metrics": [{"label": "Rows", "value": 3, "detail": "Observed"}],
            "tables": [{"title": "Signals", "columns": ["Group", "Symbol", "Net"],
                        "rows": [["STOCK", '=HYPERLINK("unsafe")', None], ["INDEX", "<img>", -3]]}],
            "charts": [{"title": "Net", "points": [{"label": "Index", "value": -3}, {"label": "Stock", "value": None}]}]
        }]
    }


class _Parse(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def test_safe_static_markup_controls_and_provenance():
    result = render_html(_view())
    assert "<script>alert(9)</script>" not in result
    assert "&lt;script&gt;alert(9)&lt;/script&gt;" in result
    assert "&lt;img&gt;" in result
    assert 'data-observed="2026-01-01T00:00:00+00:00"' in result
    assert '15*60*1000' in result
    assert 'checkFreshness' in result
    assert 'data-section="today"' in result
    assert 'data-metric="Rows"' in result
    assert 'data-null="true">Unavailable' in result
    assert 'class="csv">Export CSV' in result
    assert 'csvCell' in result
    assert 'filter' in result
    assert 'negative' in result
    assert 'data-status="stale"' in result
    assert 'href="#section-0"' in result
    parser = _Parse()
    parser.feed(result)
    assert sum(tag == "script" for tag, _ in parser.tags) == 1
    assert all(not attrs.get("src") and not attrs.get("href", "").startswith("http")
               for _, attrs in parser.tags)


def test_empty_view():
    result = render_html({})
    assert 'Dashboard data unavailable.' in result
    assert 'data-status="unavailable"' in result


def _luminance(hex_color):
    components = [int(hex_color[i:i+2], 16) / 255 for i in (1, 3, 5)]
    linear = [v/12.92 if v <= 0.04045 else ((v+.055)/1.055)**2.4 for v in components]
    return sum(v*w for v, w in zip(linear, (.2126, .7152, .0722)))


def test_text_palette_aa():
    tokens = get_tokens()
    for theme in ("dark", "light"):
        colors = tokens[theme]
        for bg in ("surface", "background"):
            for text in ("text", "muted", "accent", "warning", "danger", "success"):
                a, b = sorted([_luminance(colors[text]), _luminance(colors[bg])])
                assert (b+.05)/(a+.05) >= 4.5, (theme, bg, text)

def test_ok_without_current_source_is_not_current():
    view = _view()
    view["meta"].update(status="ok", freshness="current")
    assert 'data-status="current" data-read-status="ok"' in render_html(view)
    view["meta"]["freshness"] = "unknown"
    assert 'data-status="unknown" data-read-status="ok"' in render_html(view)
    view["meta"].update(status="error", freshness="current")
    assert 'data-status="error" data-read-status="error"' in render_html(view)
