"""Check dashboard-only presentation against snapshot data."""
from datetime import datetime, timezone

from raking.dashboard_data import build_dashboard_view, coverage_label, feed_rows, feed_summary
from raking.dashboard_static import render_static_page
from raking.snapshot import build_snapshot


def test_closed_market_retains_separate_feed_and_snapshot_times():
    snapshot = build_snapshot(
        {}, rules_version="v1", generated_at="2026-12-23T17:44:49Z", sequence=3,
        health={"A": "market_closed", "B": "market_closed"},
        feeds={"A": "2026-12-23T10:15:21Z", "B": None},
    )
    view = build_dashboard_view(snapshot, now=datetime(2026, 12, 23, 18, tzinfo=timezone.utc))
    assert feed_summary(view) == "Market closed"
    assert feed_rows(view)[1]["Last feed update"] == "Unavailable"
    page = render_static_page(view)
    assert "2026-12-23 15:45:21 IST" in page
    assert "2026-12-23 23:14:49 IST" in page
    assert "Market closed" in page and "Stale snapshot" in page
    assert "All available feeds OK" not in page


def test_stale_feed_takes_priority_over_closure():
    view = {"health": {"feeds": {"one": "market_closed", "two": "stale"}}}
    assert feed_summary(view) == "Feed attention needed"
    assert feed_summary({}) == "Feed status unavailable"


def test_partial_coverage_counts_actual_values_including_zero():
    view = {"closed_trades": [{"pnl_net": 0}, {}, {"pnl_net": None}]}
    assert coverage_label(view) == "1 of 3 closed trades have net P&L"
    assert coverage_label({"closed_trades": []}) == "No closed trades"
    assert coverage_label({}) == "Closed trade count unavailable"
