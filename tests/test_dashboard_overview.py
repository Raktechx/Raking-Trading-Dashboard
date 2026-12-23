"""Compare the rendered HTML and Streamlit Overview for the same snapshot."""
import sys
from copy import deepcopy
from datetime import datetime, timezone
from html import escape

import pytest
from streamlit.testing.v1 import AppTest

from raking.dashboard_data import build_dashboard_view, load_dashboard_snapshot, overview_rows
from raking.dashboard_static import render_static_page
from raking.snapshot import build_snapshot


def _app(view):
    from raking.dashboard_streamlit import _overview, _status_banner

    _status_banner(view)
    if view["status"] != "unavailable":
        _overview(view)


def _run_app(view):
    # Streamlit installs its temporary script as __main__. Restore pytest's
    # entry point so later multiprocessing spawn tests do not execute it.
    previous_main = sys.modules["__main__"]
    try:
        return AppTest.from_function(_app, args=(view,)).run()
    finally:
        sys.modules["__main__"] = previous_main


def test_app_test_restores_main_module():
    previous_main = sys.modules["__main__"]
    app = _run_app({"status": "ok", "today": {"count": 0, "signals": []}})
    assert not app.exception
    assert sys.modules["__main__"] is previous_main


def compare(view, eligible, blocked, explanation):
    before = deepcopy(view)
    page = render_static_page(view).split("id='panel-overview'")[1].split("</section>")[0]
    app = _run_app(view)
    assert not app.exception
    metrics = {m.label: m.value for m in app.metric}
    for label, expected in [("Today's signals", eligible), ("Blocked today", blocked)]:
        assert metrics[label] == str(expected)
        assert f"{escape(label)}</div><div class='value'>{expected}</div>" in page
    assert escape(explanation) in page
    assert app.text[-1].value == explanation
    assert view == before
    return page, app


@pytest.mark.parametrize("reasons,expected,blocked,description", [
    ([], 0, 0, "No eligible signals are recorded for this snapshot date."),
    ([" b ", "a", "b", "c"], 0, 4, "No eligible signals today; 4 blocked: b (2), a (1), c (1)."),
    ([None, "", "  ", "<bad>"], 3, 1, "3 eligible signals today; 1 blocked: <bad> (1)."),
    ([None], 1, 0, "1 eligible signal today."),
    ([None, "x"], 1, 1, "1 eligible signal today; 1 blocked: x (1)."),
])
def test_overview_parity(reasons, expected, blocked, description):
    rows = [{"symbol": f"ROW{i}", "block_reason": r} for i, r in enumerate(reasons)]
    view = {"status": "ok", "today": {"signals": rows, "count": len(rows)}}
    page, app = compare(view, expected, blocked, description)
    assert "<bad>" not in page
    assert expected + blocked == len(rows)
    assert len(app.dataframe) == int(expected > 0)
    if expected:
        assert list(app.dataframe[0].value["Symbol"]) == [f"ROW{i}" for i in range(expected)]
    for i in range(len(rows)):
        assert (f"ROW{i}" in page) == (i < expected)


@pytest.mark.parametrize("today", [
    None, {}, "bad", {"count": 0, "signals": {}}, {"count": 1, "signals": []},
    {"count": True, "signals": [{}]}, {"count": 1.0, "signals": [{}]},
    {"count": 1, "signals": [None]}, {"count": 1, "signals": [{"block_reason": False}]},
    {"count": 1, "signals": [{}]},
])
def test_invalid_breakdown_is_never_zero(today):
    compare({"status": "ok", "today": today}, "Unavailable", "Unavailable",
            "Signal breakdown unavailable for this snapshot.")


def test_stale_mixed_versions_and_prior_date():
    rows = {}
    for key, version, day in [("A", "v1", "23"), ("B", "v2", "23"), ("C", "v1", "22")]:
        rows[key] = dict(id=key, index="NIFTY", group="INDEX", side="CE", signal_time="10:00",
                         day="2026-12-" + day, result="OPEN", rules_version=version)
    snapshot = build_snapshot(rows, rules_version="v2", generated_at="2026-12-23T10:00:00Z", sequence=1)
    view = build_dashboard_view(snapshot, now=datetime(2026, 12, 23, 11, tzinfo=timezone.utc))
    assert "Stale snapshot" in render_static_page(view)
    _, app = compare(view, 2, 0, "2 eligible signals today.")
    assert app.warning
    assert set(app.dataframe[0].value["Rules version"]) == {"v1", "v2"}


@pytest.mark.parametrize("payload", [None, "{", "{}"])
def test_missing_or_corrupt_snapshot(tmp_path, payload):
    path = tmp_path / "snapshot.json"
    if payload is not None:
        path.write_text(payload, encoding="utf-8")
    view = load_dashboard_snapshot(path)
    assert overview_rows(view["today"]).eligible_count is None
    assert "Dashboard unavailable" in render_static_page(view)
    app = _run_app(view)
    assert not app.exception and app.error and not app.metric


@pytest.mark.parametrize("eligible,blocked", [(0, 0), (1, 0), (0, 7), (2, 3)])
def test_open_signal_counts_and_identity(eligible, blocked):
    rows = {}
    for i in range(eligible + blocked):
        key = f"row{i}"
        rows[key] = dict(id=key, index="NIFTY", group="STOCK", day="2026-12-22", result="OPEN",
                         symbol=f"SYM{i}", block_reason="filtered" if i >= eligible else None)
    snapshot = build_snapshot(rows, rules_version="v2", generated_at="2026-12-23T10:00:00Z", sequence=1)
    now = datetime(2026, 12, 23, 10, 12, tzinfo=timezone.utc)
    page = render_static_page(build_dashboard_view(snapshot, now=now, stale_after_minutes=15))
    view = build_dashboard_view(snapshot, now=now, stale_after_minutes=10)
    app = _run_app(view)
    assert not app.exception and app.warning
    assert "Snapshot current at page build" in page and "stale after 15 minutes" in page
    captions = " ".join(c.value for c in app.caption)
    assert "stale after 10 minutes" in captions
    assert snapshot["snapshot_id"] in page and snapshot["snapshot_id"] in app.text[0].value
    for label in ["2026-12-23 15:30:00 IST", f"{eligible + blocked} total OPEN signals · {blocked} blocked"]:
        assert label in page and label in captions
    assert {m.label: m.value for m in app.metric}["Eligible open signals"] == str(eligible)
    assert f"Eligible open signals</div><div class='value'>{eligible}</div>" in page
    section = page.split("<h3>Eligible open signals</h3>")[1].split("</section>")[0]
    for i in range(eligible + blocked):
        assert (f"SYM{i}" in section) == (i < eligible)
    if eligible:
        assert list(app.dataframe[0].value["Symbol"]) == [f"SYM{i}" for i in range(eligible)]
    else:
        assert not app.dataframe


@pytest.mark.parametrize("total,group", [
    (7, None),
    (1, {"eligible": [None], "blocked_count": 0}),
    (1, {"eligible": [{"result": "OPEN", "block_reason": "x"}], "blocked_count": 0}),
    (True, {"eligible": [{"result": "OPEN", "block_reason": None}], "blocked_count": 0}),
    (1.0, {"eligible": [{"result": "OPEN", "block_reason": None}], "blocked_count": 0}),
    (1, {"eligible": [{"result": "OPEN"}], "blocked_count": 0}),
    (1, {"eligible": [{"result": "TP", "block_reason": None}], "blocked_count": 0}),
    (1, {"eligible": [{"result": "OPEN", "block_reason": 0}], "blocked_count": 0}),
])
def test_unavailable_open_breakdown(total, group):
    view = {"status": "ok", "open_trades": total, "open_signals": group}
    page = render_static_page(view)
    app = _run_app(view)
    assert not app.exception
    assert "Eligible open signals</div><div class='value'>Unavailable</div>" in page
    assert {m.label: m.value for m in app.metric}["Eligible open signals"] == "Unavailable"
    assert "Open signal breakdown unavailable." in page
    assert not app.dataframe


def test_validated_snapshot_optional_reason_is_normalized_without_mutation():
    rows = {"A": dict(id="A", day="2026-12-23", result="OPEN", symbol="SYM0")}
    snapshot = build_snapshot(rows, rules_version="v2", generated_at="2026-12-23T10:00:00Z", sequence=1)
    before = deepcopy(snapshot)
    assert "block_reason" not in snapshot["signals"]["A"]
    view = build_dashboard_view(snapshot, now=datetime(2026, 12, 23, 10, tzinfo=timezone.utc))
    page, app = compare(view, 1, 0, "1 eligible signal today.")
    assert {m.label: m.value for m in app.metric}["Eligible open signals"] == "1"
    assert "Eligible open signals</div><div class='value'>1</div>" in page
    assert snapshot == before
