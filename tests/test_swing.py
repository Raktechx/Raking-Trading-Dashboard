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
