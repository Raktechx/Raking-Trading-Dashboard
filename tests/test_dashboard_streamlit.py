"""Focused tests for the snapshot-only Streamlit renderer."""
from contextlib import nullcontext

import pytest

from raking import dashboard_streamlit as dashboard


class _FakeStreamlit:
    def __init__(self):
        self.metrics = []
        self.messages = []
        self.headings = []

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

    def dataframe(self, *args, **kwargs):
        pass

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
