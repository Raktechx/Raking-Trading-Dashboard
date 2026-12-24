"""Dashboard availability and descriptive outcome cards do not invent money."""
from datetime import datetime, timezone

from raking.dashboard_data import build_dashboard_view, data_readiness_label, pnl_readiness_label
from raking.dashboard_recorded import cohort_count_detail, recorded_cohort_summary
from raking.dashboard_static import render_static_page
from raking.snapshot import build_snapshot


def sample_view(records):
    snapshot = build_snapshot(
        records, rules_version="rv", sequence=1,
        generated_at="2026-12-23T15:30:00+05:30",
    )
    return build_dashboard_view(snapshot, now=datetime(2026, 12, 24, 2, 30, tzinfo=timezone.utc))


def test_readiness_separates_loaded_records_from_missing_money():
    view = sample_view({
        "a": {"id": "a", "day": "2026-12-01", "group": "INDEX", "result": "TP", "r": 1},
        "b": {"id": "b", "day": "2026-12-02", "group": "INDEX", "result": "SL", "block_reason": "filtered", "r": -1},
        "c": {"id": "c", "day": "2026-12-02", "group": "STOCK", "result": "OPEN"},
    })
    assert "Data loaded: 3 option records" in data_readiness_label(view)
    assert "not supplied for 2 of 2" in pnl_readiness_label(view)
    assert view["net_pnl"] is None
    rows = recorded_cohort_summary(view)
    assert [(r["Cohort"], r["Closed records"], r["TP"], r["SL"]) for r in rows] == [
        ("Unblocked", 1, 1, 0), ("Blocked", 1, 0, 1)
    ]
    assert "R recorded 1/1" in cohort_count_detail(rows[0])
    page = render_static_page(view)
    assert "Data loaded: 3 option records" in page
    assert "Net P&amp;L not supplied for 2 of 2" in page
    assert page.index("Recorded outcomes (not net P&amp;L)") < page.index("Monthly results")
    assert "Unblocked closed records" in page and "Blocked closed records" in page


def test_valid_empty_is_not_invalid():
    view = sample_view({})
    assert "Data loaded: 0 option records" in data_readiness_label(view)
    assert "No closed option records" in pnl_readiness_label(view)
    assert recorded_cohort_summary(view) == []
    invalid = {"status": "unavailable", "closed_trades": [], "option_records": []}
    assert data_readiness_label(invalid) is None
    assert pnl_readiness_label(invalid) is None
    assert recorded_cohort_summary(invalid) is None
    assert "Data loaded:" not in render_static_page(invalid)


def test_partial_and_complete_coverage_keep_numeric_zero_valid():
    view = {"status": "ok", "closed_trades": [{"pnl_net": 0}, {"pnl_net": None}]}
    assert "not supplied for 1 of 2" in pnl_readiness_label(view)
    view["closed_trades"][1]["pnl_net"] = -1
    assert pnl_readiness_label(view) is None


def test_recorded_outcomes_streamlit_cards_match_static():
    from streamlit.testing.v1 import AppTest
    import sys
    view = sample_view({
        "a": {"id": "a", "day": "2026-12-01", "group": "INDEX", "result": "TP", "r": 1},
        "b": {"id": "b", "day": "2026-12-02", "group": "INDEX", "result": "SL", "block_reason": "filter", "r": -1},
    })
    def app_body(view):
        from raking.dashboard_streamlit import _recorded_outcomes
        _recorded_outcomes(view)
    previous = sys.modules["__main__"]
    try:
        app = AppTest.from_function(app_body, args=(view,)).run()
    finally:
        sys.modules["__main__"] = previous
    assert not app.exception
    assert [(m.label, m.value) for m in app.metric] == [
        ("Unblocked closed records", "1"), ("Blocked closed records", "1")
    ]
    for row in recorded_cohort_summary(view):
        assert cohort_count_detail(row) in [c.value for c in app.caption]
