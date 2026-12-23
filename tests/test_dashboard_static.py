from datetime import datetime, timedelta, timezone

from raking.dashboard_data import build_dashboard_view
from raking.dashboard_static import render_static_page
from raking.snapshot import build_snapshot


NOW = datetime(2026, 12, 23, 10, 10, tzinfo=timezone.utc)


def sample_snapshot():
    saved = {
        "idx-open": {
            "id": "idx-open", "day": "2026-12-23", "index": "NIFTY",
            "group": "INDEX", "side": "CE", "signal_time": "10:01",
            "result": "OPEN", "rules_version": "rv1",
        },
        "stk-win": {
            "id": "stk-win", "day": "2026-12-23", "index": "RELIANCE",
            "symbol": "<img src=x onerror=alert(1)>", "group": "STOCK", "side": "PE",
            "signal_time": "10:02", "result": "TP", "pnl_net": 125.0,
            "entry": 200.0, "exit": 180.0, "rules_version": "rv1",
            "private_key": "must-not-render",
        },
        "stk-loss": {
            "id": "stk-loss", "day": "2026-12-22", "index": "INFY",
            "group": "STOCK", "side": "CE", "signal_time": "10:03",
            "result": "SL", "pnl_net": -50.0, "rules_version": "rv1",
        },
        "blocked-1": {
            "id": "blocked-1", "day": "2026-12-23", "index": "TCS",
            "symbol": "TCS", "group": "STOCK", "grade": "B", "score": 72,
            "block_reason": "quality gate", "signal_time": "10:04",
            "alt_result": "TP", "alt_r": 1.5, "blocked": True,
        },
    }
    swing = {
        "pending": [{"sym": "ABC", "signal": "2026-12-23", "rsi2": 1.0,
                     "limit": 100, "sl": 90, "tp": 120}],
        "open": [],
        "closed": [{"sym": "DEF", "signal": "2026-12-20", "rsi2": 1.0,
                    "entry": 100, "sl": 90, "tp": 120, "exit": 110,
                    "exit_date": "2026-12-22", "why": "TARGET", "ret": 0.1, "qty": 10}],
    }
    return build_snapshot(
        saved, rules_version="rv1", generated_at="2026-12-23T10:00:00+00:00",
        sequence=1, health={"NIFTY": "ok", "STOCKS": "market_closed"},
        swing_state=swing,
    )


def test_static_page_has_all_tabs_snapshot_metrics_and_phone_layout():
    view = build_dashboard_view(sample_snapshot(), now=NOW)
    page = render_static_page(view)

    for label in ("Overview", "Index options", "Stock options", "Swing",
                  "Filters", "Health", "Reports"):
        assert label in page
    assert "Generated <strong>2026-12-23 15:30:00 IST</strong>" in page
    assert "₹+75" in page
    assert "50.0%" in page
    assert "2.5" in page
    assert "quality gate" in page
    assert "Weak" in page and "Failed" in page and "Unconfirmed" in page
    assert "Maximum drawdown" in page
    assert "unavailable" in page.lower()
    assert "@media(max-width:600px)" in page
    assert "must-not-render" not in page
    assert "&lt;img src=x onerror=alert(1)&gt;" in page
    assert "<img src=x onerror=alert(1)>" not in page


def test_stale_snapshot_is_visibly_marked_without_erasing_its_data():
    view = build_dashboard_view(
        sample_snapshot(), now=NOW + timedelta(minutes=6), stale_after_minutes=15,
    )
    page = render_static_page(view)
    assert view["status"] == "stale"
    assert "Stale snapshot" in page
    assert "₹+75" in page


def test_unavailable_snapshot_never_renders_zero_metrics_or_live_fallback():
    view = {
        "status": "unavailable", "reason": "snapshot_missing",
        "snapshot_id": None, "age_minutes": None,
    }
    page = render_static_page(view)
    assert "Dashboard unavailable" in page
    assert "No live-store fallback was used" in page
    assert "Today's signals" not in page
    assert "₹+0" not in page


def test_monthly_report_marks_partial_cost_data_unavailable():
    view = build_dashboard_view(sample_snapshot(), now=NOW)
    view["closed_trades"].append({"day": "2026-12-23", "pnl_net": None})
    page = render_static_page(view)
    assert "Monthly results" in page
    assert "Unavailable" in page


def test_overview_explains_no_signals_using_blocked_reason_counts():
    blocked = {
        "b1": {
            "id": "b1", "day": "2026-12-23", "index": "RELIANCE",
            "group": "STOCK", "grade": "C", "score": 55,
            "block_reason": "low volume", "signal_time": "10:05",
            "alt_result": None, "alt_r": None, "blocked": True,
        }
    }
    snapshot = build_snapshot(
        blocked, rules_version="rv1", generated_at="2026-12-23T10:00:00+00:00",
        sequence=2,
    )
    page = render_static_page(build_dashboard_view(snapshot, now=NOW))
    assert "No eligible signals today; 1 blocked: low volume (1)." in page


def test_site_build_uses_snapshot_and_does_not_write_legacy_live_exports(tmp_path, monkeypatch):
    from raking import site

    docs = tmp_path / "docs"
    monkeypatch.setattr(site, "DOCS", docs)
    monkeypatch.setattr(site, "LIVE_SUMMARY", tmp_path / "LIVE.md")
    calls = []

    def snapshot_loader(path, *, stale_after_minutes):
        calls.append((path, stale_after_minutes))
        return {"status": "unavailable", "reason": "snapshot_missing"}

    monkeypatch.setattr(site, "load_dashboard_snapshot", snapshot_loader)
    destination = site.build(
        {"live": "must-ignore"}, {"private_key": "must-ignore"}, "market open",
    )

    assert destination == docs / "index.html"
    assert calls == [(docs / "snapshot.json", 15)]
    assert "must-ignore" not in destination.read_text(encoding="utf-8")
    assert not (docs / "trades.csv").exists()
    summary = (tmp_path / "LIVE.md").read_text(encoding="utf-8")
    assert "docs/index.html" in summary
    assert "docs/snapshot.json" in summary
