from raking import tiertrack as tt


def sig(**k):
    s = {"index": "ABC", "side": "CE", "day": "2026-12-15", "entry": 100.0, "sl": 98.0, "tp": 106.0, "tier": "Strong",
         "itm_premium": 5.0, "lot_size": 1000, "result": "TIME"}
    s.update(k)
    return s


def test_start_same_day_tp_closed():
    s = sig(result="TP", exit=106.0, exit_time="11:00")
    tt.start(s)
    assert s["t_result"] == "TP" and s["t_src"] == "est" and s["t_opt_exit"] == 9.2 and s["t_pnl"] > 0


def test_start_time_stays_open_and_next_day_exit():
    s = sig()
    tt.start(s)
    assert s["t_result"] == "OPEN"
    assert tt.open_carry({"a": s}, "2026-12-16") == [s]
    hit = tt.walk(s, [("15:15", 101, 102, 100, 101.5)], final=True)
    tt.apply_hit(s, hit, "2026-12-16", 6.1)
    assert s["t_result"] == "TIME" and s["t_src"] == "quote" and s["t_opt_exit"] == 6.1 and s["t_pnl"] is not None


def test_skips_untiered_and_summary():
    s = sig(tier=None)
    tt.start(s)
    assert "t_result" not in s
    a = sig(result="SL", exit=98.0)
    tt.start(a)
    out = tt.summary({"a": a})
    assert "Strong / delta-estimated: 1" in out and "ITM-2" in out


def test_refine_uses_real_candle():
    import pandas as pd
    s = sig(result="TP", exit=106.0, exit_time="11:00")
    tt.start(s)
    assert s["t_src"] == "est"
    c = pd.DataFrame({"ts": pd.to_datetime(["2026-12-15 10:55"]).tz_localize("Asia/Kolkata"), "close": [8.7]})
    assert tt.refine(s, c) and s["t_src"] == "candle" and s["t_opt_exit"] == 8.7 and s["t_pnl"] > 0
    assert not tt.refine(s, c)
