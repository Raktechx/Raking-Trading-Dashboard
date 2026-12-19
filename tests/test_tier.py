from raking import notify, tier


def test_classify():
    assert tier.classify(0.9, 15) == "Strong"
    assert tier.classify(0.85, 12) == "Strong"
    assert tier.classify(0.8, 15) == "Average"
    assert tier.classify(0.7, 18) == "Average"
    assert tier.classify(0.69, 15) == "Weak"      # stop too tight
    assert tier.classify(1.2, 9) == "Weak"       # too close to expiry
    assert tier.classify(1.2, 21) == "Weak"       # too far from expiry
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
    assert notify.signal_alert(s) is False   # Weak is not sent any more
    assert len(sent) == 1


def test_low_vix_warning(monkeypatch):
    from raking import notify
    sent = []
    monkeypatch.setattr(notify, "send", lambda m: sent.append(m) or True)
    s = {"side": "CE", "option": "NIFTY 26000 CE", "expiry": "2026-12-22", "opt_entry": 100.0, "opt_sl": 80.0,
         "opt_tp": 180.0, "lot_size": 65, "signal_time": "09:40", "index": "NIFTY", "low_vix": True, "vix_at": 12.1}
    notify.signal_alert(s)
    assert "Low volatility (VIX 12.1)" in sent[0]
    s["low_vix"] = False
    notify.signal_alert(s)
    assert "Low volatility" not in sent[1]
    s.update(or_width_atr=0.7)
    notify.signal_alert(s)
    assert "Strong · very wide opening range (0.70" in sent[2]


def test_morning_message():
    import scan_once
    m = {"NIFTY": {"last": 25675.0, "chg": 0.35, "gap": 0.2}, "VIX": {"last": 12.4, "chg": -1.2, "gap": None}}
    out = scan_once.start_text("2026-12-18", {}, m)
    assert "GOOD MORNING" in out and "25,675" in out and "India VIX" in out and "low" in out
    assert "GOOD MORNING" in scan_once.start_text("2026-12-18", {}, {})


def test_weak_signal_not_sent(monkeypatch):
    from raking import notify
    sent = []
    monkeypatch.setattr(notify, "send", lambda t: sent.append(t) or True)
    base = {"side": "CE", "option": "X 100 CE", "signal_time": "10:00", "group": "STOCK", "itm_option": "X 90 CE"}
    assert notify.signal_alert({**base, "tier": "Weak"}) is False and not sent


def test_friday_index_label(monkeypatch):
    from raking import notify
    sent = []
    monkeypatch.setattr(notify, "send", lambda t: sent.append(t) or True)
    s = {"side": "CE", "option": "NIFTY 25000 CE", "signal_time": "10:00", "index": "NIFTY", "day": "2026-12-18",
         "opt_entry": 100, "opt_sl": 80, "opt_tp": 160, "lot_size": 65, "expiry": "2026-12-23"}
    notify.signal_alert(s)
    notify.signal_alert({**s, "day": "2026-12-17"})
    assert "Friday" in sent[0] and "Friday" not in sent[1]
