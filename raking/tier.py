"""Stock option signal tiers (15 Dec 2026): Strong / Average / Weak, plus the in-the-money option to buy.

Real option prices, Nov 2024 - Nov 2026 (run_stockwf_research.py), improved method = buy the option 2 strikes
in-the-money and hold to the next day's 15:15 close unless the stock hits its SL / 3R target first:
  Strong   stock SL >= 0.85% away and 10-20 trading days to expiry (12-18 backtest: win 55%, PF 3.9, 58 trades)
  Average  stock SL >= 0.7%  away and 10-20 trading days to expiry (12-18 backtest: win 45%, PF 2.4; 10-20: 163 trades, win 42%, PF 1.9)
  Weak     everything else that passed the live filters: SL < 0.7% or expiry outside 10-20 days -> skip it
Held-out check (4 time blocks): win 48%, profit factor 2.8 on 69 trades. Alerts only - no orders.
"""
from __future__ import annotations

import numpy as np

from . import config

TIERS = {
    "Strong": ("⬆️", "take it"),
    "Average": ("↗️", "optional, half size"),
    "Weak": ("➡️", "skip it"),
}


def dte(day: str, expiry: object) -> int | None:
    """Count weekdays between the supplied date and expiry (not exchange holidays)."""
    try:
        return int(np.busday_count(str(day)[:10], str(expiry)[:10]))
    except (TypeError, ValueError):
        return None


def classify(sl_pct: float | None, days_to_expiry: int | None) -> str:
    """Return the current configured stock-option tier."""
    c = config.STOCKS["tiers"]
    if sl_pct is None or days_to_expiry is None or not (c["dte_min"] <= days_to_expiry <= c["dte_max"]):
        return "Weak"
    if sl_pct >= c["strong_min_sl_pct"]:
        return "Strong"
    return "Average" if sl_pct >= c["average_min_sl_pct"] else "Weak"


def itm_strike(chain: list[dict], atm: float, side: str, n: int | None = None) -> tuple[float, float | None] | None:
    """The strike n steps in-the-money from the ATM strike (below for a call, above for a put) and its last price."""
    n = config.STOCKS["tiers"]["itm_strikes"] if n is None else n
    rows = sorted((r for r in chain or [] if r.get("strike_price") is not None), key=lambda r: float(r["strike_price"]))
    ks = [float(r["strike_price"]) for r in rows]
    if not ks:
        return None
    i = min(range(len(ks)), key=lambda j: abs(ks[j] - float(atm)))
    j = i - n if side == "CE" else i + n
    if not 0 <= j < len(ks):
        return None
    leg = rows[j].get("call_options" if side == "CE" else "put_options") or {}
    ltp = float((leg.get("market_data") or {}).get("ltp") or 0) or None
    return ks[j], ltp


def tag(s: dict) -> str:
    """'⬆️ Strong - take it' for a stock signal, '' when it has no tier."""
    t = s.get("tier")
    if t not in TIERS:
        return ""
    icon, advice = TIERS[t]
    return f"{icon} {t} - {advice}"
