"""Telegram alerts (free). Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in Settings / .env."""
from __future__ import annotations

import html
from contextlib import contextmanager
from typing import Iterator

import pandas as pd
import re
from datetime import datetime

import requests

from . import config


def _creds() -> tuple[str, str]:
    """Clean up pasted values: drop quotes, spaces or a 'bot' prefix around the token."""
    raw = re.sub(r"\s+", "", config.env("TELEGRAM_BOT_TOKEN"))
    m = re.search(r"\d{6,12}:[A-Za-z0-9_-]{30,}", raw)
    chat = re.sub(r"[^0-9-]", "", config.env("TELEGRAM_CHAT_ID"))
    return (m.group(0) if m else raw), chat


OUTCOME = {"last": "skipped"}   # last send: ok | rejected (Telegram said no) | unknown (timeout/network: may have arrived) | skipped
_REPEAT = {"on": False}


@contextmanager
def repeating(on: bool = True) -> Iterator[None]:
    """While active, every message starts with a 'Repeat' line so a possible duplicate is clearly marked."""
    old = _REPEAT["on"]
    _REPEAT["on"] = on
    try:
        yield
    finally:
        _REPEAT["on"] = old


def send(text: str) -> bool:
    """Attempt Telegram delivery and return whether it succeeded."""
    OUTCOME["last"] = "skipped"
    tok, chat = _creds()
    if not tok or not chat:
        return False
    if _REPEAT["on"]:
        text = "🔁 <b>Repeat</b> (the first send was not confirmed)\n" + text
    OUTCOME["last"] = "unknown"
    try:
        url = f"https://api.telegram.org/bot{tok}/sendMessage"
        r = requests.post(url, json={"chat_id": chat, "text": text, "parse_mode": "HTML",
                                     "disable_web_page_preview": True}, timeout=15)
        if not r.ok and r.status_code == 400:
            # formatting problem -> never lose the alert: send it again as plain text
            plain = html.unescape(re.sub(r"</?(b|i|pre|code)>", "", text))
            r = requests.post(url, json={"chat_id": chat, "text": plain,
                                         "disable_web_page_preview": True}, timeout=15)
        if not r.ok:
            print("Telegram send failed:", r.status_code)
        OUTCOME["last"] = "ok" if r.ok else "rejected"
        return r.ok
    except requests.RequestException:
        return False   # outcome stays "unknown": the message may have arrived


def _num(x) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _rs(x) -> str:
    v = _num(x)
    return f"₹{v:,.2f}" if v is not None else "-"


def _day(x) -> str:
    """2026-12-08 -> 08 Dec (anything else is shown as it is)."""
    try:
        return datetime.strptime(str(x)[:10], "%Y-%m-%d").strftime("%d %b")
    except ValueError:
        return str(x)


def _kind(s: dict) -> str:
    return "stock option" if s.get("group") == "STOCK" or s.get("index") not in config.INDICES else "index option"


def _box(rows: list[tuple[str, str, str]]) -> str:
    """Grey monospace block with aligned columns: label, price, note."""
    w = max(len(v) for _, v, _ in rows)
    return "<pre>" + "\n".join(f"{k:<7} {v:<{w}}  {n}".rstrip() for k, v, n in rows) + "</pre>"


def _is_friday(day) -> bool:
    try:
        return pd.Timestamp(str(day)).weekday() == 4
    except Exception:
        return False


def wants_signal_alert(s: dict) -> bool:
    """False for signals that are never sent (Weak stock tier)."""
    return s.get("tier") != "Weak"


def signal_alert(s: dict) -> bool:
    """Simple entry alert: option, expiry, entry/SL/target, qty + capital, risk:reward, time (no app name)."""
    up = s["side"] == "CE"
    e, sl, tp, lot = _num(s.get("opt_entry")), _num(s.get("opt_sl")), _num(s.get("opt_tp")), _num(s.get("lot_size"))
    if s.get("tier") == "Weak":
        return False   # Weak stock signals lose money in the tests: not sent (still tracked on the dashboard)
    if s.get("tier") and s.get("itm_option"):
        return send(_stock_tier_alert(s))
    tag = "📈 Index" if _kind(s) == "index option" else "🏢 Stock"
    lines = [f"{'🟢' if up else '🔴'} <b>BUY {html.escape(str(s['option']))}</b>",
             tag,
             f"Expiry {_day(s.get('expiry'))}"]
    if e:
        pct = lambda x: f"{(x - e) / e * 100:+.1f}%" if x is not None else ""
        lines.append(_box([("Entry", _rs(e), ""), ("SL", _rs(sl), pct(sl)), ("Target", _rs(tp), pct(tp))]))
        if lot:
            lines.append(f"Qty {lot:,.0f} (1 lot) · Capital ₹{e * lot:,.0f}")
            if sl is not None and tp is not None and e > sl:
                lines.append(f"⚖️ Risk ₹{(e - sl) * lot:,.0f} → Reward ₹{(tp - e) * lot:,.0f} (1:{(tp - e) / (e - sl):.1f})")
    else:
        lines.append("⚠️ Premium not available - check the option price in your broker app first.")
    ow = _num(s.get("or_width_atr"))
    if ow is not None and _kind(s) == "index option" and ow >= config.STRATEGY["strong_or_width_atr"]:
        lines.insert(1, f"⬆️ Strong · very wide opening range ({ow:.2f} x ATR)")
    if _kind(s) == "index option" and _is_friday(s.get("day")):
        lines.insert(1, "⬆️ Strong · Friday (best day for this setup in the tests)")
    if s.get("low_vix"):
        lines.append(f"⚠️ Low volatility (VIX {s.get('vix_at')}): weaker setup - skip or take half size")
    lines.append(f"⏰ {s['signal_time']} · exit by {config.STRATEGY['exit_time']}")
    return send("\n".join(lines))


def _stock_tier_alert(s: dict) -> str:
    """Stock signal with its tier (Strong / Average / Weak): buy the option 2 strikes in-the-money, hold to the next
    day's close unless the STOCK hits its stop / target first (tiers.py)."""
    from . import tier
    up = s["side"] == "CE"
    e, lot = _num(s.get("itm_premium")), _num(s.get("lot_size"))
    risk, reward = _num(s.get("risk_pts")), None
    if risk is not None:
        reward = risk * config.STOCKS["strategy"]["reward_risk"]
    lines = [f"{'🟢' if up else '🔴'} <b>BUY {html.escape(str(s['itm_option']))}</b>",
             f"🏢 Stock · <b>{tier.tag(s)}</b>",
             f"Expiry {_day(s.get('expiry'))} · 2 strikes in-the-money"]
    if e and lot:
        lines.append(f"Premium ≈ {_rs(e)} · Qty {lot:,.0f} (1 lot) · Capital ₹{e * lot:,.0f}")
    else:
        lines.append("⚠️ Premium not available - check the option price in your broker app first.")
    lines.append(_box([("Stock", _rs(s.get("entry")), "entry"), ("SL", _rs(s.get("sl")), "exit if hit"),
                       ("Target", _rs(s.get("tp")), "exit if hit")]))
    if risk and reward:
        lines.append(f"⚖️ Stock risk {_rs(risk)} → reward {_rs(reward)} (1:{reward / risk:.0f}) · SL {s.get('sl_pct')}% away")
    lines.append(f"⏰ {s['signal_time']} · else sell next trading day at {config.STRATEGY['exit_time']}")
    return "\n".join(lines)


def result_alert(s: dict) -> bool:
    """Format and attempt delivery of an existing result alert."""
    res, pts, lot = s.get("result"), _num(s.get("opt_points")), _num(s.get("lot_size"))
    head = {"TP": "✅ <b>TARGET HIT", "SL": "❌ <b>STOP-LOSS HIT",
            "TIME": f"⏱️ <b>CLOSED AT {config.STRATEGY['exit_time']}"}.get(res, f"ℹ️ <b>{html.escape(str(res))}")
    if res == "SL" and s.get("breakeven"):
        head = "🟰 <b>STOPPED AT COST"
    net = None
    try:
        from . import analysis
        net = analysis.net_pnl(s) if lot else None
    except Exception:
        net = None
    if net is not None:
        head += f" · {'+' if net > 0 else '-' if net < 0 else ''}₹{abs(net):,.0f} net"
    elif pts is not None:
        amt = pts * lot if lot else pts
        head += f" · {'+' if amt > 0 else '-' if amt < 0 else ''}₹{abs(amt):,.{0 if lot else 2}f}" + ("" if lot else "/unit")
    r = _num(s.get("r"))
    if r is not None:
        head += f" · {r:+.1f}R"
    tier = f" · {s['tier']} tier" if s.get("tier") else ""
    lines = [head + "</b>", "━━━━━━━━━━━━━━━━",
             f"<b>{html.escape(str(s.get('option', '')))}</b>{tier}",
             _box([("Bought", _rs(s.get("opt_entry")), str(s.get("signal_time") or "")),
                   ("Sold", _rs(s.get("opt_exit")), str(s.get("exit_time") or ""))])]
    return send("\n".join(lines))
