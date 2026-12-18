"""7 Dec 2026 stock context filters: previous-day move, 50-day average, Nifty vs its opening range."""
import pandas as pd

from raking import config, live
from raking.strategy import nifty_or_side, stock_context


def test_stock_context_signed_by_side():
    closes = [100.0] * 49 + [100.0, 104.0]          # yesterday +4%
    ce, pe = stock_context(closes, "CE"), stock_context(closes, "PE")
    assert ce["prev_day_pct"] == 4.0 and pe["prev_day_pct"] == -4.0
    assert ce["vs50_pct"] > 3.5 and pe["vs50_pct"] < -3.5


def test_stock_context_missing_history():
    assert stock_context([], "CE") == {"prev_day_pct": None, "vs50_pct": None, "rv20": None}
    assert stock_context([100, 101], "CE")["vs50_pct"] is None      # < 50 days: no 50-day average


def _nifty(path):
    ts = pd.date_range("2026-12-07 09:20", periods=len(path), freq="5min", tz=config.TZ)
    return pd.DataFrame({"bar_close": ts, "high": [p + 5 for p in path], "low": [p - 5 for p in path], "close": path})


def test_nifty_or_side():
    up = _nifty([100, 100, 100, 120, 130])         # 09:20-09:30 range 95-105, then breaks up
    assert nifty_or_side(up, "09:40", "CE") == 1
    assert nifty_or_side(up, "09:40", "PE") == -1
    assert nifty_or_side(up, "09:30", "CE") == 0   # still inside at 9:30
    assert nifty_or_side(None, "09:40", "CE") is None


def test_context_block_rules():
    assert live.context_block({"prev_day_pct": 3.0}) .startswith("already ran")
    assert live.context_block({"prev_day_pct": 2.0, "vs50_pct": 12.0}).startswith("stretched")
    assert "against" in live.context_block({"nifty_or": -1})
    assert live.context_block({"prev_day_pct": -5.0, "vs50_pct": -20.0, "nifty_or": 0}) is None
    assert live.context_block({}) is None          # missing data never blocks
    assert config.STOCKS["min_risk_pct"] == 0.5


def test_volatility_filter():
    calm = [100 * (1.001 ** i) for i in range(60)]
    wild = [100 * (1.05 if i % 2 else 0.95) for i in range(60)]
    assert stock_context(calm, "CE")["rv20"] < 0.05
    assert stock_context(wild, "CE")["rv20"] > 0.55
    assert live.context_block({"rv20": 0.8}) is None   # volatility cap removed 18 Dec 2026 (config max_rv20 = None)
    assert live.context_block({"rv20": 0.3}) is None


def test_index_opening_range_width():
    from raking.strategy import daily_atr
    bars = {"high": [110.0] * 20, "low": [90.0] * 20, "close": [100.0] * 20}
    assert daily_atr(bars) == 20.0
    assert daily_atr({"high": [1], "low": [1], "close": [1]}) is None
    assert config.STRATEGY["min_or_width_atr"] == 0.43


def test_15min_trend_on_for_indexes_only():
    assert config.STRATEGY["htf_trend"] is True
    assert config.STOCKS["strategy"]["htf_trend"] is False   # stocks keep it off (day_trades override)


def test_index_checklist_range_gate(monkeypatch):
    import datetime as dt
    from types import SimpleNamespace
    ts = pd.date_range("2026-12-07 09:15", periods=6, freq="5min", tz=config.TZ)
    fut = pd.DataFrame({"ts": ts, "bar_close": ts + pd.Timedelta(minutes=5), "day": dt.date(2026, 12, 7),
                        "high": [110.0] * 6, "low": [100.0] * 6})
    monkeypatch.setattr(live.data, "daily_bars", lambda api, key, d: {"high": [120.0] * 20, "low": [100.0] * 20,
                                                                      "close": [110.0] * 20})
    chk = {"CE": {}, "PE": {}}
    live._add_range_gate(chk, SimpleNamespace(fut=fut), None, "NIFTY", dt.date(2026, 12, 7), False)
    assert chk["or_width_atr"] == 0.5          # range 10 / daily ATR 20
    assert list(chk["CE"].values()) == [True]  # 0.5 >= 0.43
