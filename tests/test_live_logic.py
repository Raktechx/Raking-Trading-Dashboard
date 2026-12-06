"""Live scan safety logic: exits, risk limits, scan-gap alert, journal analytics, daily reports."""
import json

import pandas as pd

import scan_once
from raking import analysis, config, live

DAY = "2026-12-04"


def _sig(i, result="OPEN", r=None, idx="NIFTY", t="09:40", blocked=False, **kw):
    s = {"id": f"{DAY}-{idx}-{i}", "day": DAY, "index": idx, "signal_time": t, "result": result, "r": r,
         "side": "CE", "option": f"{idx} 24000 CE", "opt_entry": 100.0, "opt_sl": 88.0, "opt_tp": 148.0,
         "risk_pts": 10.0, "reasons": ["x"], "blocked": blocked, "lot_size": 75, "opt_exit": None}
    s.update(kw)
    return s


def _saved(*sigs):
    return {s["id"]: s for s in sigs}


def test_check_exit_target_stop_and_none():
    s = _sig(1)
    assert live.check_exit(s, 150.0, "10:05")["result"] == "TP"
    sl = live.check_exit(s, 87.0, "10:05")
    assert sl["result"] == "SL" and sl["r"] == -1.0
    assert live.check_exit(s, 110.0, "10:05") is None
    assert live.check_exit(s, None, "10:05") is None
    assert live.check_exit(_sig(2, result="TP"), 150.0, "10:05") is None


def test_daily_loss_limit(monkeypatch):
    saved = _saved(_sig(1, "SL", -1.0), _sig(2, "SL", -1.0, idx="SENSEX"), _sig(3, "SL", -1.0, idx="BANKNIFTY"))
    monkeypatch.setitem(config.STRATEGY, "daily_loss_limit_r", 0)
    assert not live.daily_loss_hit(saved, DAY)          # off by default
    monkeypatch.setitem(config.STRATEGY, "daily_loss_limit_r", 3)
    assert live.daily_loss_hit(saved, DAY)
    monkeypatch.setitem(config.STRATEGY, "daily_loss_limit_r", 4)
    assert not live.daily_loss_hit(saved, DAY)
    # blocked signals never count towards the limit
    saved[_sig(4, blocked=True)["id"]] = _sig(4, "SL", -5.0, blocked=True)
    assert not live.daily_loss_hit(saved, DAY)


def test_max_open_trades(monkeypatch):
    saved = _saved(_sig(1), _sig(2, idx="SENSEX"), _sig(3, "TP", 4.0, idx="BANKNIFTY"))
    monkeypatch.setitem(config.STRATEGY, "max_open_trades", 0)
    assert not live.max_open_hit(saved, DAY)
    monkeypatch.setitem(config.STRATEGY, "max_open_trades", 2)
    assert live.max_open_hit(saved, DAY)
    monkeypatch.setitem(config.STRATEGY, "max_open_trades", 3)
    assert not live.max_open_hit(saved, DAY)


def test_scan_gap_alert(tmp_path):
    p = tmp_path / "live_state.json"
    now = pd.Timestamp(f"{DAY} 11:00", tz=config.TZ)
    p.write_text(json.dumps({"checked_at": f"{DAY} 10:30:00"}))
    assert scan_once.scan_gap_minutes(now, p) == 30
    p.write_text(json.dumps({"checked_at": f"{DAY} 10:55:00"}))
    assert scan_once.scan_gap_minutes(now, p) is None           # normal 5-min gap
    p.write_text(json.dumps({"checked_at": "2026-12-03 15:30:00"}))
    assert scan_once.scan_gap_minutes(now, p) is None           # yesterday: first scan of the day
    assert scan_once.scan_gap_minutes(now, tmp_path / "missing.json") is None


def test_journal_drawdown_daily_streaks():
    saved = _saved(_sig(1, "TP", 4.0, t="09:40"), _sig(2, "SL", -1.0, idx="SENSEX", t="09:45"),
                   _sig(3, "SL", -1.0, idx="BANKNIFTY", t="09:50"), _sig(4, "OPEN", idx="RELIANCE", t="09:55"))
    df = analysis.frame(saved)
    eq = analysis.equity(df)
    assert list(eq["Cumulative R"]) == [4.0, 3.0, 2.0]
    assert list(eq["Drawdown R"]) == [0.0, -1.0, -2.0]
    d = analysis.daily(df)
    assert len(d) == 1 and d["R"].iloc[0] == 2.0 and d["Trades"].iloc[0] == 3
    assert analysis.streaks(df) == {"win": 1, "loss": 2}
    assert set(analysis.breakdown(df, "group")["group"]) == {"Index"}


def test_reports_text():
    saved = _saved(_sig(1, "TP", 4.0, opt_exit=148.0), _sig(2, "SL", -1.0, idx="SENSEX", opt_exit=88.0))
    eod = scan_once.eod_text(saved, DAY)
    assert "MARKET CLOSE REPORT" in eod and "+3.0R" in eod
    week = scan_once.week_text(saved, DAY)
    assert "WEEKLY REPORT" in week and "Trades: <b>2</b>" in week


def test_futures_paper_pnl():
    s = _sig(9, "TP", 3.0, entry=1000.0, points=30.0, lot_size=100)
    v = analysis.fut_pnl(s)
    assert 2800 < v < 3000                         # 30 pts x 100 minus ~Rs 140 costs
    assert analysis.fut_pnl(_sig(10, entry=1000.0, points=5.0, lot_size=100)) is None   # still open
