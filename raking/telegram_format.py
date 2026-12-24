"""Pure read-only Telegram alert presentation; no transport or order calls."""
from __future__ import annotations

from datetime import datetime
import html
import math
import re

import pandas as pd

from . import config


# Raw provider diagnostics, credentials and arbitrary URLs are not alert content.
_UNSAFE = re.compile(r"(?i)(api[_ -]?key|access[_ -]?token|refresh[_ -]?token|password|secret|chat[_ -]?id|bearer\s|https?://|[0-9]{6,12}:[A-Za-z0-9_-]{30,}|[A-Za-z0-9_-]{48,}|@)")


def safe_text(value: object) -> str:
    """Escape source text for Telegram HTML; redact credential-like or private text."""
    raw = str(value) if value is not None else ""
    if _UNSAFE.search(raw):
        return "[redacted]"
    raw = re.sub(re.escape(config.APP_NAME), "", raw, flags=re.IGNORECASE)
    return html.escape(" ".join(raw.split())[:240])


def _num(x) -> float | None:
    try:
        value = float(x)
        return value if not isinstance(x, bool) and math.isfinite(value) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _rs(x) -> str:
    v = _num(x)
    return f"₹{v:,.2f}" if v is not None else "-"


def _day(x) -> str:
    """2026-12-08 -> 08 Dec (anything else is shown as it is)."""
    try:
        return datetime.strptime(str(x)[:10], "%Y-%m-%d").strftime("%d %b")
    except ValueError:
        return safe_text(x) or "-"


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
    return s.get("tier") != "Weak" and not s.get("blocked")


def format_signal_alert(s: dict) -> str | None:
    """Simple entry alert: option, expiry, entry/SL/target, qty + capital, risk:reward, time (no app name)."""
    if s.get("side") not in ("CE", "PE") or not wants_signal_alert(s):
        return None
    up = s.get("side") == "CE"
    e, sl, tp, lot = _num(s.get("opt_entry")), _num(s.get("opt_sl")), _num(s.get("opt_tp")), _num(s.get("lot_size"))
    if s.get("tier") == "Weak":
        return None   # Weak stock signals are never sent (still tracked on the dashboard)
    if s.get("tier") and s.get("itm_option"):
        if safe_text(s.get("itm_option")) in ("", "[redacted]"):
            return None
        return _stock_tier_alert(s)
    if not s.get("option") or safe_text(s.get("option")) in ("", "[redacted]"):
        return None
    tag = "📈 Index" if _kind(s) == "index option" else "🏢 Stock"
    lines = [f"{'🟢' if up else '🔴'} <b>BUY {safe_text(s.get('option'))}</b>",
             tag,
             f"Expiry {_day(s.get('expiry'))}"]
    if e is not None and e > 0:
        pct = lambda x: f"{(x - e) / e * 100:+.1f}%" if x is not None else ""
        lines.append(_box([("Entry", _rs(e), ""), ("SL", _rs(sl), pct(sl)), ("Target", _rs(tp), pct(tp))]))
        if lot is not None and lot > 0:
            lines.append(f"Qty {lot:,.0f} (1 lot) · Capital ₹{e * lot:,.0f}")
            if sl is not None and tp is not None and e > sl:
                lines.append(f"⚖️ Risk ₹{(e - sl) * lot:,.0f} → Reward ₹{(tp - e) * lot:,.0f} (1:{(tp - e) / (e - sl):.1f})")
    else:
        lines.append("⚠️ Premium not available (paper record).")
    ow = _num(s.get("or_width_atr"))
    if ow is not None and _kind(s) == "index option" and ow >= config.STRATEGY["strong_or_width_atr"]:
        lines.insert(1, f"⬆️ Strong · very wide opening range ({ow:.2f} x ATR)")
    if _kind(s) == "index option" and _is_friday(s.get("day")):
        lines.insert(1, "📅 Friday (session context)")
    if s.get("low_vix"):
        vix = safe_text(s.get("vix_at")) if _num(s.get("vix_at")) is not None else "-"
        lines.append(f"⚠️ Low volatility (VIX {vix}): weaker setup (informational)")
    lines.append(f"⏰ {safe_text(s.get('signal_time')) or '-'} · exit by {config.STRATEGY['exit_time']}")
    return "\n".join(lines)


def _stock_tier_alert(s: dict) -> str:
    """Stock signal with its tier (Strong / Average / Weak): buy the option 2 strikes in-the-money, hold to the next
    day's close unless the STOCK hits its stop / target first (tiers.py)."""
    from . import tier
    label = s.get("tier")
    # Retain icons and tier names, not legacy sizing/recommendation wording.
    icon = tier.TIERS[label][0] if isinstance(label, str) and label in tier.TIERS else ""
    tier_label = f"{icon} {safe_text(label)}".strip()
    up = s.get("side") == "CE"
    e, lot = _num(s.get("itm_premium")), _num(s.get("lot_size"))
    risk, reward = _num(s.get("risk_pts")), None
    if risk is not None:
        reward = risk * config.STOCKS["strategy"]["reward_risk"]
    lines = [f"{'🟢' if up else '🔴'} <b>BUY {safe_text(s.get('itm_option'))}</b>",
             f"🏢 Stock · <b>{tier_label}</b>",
             f"Expiry {_day(s.get('expiry'))} · 2 strikes in-the-money"]
    if e is not None and e > 0 and lot is not None and lot > 0:
        lines.append(f"Premium ≈ {_rs(e)} · Qty {lot:,.0f} (1 lot) · Capital ₹{e * lot:,.0f}")
    else:
        lines.append("⚠️ Premium not available (paper record).")
    lines.append(_box([("Stock", _rs(s.get("entry")), "entry"), ("SL", _rs(s.get("sl")), "exit if hit"),
                       ("Target", _rs(s.get("tp")), "exit if hit")]))
    if risk is not None and risk > 0 and reward is not None:
        sl_pct = safe_text(s.get("sl_pct")) if _num(s.get("sl_pct")) is not None else "-"
        lines.append(f"⚖️ Stock risk {_rs(risk)} → reward {_rs(reward)} (1:{reward / risk:.0f}) · SL {sl_pct}% away")
    lines.append(f"⏰ {safe_text(s.get('signal_time')) or '-'} · else sell next trading day at {config.STRATEGY['exit_time']}")
    return "\n".join(lines)


def format_result_alert(s: dict, net: float | None = None) -> str | None:
    """Format an eligible result; monetary net is an optional caller-supplied estimate."""
    # Legacy result alerts for unblocked Weak entries remain allowed; only
    # their entry alerts are suppressed by policy.
    if s.get("side") not in ("CE", "PE") or s.get("blocked"):
        return None
    res, pts, lot = s.get("result"), _num(s.get("opt_points")), _num(s.get("lot_size"))
    res = res if isinstance(res, str) else None
    head = {"TP": "✅ <b>TARGET HIT", "SL": "❌ <b>STOP-LOSS HIT",
            "TIME": f"⏱️ <b>CLOSED AT {config.STRATEGY['exit_time']}"}.get(res, f"ℹ️ <b>{safe_text(res) or '-'}")
    if res == "SL" and s.get("breakeven"):
        head = "🟰 <b>STOPPED AT COST"
    net = _num(net)
    lot = lot if lot is not None and lot > 0 else None
    if net is not None:
        head += f" · {'+' if net > 0 else '-' if net < 0 else ''}₹{abs(net):,.0f} modeled paper net"
    elif pts is not None:
        amt = pts * lot if lot else pts
        head += f" · {'+' if amt > 0 else '-' if amt < 0 else ''}₹{abs(amt):,.{0 if lot else 2}f}" + ("" if lot else "/unit") + " recorded gross; net unavailable"
    else:
        head += " · paper net unavailable"
    r = _num(s.get("r"))
    if r is not None:
        head += f" · {r:+.1f}R"
    tier = f" · {safe_text(s['tier'])} tier" if s.get("tier") else ""
    lines = [head + "</b>", "━━━━━━━━━━━━━━━━",
             f"<b>{safe_text(s.get('option'))}</b>{tier}",
             _box([("Bought", _rs(s.get("opt_entry")), safe_text(s.get("signal_time"))),
                   ("Sold", _rs(s.get("opt_exit")), safe_text(s.get("exit_time")))])]
    return "\n".join(lines)
