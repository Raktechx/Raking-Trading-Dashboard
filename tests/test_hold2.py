"""2-day hold shadow test (raking/hold2.py)."""
from raking import hold2

SIG = {"id": "x", "day": "2026-12-08", "index": "SBIN", "side": "CE", "entry": 100.0, "sl": 99.0, "tp": 103.0,
       "opt_entry": 10.0, "lot_size": 750, "result": "TIME", "exit": 100.5, "opt_exit": 10.5, "exit_time": "15:15"}


def test_start_same_day_stop_copies_real_trade():
    s = {**SIG, "result": "SL", "exit": 99.0, "opt_exit": 8.0}
    hold2.start(s)
    assert s["h2_result"] == "SAME" and s["h2_opt_exit"] == 8.0 and s["h2_pnl"] is not None


def test_start_time_exit_stays_open_overnight():
    s = dict(SIG)
    hold2.start(s)
    assert s["h2_result"] == "OPEN" and s["h2_day"] == 0
    assert hold2.open_carry({"x": s}, "2026-12-09") == [s]
    assert hold2.open_carry({"x": s}, "2026-12-08") == []


def test_walk_gap_through_stop_sells_at_open():
    hit = hold2.walk(SIG, [("09:20", 98.0, 98.5, 97.5, 98.2)], final=False)
    assert hit == {"h2_result": "SLgap", "h2_exit": 98.0, "h2_exit_time": "09:20"}


def test_walk_target_then_time():
    assert hold2.walk(SIG, [("09:20", 100.2, 103.5, 100.0, 103.2)], final=False)["h2_result"] == "TP"
    bars = [("09:20", 100.2, 100.8, 99.5, 100.6), ("15:15", 100.6, 101.0, 100.4, 100.9)]
    assert hold2.walk(SIG, bars, final=False) is None
    hit = hold2.walk(SIG, bars, final=True)
    assert hit["h2_result"] == "TIME" and hit["h2_exit"] == 100.9


def test_walk_put_side_and_stop_before_target():
    put = {**SIG, "side": "PE", "sl": 101.0, "tp": 97.0}
    assert hold2.walk(put, [("09:20", 100.0, 101.2, 96.5, 99.0)], final=False)["h2_result"] == "SL"


def test_summary_compares_with_same_day():
    s = dict(SIG)
    hold2.start(s)
    s.update(h2_result="TP", h2_opt_exit=14.0)
    s["h2_pnl"] = hold2.pnl(s)
    line = hold2.summary({"x": s})
    assert "1 trades" in line and "hold better" in line
