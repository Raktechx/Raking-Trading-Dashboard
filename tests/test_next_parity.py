"""Actual renderers must expose the same canonical values, not recalculate."""
from datetime import datetime
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from raking.next_dashboard_data import load_view
from raking.next_static import render_html
from raking.staging_snapshot import read_staging_snapshot


ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "docs/next/staging_snapshot.json"


@pytest.fixture(autouse=True)
def restore_main_module():
    """AppTest installs a script __main__; restore before multiprocessing tests."""
    previous = sys.modules["__main__"]
    try:
        yield
    finally:
        sys.modules["__main__"] = previous


def display(value):
    """Canonical display convention shared by both renderers."""
    return "Unavailable" if value is None else str(value)


class StaticValues(HTMLParser):
    """Extract actual rendered metric text and table cells in document order."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.sections = []
        self.metrics = []
        self.tables = []
        self.metric = None
        self.capture = None
        self.parts = []
        self.row = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "section" and "data-section" in attrs:
            self.sections.append(attrs["data-section"])
        if tag == "article" and "data-metric" in attrs:
            self.metric = attrs["data-metric"]
        if tag == "p" and attrs.get("class") == "metric-value":
            self.capture = "metric"
        if tag == "table":
            self.tables.append([])
        if tag == "tr":
            self.row = []
        if tag in ("th", "td"):
            self.capture = "cell"
        if self.capture:
            self.parts = []

    def handle_data(self, data):
        if self.capture:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "p" and self.capture == "metric":
            self.metrics.append((self.metric, "".join(self.parts)))
            self.capture = None
        if tag in ("th", "td") and self.capture == "cell":
            self.row.append("".join(self.parts))
            self.capture = None
        if tag == "tr":
            self.tables[-1].append(self.row)
            self.row = None


def test_actual_staged_renderers_have_identical_values():
    snapshot = read_staging_snapshot(SNAPSHOT)
    now = datetime.fromisoformat(snapshot["generated_at"])
    view = load_view(SNAPSHOT, now=now, research_dir=ROOT / "docs/research")
    static = StaticValues()
    # Exercise rendered HTML, not implementation internals. The committed pair
    # is compared separately to catch mismatched source/model generation.
    static.feed(render_html(view))
    expected_metrics = [(m["label"], display(m["value"])) for s in view["sections"] for m in s["metrics"]]
    assert static.sections == [s["id"] for s in view["sections"]]
    assert static.metrics == expected_metrics
    expected_tables = [[t["columns"]] + [[display(v) for v in row] for row in t["rows"]]
                       for s in view["sections"] for t in s["tables"]]
    assert static.tables == expected_tables
    script = f"""
from datetime import datetime
from pathlib import Path
from raking.next_dashboard_data import load_view
from raking.next_streamlit import render_view
view = load_view(Path({str(SNAPSHOT)!r}), now=datetime.fromisoformat({now.isoformat()!r}), research_dir=Path({str(ROOT / 'docs/research')!r}))
render_view(view)
"""
    rendered = AppTest.from_string(script, default_timeout=60).run()
    assert not rendered.exception
    assert [(m.label, m.value) for m in rendered.metric] == expected_metrics
    # Streamlit additionally shows each chart's exact underlying values in
    # a dataframe inside an expander. Compare those separately as numerics.
    chart_frames = [f for f in rendered.dataframe if list(f.value.columns) == ["label", "value"]]
    expected_charts = [c for section in view["sections"] for c in section["charts"]]
    assert len(chart_frames) == len(expected_charts)
    for frame, chart in zip(chart_frames, expected_charts, strict=True):
        assert frame.value["label"].tolist() == [p["label"] for p in chart["points"]]
        assert frame.value["value"].tolist() == [p["value"] for p in chart["points"]]
    table_frames = [f for f in rendered.dataframe if list(f.value.columns) != ["label", "value"]]
    # Native Streamlit deliberately renders a clear empty-state instead of an empty dataframe.
    empty_count = sum(len(table) == 1 for table in expected_tables)
    assert sum("No records supplied for this table." in i.value for i in rendered.info) == empty_count
    expected_tables = [table for table in expected_tables if len(table) > 1]
    assert len(table_frames) == len(expected_tables)
    # Streamlit may safely prefix formula-looking text; numeric cells must be
    # unchanged, and only the explicit protective apostrophe is normalized.
    for frame, expected in zip(table_frames, expected_tables, strict=True):
        assert list(frame.value.columns) == expected[0]
        actual = frame.value.astype(str).values.tolist()
        for got, want in zip(actual, expected[1:], strict=True):
            assert [v[1:] if v.startswith("'") and v[1:] == w else v
                    for v, w in zip(got, want, strict=True)] == want


def test_committed_pair_matches_exact_source():
    snapshot = read_staging_snapshot(SNAPSHOT)
    html = (SNAPSHOT.parent / "index.html").read_text()
    assert snapshot["content_sha256"] in html
    view = load_view(SNAPSHOT, now=datetime.fromisoformat(snapshot["generated_at"]), research_dir=ROOT / "docs/research")
    # Research aggregates are updated independently by the weekly bot; the
    # committed preview may predate that update. The immutable ledger metrics
    # must still agree with its beside-it validated snapshot.
    committed = StaticValues()
    committed.feed(html)
    assert committed.metrics == [(m["label"], display(m["value"]))
                                 for s in view["sections"] for m in s["metrics"]]
