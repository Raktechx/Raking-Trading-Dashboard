"""Honest fill model (WP1 #48, PR2). Paper/research only.

Entry/exit worsening as % of premium, next-bar entry helper, bid/ask fill.
No live numbers change until callers migrate.

Scope/labels: bid_ask_fill is executable only when bid/ask are real
point-in-time quotes; worsen_* / round_trip_pnl slippage is a PROXY
(spread-scaled proxy still to be calibrated in WP1/WP3), never label
proxy P&L as executable. Invalid inputs raise ValueError (fail closed),
missing/invalid quotes return None.
"""
import math

def _finite(v, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{name} must be a finite number")
    return float(v)

def _pct(pct):
    pct = _finite(pct, "slippage_pct")
    if pct < 0 or pct >= 100:
        raise ValueError("slippage_pct must be in [0, 100)")
    return pct

def worsen_entry(price, pct):
    price = _finite(price, "price")
    if price <= 0:
        raise ValueError("price must be positive")
    return price * (1 + _pct(pct) / 100)

def worsen_exit(price, pct):
    price = _finite(price, "price")
    if price <= 0:
        raise ValueError("price must be positive")
    return price * (1 - _pct(pct) / 100)

def bid_ask_fill(bid, ask, side):
    """Buy at ask, sell at bid; None if quote missing/invalid/crossed.
    Invalid side raises ValueError (never silently treated as sell)."""
    if side not in ("buy", "sell"):
        raise ValueError("side must be 'buy' or 'sell'")
    for q in (bid, ask):
        if q is None or isinstance(q, bool) or not isinstance(q, (int, float)) \
                or not math.isfinite(q) or q <= 0:
            return None
    if ask < bid:
        return None
    return ask if side == "buy" else bid

def next_bar_entry(bars, signal_idx):
    """First bar strictly after signal bar; None if none (no same-candle fill).
    Invalid signal index (negative, bool, non-int, out of range) raises."""
    if isinstance(signal_idx, bool) or not isinstance(signal_idx, int):
        raise ValueError("signal_idx must be an int")
    if signal_idx < 0 or signal_idx >= len(bars):
        raise ValueError("signal_idx out of range")
    i = signal_idx + 1
    return bars[i] if i < len(bars) else None

def round_trip_pnl(entry, exit_, lot, charges, slippage_pct=0.0):
    lot = _finite(lot, "lot")
    charges = _finite(charges, "charges")
    if lot <= 0 or charges < 0:
        raise ValueError("lot must be positive, charges non-negative")
    e, x = worsen_entry(entry, slippage_pct), worsen_exit(exit_, slippage_pct)
    return (x - e) * lot - charges
