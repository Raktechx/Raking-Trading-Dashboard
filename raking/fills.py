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
from typing import Sequence, TypeVar, cast

T = TypeVar("T")

def _finite(v, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{name} must be a finite number")
    return float(v)

def _pct(pct):
    pct = _finite(pct, "slippage_pct")
    if pct < 0 or pct >= 100:
        raise ValueError("slippage_pct must be in [0, 100)")
    return pct

def worsen_entry(price: float, pct: float) -> float:
    """Apply an adverse percentage slippage proxy to a paper entry premium."""
    price = _finite(price, "price")
    if price <= 0:
        raise ValueError("price must be positive")
    return price * (1 + _pct(pct) / 100)

def worsen_exit(price: float, pct: float) -> float:
    """Apply an adverse percentage slippage proxy to a paper exit premium."""
    price = _finite(price, "price")
    if price <= 0:
        raise ValueError("price must be positive")
    return price * (1 - _pct(pct) / 100)

def bid_ask_fill(bid: float | None, ask: float | None, side: str) -> float | None:
    """Buy at ask, sell at bid; None if quote missing/invalid/crossed.
    Invalid side raises ValueError (never silently treated as sell)."""
    if side not in ("buy", "sell"):
        raise ValueError("side must be 'buy' or 'sell'")
    for q in (bid, ask):
        if q is None or isinstance(q, bool) or not isinstance(q, (int, float)) \
                or not math.isfinite(q) or q <= 0:
            return None
    # The preceding loop validated both quotes; cast only narrows static types.
    ask_value, bid_value = cast(float, ask), cast(float, bid)
    if ask_value < bid_value:
        return None
    return ask_value if side == "buy" else bid_value

def next_bar_entry(bars: Sequence[T], signal_idx: int) -> T | None:
    """First bar strictly after signal bar; None if none (no same-candle fill).
    Invalid signal index (negative, bool, non-int, out of range) raises."""
    if isinstance(signal_idx, bool) or not isinstance(signal_idx, int):
        raise ValueError("signal_idx must be an int")
    if signal_idx < 0 or signal_idx >= len(bars):
        raise ValueError("signal_idx out of range")
    i = signal_idx + 1
    return bars[i] if i < len(bars) else None

def round_trip_pnl(entry: float, exit_: float, lot: float, charges: float, slippage_pct: float = 0.0) -> float:
    """Calculate paper round-trip net P&L using the supplied lot, costs and slippage proxy."""
    lot = _finite(lot, "lot")
    charges = _finite(charges, "charges")
    if lot <= 0 or charges < 0:
        raise ValueError("lot must be positive, charges non-negative")
    e, x = worsen_entry(entry, slippage_pct), worsen_exit(exit_, slippage_pct)
    return (x - e) * lot - charges
