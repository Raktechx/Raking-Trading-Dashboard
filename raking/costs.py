"""Single date-aware charges + lot-size history (WP1 #48, PR1).

Paper/research only. Rates consolidated from run_optbuy_research.py (the only
script with the Apr-2026 step) and raking/analysis.py COSTS/FUT_COSTS.
No live numbers change until callers migrate in later PRs.
"""
from datetime import date

# STT fractions (sell side): options on premium, futures on turnover.
_STT_OPT = [(date(2024, 10, 1), 0.000625), (date(2026, 4, 1), 0.0010), (None, 0.0015)]
_STT_FUT = [(date(2024, 10, 1), 0.000125), (date(2026, 4, 1), 0.0002), (None, 0.0005)]

def _rate(table, d):
    for until, r in table:
        if until is None or d < until:
            return r
    return table[-1][1]

def stt_opt_rate(d): return _rate(_STT_OPT, d)
def stt_fut_rate(d): return _rate(_STT_FUT, d)

def opt_charges(buy, sell, lot, d, brokerage_round_trip=80.0):
    exch = (0.0005 if d < date(2024, 10, 1) else 0.00035) * (buy + sell) * lot
    return brokerage_round_trip + stt_opt_rate(d) * sell * lot + exch \
        + 0.00003 * buy * lot + 0.18 * (brokerage_round_trip + exch)

def fut_charges(buy, sell, lot, d, brokerage_round_trip=80.0):
    exch = 0.000017 * (buy + sell) * lot
    return brokerage_round_trip + stt_fut_rate(d) * sell * lot + exch \
        + 0.00002 * buy * lot + 0.18 * (brokerage_round_trip + exch) + 0.0002 * buy * lot

# Index lot-size history (effective date -> lot). Sensex 20->25 on 31 Dec 2026
# is the dated risk flagged in #36/#48; verify against exchange circular before
# relying on the future entry. Unknown symbol/date -> None, never guess.
LOT_HISTORY = {
    # Only entries verified in team research (#36/#48) are seeded; extend
    # from exchange circulars, do not guess historical lots.
    "NIFTY": [(date(2025, 1, 1), 25)],
    "SENSEX": [(date(2025, 1, 1), 20), (date(2026, 12, 31), 25)],
}

def lot_size(symbol, d):
    rows = LOT_HISTORY.get(str(symbol).upper())
    if not rows:
        return None
    out = None
    for eff, lot in rows:
        if d >= eff:
            out = lot
    return out
