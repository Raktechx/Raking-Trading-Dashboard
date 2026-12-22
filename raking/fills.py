"""Honest fill model (WP1 #48, PR2). Paper/research only.

Entry/exit worsening as % of premium, next-bar entry helper, bid/ask fill.
No live numbers change until callers migrate.
"""
def worsen_entry(price, pct): return price * (1 + pct / 100)
def worsen_exit(price, pct): return price * (1 - pct / 100)

def bid_ask_fill(bid, ask, side):
    """Buy at ask, sell at bid; None if quote invalid/crossed."""
    if bid is None or ask is None or bid <= 0 or ask < bid:
        return None
    return ask if side == "buy" else bid

def next_bar_entry(bars, signal_idx):
    """First bar strictly after signal bar; None if none (no same-candle fill)."""
    i = signal_idx + 1
    return bars[i] if 0 <= i < len(bars) else None

def round_trip_pnl(entry, exit_, lot, charges, slippage_pct=0.0):
    e, x = worsen_entry(entry, slippage_pct), worsen_exit(exit_, slippage_pct)
    return (x - e) * lot - charges
