"""Swing order sanity check: current SL 6 / TP 2 ATR and earlier-rule orders pass, wrong numbers fail."""
import pullback_alerts as P


def _o(sl_atr, tp_atr, atr=10.0, lim=500.0, atr_pct=2.0):
    return {"limit": lim, "sl": lim - sl_atr * atr, "tp": lim + tp_atr * atr, "atr_pct": atr_pct}


def test_current_and_old_rules_pass():
    assert P.SL_ATR == 6.0 and P.TP_ATR == 2.0
    assert P.sane(_o(6, 2)) is None
    assert P.sane(_o(3, 2)) is None       # orders sent before 7 Dec 2026
    assert P.sane(_o(3, 3)) is None       # orders sent before 4 Dec 2026


def test_bad_orders_fail():
    assert P.sane(_o(4, 2)) is not None
    assert P.sane({"limit": 500, "sl": 510, "tp": 520, "atr_pct": 2}) is not None
    assert P.sane(_o(6, 2, atr_pct=12)) is not None


def test_swing_signal_records_existing_condition_evidence_without_new_filters():
    from types import SimpleNamespace
    import pandas as pd
    day = "2026-12-23"
    symbols = ["SAMPLE"]
    def frame(value):
        return pd.DataFrame([[value]], index=[day], columns=symbols)
    p = SimpleNamespace(C=frame(500.0), atr=frame(10.0), rsi=frame(1.0), core=frame(True))
    rows = P.new_signals({"pending": [], "open": []}, p, frame(True), frame(.2), day, "2026-12-24")
    assert len(rows) == 1
    signal = rows[0]
    assert signal["strategy_id"] == "swing-rsi2-pullback"
    assert signal["conditions"]["Existing candidate mask"] is True
    assert signal["conditions"]["Strong RSI2 alert classification"] is True
    assert signal["limit"] == round(500 * P.LIMIT, 2)


def test_stop_never_more_than_15_percent_below_entry():
    assert P.SL_CAP == 0.15
    lim, atr = 100.0, 6.0   # 6 ATR would be 36% away
    sl = round(max(lim - P.SL_ATR * atr, lim * (1 - P.SL_CAP)), 2)
    assert sl == 85.0
    x = {"limit": lim, "sl": sl, "tp": lim + P.TP_ATR * atr, "atr_pct": 6.0}
    assert P.sane(x) is None
