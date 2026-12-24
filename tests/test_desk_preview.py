"""Presentation guardrails for the isolated paper dashboard."""
from raking.desk_preview import _curve, _money, _overview, render_preview
import pytest


def test_incomplete_series():
    assert _money(None) == _money(float("nan")) == "—"
    assert _curve({"points": [{"value": 0}, {"value": None}]}) == ""


def test_flat_chart():
    chart = _curve({"points": [{"value": 0, "label": "2026-01-01"}] * 2})
    assert 'aria-valuemax="1"' in chart
    assert "₹0.00" in chart


def test_no_unverified_pair(tmp_path):
    with pytest.raises((ValueError, OSError)):
        render_preview(tmp_path)


def test_session_isolation(monkeypatch):
    monkeypatch.setattr("raking.desk_preview.build_scorecards", lambda _: [])
    row = dict(id="1", day="2026-12-24", signal_time="09:50", grade="B",
               cohort="blocked-counterfactual", status="OPEN")
    stage = dict(source_observed_at="2026-12-23T20:30:00+00:00",
                 health={"market_closed": True}, ledger={"1": row},
                 signals={"1": dict(instrument_kind="option", option_contract="<tag>",
                                    option_entry=34, entry=98765, block_reason="<script>")},
                 reconciliation=[dict(group="SWING", cohort="unblocked-recorded",
                                      closed=3, open=0, missing_closed=1, net_pnl=6789)])
    html = _overview(stage, {"sections": [{"id": "paper", "charts": []}]})
    assert "Session signals<b>0" in html and "1 blocked" in html
    assert "Open trades<b>0" in html
    assert "&lt;tag&gt;" in html and "<script>" not in html
    assert "Premium 34" in html and "98765" not in html
    assert "Costs missing" in html and "6,789" not in html


def test_preview_route_falls_back_on_invalid_pair(monkeypatch):
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    def invalid():
        raise ValueError("private diagnostic")

    monkeypatch.setattr("raking.desk_preview.render_preview", invalid)
    monkeypatch.setattr("raking.next_streamlit.main", lambda: None)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "pages/next.py")).run(timeout=20)
    assert not app.exception
    assert "standard staging diagnostics" in app.warning[0].value
    assert "private diagnostic" not in app.warning[0].value
