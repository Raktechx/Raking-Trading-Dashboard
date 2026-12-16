from raking import config, notify, tier


def test_classify():
    assert tier.classify(0.9, 15) == "Strong"
    assert tier.classify(0.85, 12) == "Strong"
    assert tier.classify(0.8, 15) == "Average"
    assert tier.classify(0.7, 18) == "Average"
    assert tier.classify(0.69, 15) == "Weak"      # stop too tight
    assert tier.classify(1.2, 11) == "Weak"       # too close to expiry
    assert tier.classify(1.2, 19) == "Weak"       # too far from expiry
    assert tier.classify(None, 15) == "Weak"
    assert tier.classify(1.0, None) == "Weak"


def test_dte():
    assert tier.dte("2026-12-14", "2026-12-28") == 10
    assert tier.dte("2026-12-14", None) is None


CHAIN = [{"strike_price": k, "call_options": {"market_data": {"ltp": 1000 - k / 2}},
          "put_options": {"market_data": {"ltp": k / 2}}} for k in (90, 95, 100, 105, 110, 115)]


def test_itm_strike():
    assert tier.itm_strike(CHAIN, 100, "CE") == (90.0, 955.0)    # call: 2 strikes below
    assert tier.itm_strike(CHAIN, 100, "PE") == (110.0, 55.0)    # put: 2 strikes above
    assert tier.itm_strike(CHAIN, 95, "CE") is None              # not enough strikes below
    assert tier.itm_strike([], 100, "CE") is None


def test_alert_text(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "send", lambda t: sent.append(t) or True)
    s = {"side": "PE", "tier": "Strong", "itm_option": "SBIN 820 PE", "itm_premium": 31.5, "lot_size": 750,
         "expiry": "2026-12-30", "entry": 800.0, "sl": 807.0, "tp": 779.0, "risk_pts": 7.0, "sl_pct": 0.88,
         "signal_time": "09:50", "index": "SBIN"}
    notify.signal_alert(s)
    t = sent[0]
    assert "BUY SBIN 820 PE" in t and "Strong" in t and "2 strikes in-the-money" in t and "next trading day" in t
    assert "Capital" in t and "1:3" in t
    s["tier"] = "Weak"
    notify.signal_alert(s)
    assert "skip it" in sent[1]
