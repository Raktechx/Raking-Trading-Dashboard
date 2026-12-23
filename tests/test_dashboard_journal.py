"""Journal compatibility for saved Pages links."""
from raking.dashboard_data import journal_rows
from raking.dashboard_static import render_static_page


def test_journal_counts_are_by_signal_day_without_imputing_net():
    view = {"status": "ok", "closed_trades": [
        {"day": "2026-12-01", "block_reason": "filter", "pnl_net": None},
        {"day": "2026-12-02", "block_reason": " ", "pnl_net": 0},
        {"day": "2026-12-01", "pnl_net": 12},
    ]}
    assert journal_rows(view) == [
        {"Signal date": "2026-12-02", "Closed records": 1, "Blocked": 0, "With net P&L": 1},
        {"Signal date": "2026-12-01", "Closed records": 2, "Blocked": 1, "With net P&L": 1},
    ]
    page = render_static_page(view)
    assert "href='#jrn'" in page and "id='journal-heading'" in page
    assert "With net P&amp;L" in page


def test_empty_journal_does_not_invent_a_day():
    assert journal_rows({}) == []
    assert "No closed records in this snapshot." in render_static_page({"status": "ok"})
    assert "id='journal-heading'" not in render_static_page({"status": "unavailable"})


def test_overview_distinguishes_closed_records_and_execution():
    view = {"status": "ok", "closed_trades": [
        {"day": "2026-12-01", "block_reason": "blocked"},
        {"day": "2026-12-02", "block_reason": None},
    ]}
    assert "2 closed records · 1 unblocked · 1 blocked" in render_static_page(view)
