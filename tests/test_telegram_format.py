"""Golden Telegram presentation; no network, no new trade decisions."""
from raking import notify
from raking.paper_ledger import build_paper_ledger
from raking.telegram_format import format_result_alert, format_signal_alert, safe_text


BASE = {"id": "2026-12-23|NIFTY|09:40", "day": "2026-12-23", "side": "CE",
        "option": "NIFTY 26000 CE", "expiry": "2026-12-24", "opt_entry": 100.0,
        "opt_sl": 80.0, "opt_tp": 180.0, "lot_size": 65, "signal_time": "09:40",
        "index": "NIFTY", "group": "INDEX"}


def test_index_entry_golden():
    assert format_signal_alert(BASE) == (
        "🟢 <b>BUY NIFTY 26000 CE</b>\n📈 Index\nExpiry 24 Dec\n"
        "<pre>Entry   ₹100.00\nSL      ₹80.00   -20.0%\nTarget  ₹180.00  +80.0%</pre>\n"
        "Qty 65 (1 lot) · Capital ₹6,500\n"
        "⚖️ Risk ₹1,300 → Reward ₹5,200 (1:4.0)\n⏰ 09:40 · exit by 15:15"
    )


def test_strong_stock_tier_golden_and_weak_gate():
    record = {"side": "PE", "tier": "Strong", "itm_option": "SBIN 820 PE", "itm_premium": 31.5,
              "lot_size": 750, "expiry": "2026-12-30", "entry": 800.0, "sl": 807.0,
              "tp": 779.0, "risk_pts": 7.0, "sl_pct": 0.88, "signal_time": "09:50", "index": "SBIN"}
    assert format_signal_alert(record) == (
        "🔴 <b>BUY SBIN 820 PE</b>\n🏢 Stock · <b>⬆️ Strong</b>\n"
        "Expiry 30 Dec · 2 strikes in-the-money\nPremium ≈ ₹31.50 · Qty 750 (1 lot) · Capital ₹23,625\n"
        "<pre>Stock   ₹800.00  entry\nSL      ₹807.00  exit if hit\nTarget  ₹779.00  exit if hit</pre>\n"
        "⚖️ Stock risk ₹7.00 → reward ₹21.00 (1:3) · SL 0.88% away\n"
        "⏰ 09:50 · else sell next trading day at 15:15"
    )
    assert format_signal_alert({**record, "tier": "Weak"}) is None


def test_result_golden_and_wrapper_shared_model(monkeypatch):
    record = {**BASE, "result": "TP", "opt_exit": 180.0, "exit_time": "10:10", "r": 4.0, "opt_points": 80}
    assert format_result_alert(record, 4900) == (
        "✅ <b>TARGET HIT · +₹4,900 modeled paper net · +4.0R</b>\n━━━━━━━━━━━━━━━━\n"
        "<b>NIFTY 26000 CE</b>\n<pre>Bought  ₹100.00  09:40\nSold    ₹180.00  10:10</pre>"
    )
    sent = []
    monkeypatch.setattr(notify, "send", lambda message: sent.append(message) or True)
    net = build_paper_ledger({record["id"]: record})[record["id"]]["net_pnl"]
    assert net is not None
    assert notify.result_alert(record) and sent == [format_result_alert(record, net)]
    assert notify.result_alert({**record, "lot_size": 10})
    assert "recorded gross; net unavailable" in sent[-1] and "modeled paper net" not in sent[-1]
    assert "paper net unavailable" in format_result_alert({"result": "SL", "side": "CE"})


def test_escape_dynamic_fields_and_no_false_premium():
    record = {**BASE, "option": "A<&> CE", "expiry": "<em>date</em>", "signal_time": "<b>now</b>",
              "opt_entry": float("nan"), "low_vix": True, "vix_at": "password xyz"}
    msg = format_signal_alert(record)
    assert "A&lt;&amp;&gt; CE" in msg and "&lt;em&gt;date&lt;/em&gt;" in msg
    assert "&lt;b&gt;now&lt;/b&gt;" in msg and "VIX -" in msg
    assert "password" not in msg and "nan" not in msg and "Premium not available" in msg
    assert "informational" in msg and "half size" not in msg
    assert safe_text("Raking the Trader") == ""
    assert format_signal_alert({**BASE, "side": "SELL"}) is None
    assert format_signal_alert({**BASE, "blocked": True}) is None
    assert format_result_alert({**BASE, "blocked": True, "result": "SL"}) is None
    assert "Weak tier" in format_result_alert({**BASE, "tier": "Weak", "result": "SL"})
    assert format_result_alert({**BASE, "side": "SELL", "result": "SL"}) is None
    result = format_result_alert({**BASE, "result": "<b>unknown</b>", "tier": "<x>",
                                  "exit_time": "access_token abc"})
    assert "&lt;b&gt;unknown&lt;/b&gt;" in result and "&lt;x&gt;" in result
    assert "[redacted]" in result and "access_token" not in result


def test_existing_swing_card_golden_without_live_changes(monkeypatch):
    import pullback_alerts as swing

    # Freeze only display exit date; no API, state write, or notification.
    monkeypatch.setattr(swing, "exit_by", lambda day: "2027-01-08")
    record = {"sym": "ABC", "limit": 100, "sl": 90, "tp": 120, "close": 102,
              "valid": "2026-12-24", "rsi2": 1.5, "r6m": 15.0, "atr_pct": 2.0}
    assert swing.QTY == 10 and swing.STRONG_RSI == swing.RSI_MAX == 2
    assert swing.card(1, record) == (
        "<b>1. ABC</b> · 🌱 swing (shares) · ⬆️ Strong\n"
        "<i>RSI2 1.5 · 6-month +15% · ATR 2.0%</i>\n"
        "<pre>Buy limit  ₹100.00  (close ₹102.00 -2%)\n"
        "SL         ₹90.00   -10.0%  -₹100\nTarget     ₹120.00  +20.0%  +₹200\n"
        "Qty        10 · ₹1,000\nValid      24 Dec only\nLast day   08 Jan close</pre>"
    )
