"""Telegram alerts (free). Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in Settings / .env."""
from __future__ import annotations

import html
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


def send(text: str) -> bool:
    tok, chat = _creds()
    if not tok or not chat:
        return False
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
        return r.ok
    except requests.RequestException:
        return False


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


def signal_alert(s: dict) -> bool:
    up = s["side"] == "CE"
    e, sl, tp, lot = _num(s.get("opt_entry")), _num(s.get("opt_sl")), _num(s.get("opt_tp")), _num(s.get("lot_size"))
    lines = [f"{'🟢' if up else '🔴'} <b>BUY {'CALL' if up else 'PUT'} — {html.escape(str(s['option']))}</b>",
             f"⚡ <i>{config.APP_NAME} · Intraday {_kind(s)} · exp {_day(s.get('expiry'))}</i>"]
    if s.get("grade"):
        lines.append(f"⭐ Grade <b>{s['grade']}</b> · {s.get('score')}/100")
    if e:
        pct = lambda x: f"{(x - e) / e * 100:+.1f}%" if x is not None else ""
        lines.append(_box([("Entry", _rs(e), ""), ("SL", _rs(sl), pct(sl)), ("Target", _rs(tp), pct(tp))]))
        if lot:
            lines.append(f"📦 1 lot {lot:,.0f} qty · 💰 Capital ₹{e * lot:,.0f}")
            if sl is not None and tp is not None and e > sl:
                lines.append(f"⚖️ Risk ₹{(e - sl) * lot:,.0f} → Reward ₹{(tp - e) * lot:,.0f} "
                             f"<b>(1:{(tp - e) / (e - sl):.1f})</b>")
    else:
        lines.append("⚠️ Premium not available - check the option price in your broker app first.")
    lines.append(f"⏰ Signal {s['signal_time']} · square off by {config.STRATEGY['exit_time']}")
    return send("\n".join(lines))


def result_alert(s: dict) -> bool:
    res, pts, lot = s.get("result"), _num(s.get("opt_points")), _num(s.get("lot_size"))
    head = {"TP": "✅ <b>TARGET HIT", "SL": "❌ <b>STOP-LOSS HIT",
            "TIME": f"⏱️ <b>CLOSED AT {config.STRATEGY['exit_time']}"}.get(res, f"ℹ️ <b>{html.escape(str(res))}")
    if res == "SL" and s.get("breakeven"):
        head = "🟰 <b>STOPPED AT COST"
    if pts is not None:
        amt = pts * lot if lot else pts
        head += f" · {'+' if amt > 0 else '-' if amt < 0 else ''}₹{abs(amt):,.{0 if lot else 2}f}" + ("" if lot else "/unit")
    r = _num(s.get("r"))
    res_txt = (f"{'+' if pts >= 0 else '-'}₹{abs(pts):,.2f}/unit" if pts is not None else "-") + \
              (f" · {r:+.1f}R" if r is not None else "")
    lines = [head + "</b>",
             f"<b>{html.escape(str(s.get('option', '')))}</b> · <i>{config.APP_NAME} · Intraday</i>",
             _box([("Bought", _rs(s.get("opt_entry")), str(s.get("signal_time") or "")),
                   ("Sold", _rs(s.get("opt_exit")), str(s.get("exit_time") or ""))]),
             f"📊 {res_txt}" + (f" · lot {lot:,.0f} qty" if lot else "")]
    return send("\n".join(lines))
