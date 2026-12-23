"""Focused tests for the snapshot-only Streamlit renderer."""
from contextlib import nullcontext

import pytest

from raking import dashboard_streamlit as dashboard


class _FakeStreamlit:
    def __init__(self):
        self.metrics = []
        self.messages = []
        self.headings = []
        self.frames = []

    def metric(self, label, value, **kwargs):
        self.metrics.append((label, value))

    def columns(self, count):
        return [nullcontext() for _ in range(count)]

    def subheader(self, value):
        self.headings.append(value)

    def info(self, value):
        self.messages.append(value)

    def text(self, value):
        self.messages.append(value)

    def error(self, value):
        self.messages.append(value)

    def caption(self, value):
        self.messages.append(value)

    def warning(self, value):
        self.messages.append(value)

    def success(self, value):
        self.messages.append(value)

    def dataframe(self, frame, *args, **kwargs):
        self.frames.append(frame)

    def title(self, value):
        self.headings.append(value)

    def tabs(self, labels):
        return [nullcontext() for _ in labels]


@pytest.fixture
def fake_st(monkeypatch):
    fake = _FakeStreamlit()
    monkeypatch.setattr(dashboard, "st", fake)
    return fake


def test_missing_snapshot_renders_unavailable_without_live_fallback(monkeypatch, fake_st):
    calls = []

    def missing_loader(path, *, stale_after_minutes):
        calls.append((path, stale_after_minutes))
        return {"status": "unavailable", "reason": "snapshot_missing"}

    monkeypatch.setattr(dashboard, "load_dashboard_snapshot", missing_loader)
    dashboard.render("missing-snapshot.json")

    assert calls == [("missing-snapshot.json", 10)]
    assert any("Dashboard unavailable" in message for message in fake_st.messages)
    assert any("committed snapshot" in message for message in fake_st.messages)


def test_snapshot_older_than_ten_minutes_is_warned(fake_st):
    dashboard._status_banner({
        "status": "stale",
        "age_minutes": 10.01,
        "rules_version": "rv1",
    })
    assert any("older than 10 minutes" in message for message in fake_st.messages)


def test_fresh_overview_metrics_are_exact_and_unit_labelled(fake_st):
    dashboard._overview({
        "today": {"count": 0, "signals": []},
        "open_trades": 1,
        "net_pnl": 75.0,
        "win_rate": 50.0,
        "profit_factor": 2.5,
        "net_pnl_trade_count": 2,
        "drawdown": None,
        "index_options": [],
        "stock_options": [],
    })
    metrics = dict(fake_st.metrics)
    assert metrics["Net P&L (₹)"] == "75.00"
    assert metrics["Win rate (%)"] == "50.00"
    assert metrics["Profit factor"] == "2.50"


def test_weak_failed_and_unconfirmed_classifications_are_explicitly_unavailable(fake_st):
    dashboard._filters({
        "filters": {
            "blocked": [],
            "weak": [],
            "failed": [],
            "unconfirmed": [],
        }
    })
    assert any("weak classification" in message for message in fake_st.messages)
    assert any("failed-delivery classification" in message for message in fake_st.messages)
    assert any("unconfirmed-delivery classification" in message for message in fake_st.messages)


def test_reports_tab_monthly_scorecard_labels_small_samples_and_keeps_missing_metrics_unavailable(fake_st):
    dashboard._reports({
        "closed_trades": [
            {"day": "2026-12-01", "pnl_net": 100.0},
            {"day": "2026-12-02", "pnl_net": -40.0},
            {"day": "2026-11-03", "pnl_net": None},
        ]
    })

    assert len(fake_st.frames) == 1
    rows = fake_st.frames[0].set_index("Month")
    december = rows.loc["2026-12"]
    assert december["Closed trades"] == 2
    assert december["Net P&L"] == "₹+60.00"
    assert december["Win rate"] == "TOO SMALL"
    assert december["Profit factor"] == "TOO SMALL"
    assert december["Drawdown"] == "Unavailable"
    assert december["Sample status"] == "TOO SMALL"
    november = rows.loc["2026-11"]
    assert november["Net P&L"] == "Unavailable"
    assert november["Win rate"] == "Unavailable"
    assert november["Sample status"] == "TOO SMALL"
    assert any("strategy identifier" in message for message in fake_st.messages)
    assert any("ordered equity curve" in message for message in fake_st.messages)


def test_reports_tab_no_closed_trades_is_explicitly_unavailable(fake_st):
    dashboard._reports({"closed_trades": []})
    assert any("no closed trades" in message for message in fake_st.messages)
    assert any("strategy identifier" in message for message in fake_st.messages)


def test_reports_tab_shows_metrics_for_twenty_trade_month(fake_st):
    trades = [
        {"day": f"2026-10-{day:02d}", "pnl_net": 20.0 if day <= 10 else -10.0}
        for day in range(1, 21)
    ]
    dashboard._reports({"closed_trades": trades})

    rows = fake_st.frames[0].set_index("Month")
    october = rows.loc["2026-10"]
    assert october["Closed trades"] == 20
    assert october["Net P&L"] == "₹+100.00"
    assert october["Win rate"] == "50.0%"
    assert october["Profit factor"] == "2.00"
    assert october["Sample status"] == "OK"
