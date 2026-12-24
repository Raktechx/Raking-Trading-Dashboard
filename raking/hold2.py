"""Shadow test (8 Dec 2026): stock option signals held up to 2 more days instead of the 15:15 exit.

run_stockhold_research.py (2022-26, live rules, overnight gaps sold at the open): same SL / 3R target, exit at
the close of the 2nd day after entry -> +Rs 5.46L vs +Rs 4.52L same-day, 2025-26 +Rs 2.03L vs +Rs 1.09L.
Alerts stay same-day; this only records what the 2-day hold WOULD have made (fields h2_*), for 1-2 months.

Per signal:  h2_result  OPEN / TP / SL / SLgap / TIME / SAME (closed on day 0 exactly like the real trade)
             h2_day     trading days held after the signal day (0, 1, 2)
             h2_exit, h2_exit_day, h2_exit_time, h2_opt_exit, h2_pnl (1 lot, after costs)
"""
from __future__ import annotations

from . import analysis, config

HOLD_DAYS = 2


def start(s: dict) -> None:
    """Called once the real (same-day) result is known."""
    if s.get("h2_result") or s.get("result") in (None, "OPEN"):
        return
    if s["result"] in ("TP", "SL"):          # day 0 stop / target: identical to the real trade
        s.update(h2_result="SAME", h2_day=0, h2_exit=s.get("exit"), h2_exit_day=s["day"],
                 h2_exit_time=s.get("exit_time"), h2_opt_exit=s.get("opt_exit"))
        s["h2_pnl"] = pnl(s)
    else:                                    # 15:15 exit in real life -> the shadow trade stays open overnight
        s.update(h2_result="OPEN", h2_day=0, h2_last=s["day"])


def walk(s: dict, bars: list[tuple], final: bool, exit_hm: str | None = None) -> dict | None:
    """bars: (hm, open, high, low, close) of ONE later day, in time order.
    Gap through the stop at the first candle -> sold at the open. SL before TP in the same candle."""
    exit_hm = exit_hm or config.STRATEGY["exit_time"]
    up = s["side"] == "CE"
    sl, tp = float(s["sl"]), float(s["tp"])
    for n, (hm, o, h, lo, c) in enumerate(bars):
        if n == 0 and ((o <= sl) if up else (o >= sl)):
            return {"h2_result": "SLgap", "h2_exit": round(float(o), 2), "h2_exit_time": hm}
        if (lo <= sl) if up else (h >= sl):
            return {"h2_result": "SL", "h2_exit": sl, "h2_exit_time": hm}
        if (h >= tp) if up else (lo <= tp):
            return {"h2_result": "TP", "h2_exit": tp, "h2_exit_time": hm}
        if final and hm >= exit_hm:
            return {"h2_result": "TIME", "h2_exit": round(float(c), 2), "h2_exit_time": hm}
    return None


def pnl(s: dict) -> float | None:
    """Return paper carry P&L when the required premium and lot fields exist."""
    oe, ox = s.get("opt_entry"), s.get("h2_opt_exit")
    if oe is None or ox is None:
        return None
    v = analysis.net_pnl({**s, "opt_exit": ox, "opt_points": round(float(ox) - float(oe), 2)})
    return round(v, 2) if v is not None else None


def open_carry(saved: dict, tday: str) -> list[dict]:
    """Return still-open carry records from earlier dates."""
    return [s for s in saved.values() if s.get("h2_result") == "OPEN" and s.get("day") != tday]


def summary(saved: dict, since: str | None = None) -> str | None:
    """One Telegram line: closed shadow trades vs the same signals' real same-day result."""
    done = [s for s in saved.values() if s.get("h2_result") not in (None, "OPEN") and not s.get("blocked")
            and (since is None or s["day"] >= since) and s.get("h2_pnl") is not None]
    if not done:
        return None
    real = sum(analysis.net_pnl(s) or 0 for s in done)
    h2 = sum(s["h2_pnl"] for s in done)
    return (f"🧪 2-day hold test: {len(done)} trades · same-day ₹{real:+,.0f} vs hold-2-days ₹{h2:+,.0f} "
            f"({'hold better' if h2 > real else 'same-day better' if h2 < real else 'equal'})")
