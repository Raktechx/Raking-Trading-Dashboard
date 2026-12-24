"""Single date-aware charges + lot-size history (WP1 #48, PR1).

Paper/research only. Rates consolidated from run_optbuy_research.py (the only
script with the Apr-2026 step) and raking/analysis.py COSTS/FUT_COSTS.
No live numbers change until callers migrate in later PRs.

Lot sizes are keyed by CONTRACT EXPIRY date, not trade date: during a
transition both sizes trade at once (e.g. SENSEX Dec-2026 expiries lot 20,
Jan-2027+ expiries lot 25, BSE Notice 20260930-58 dated 30 Sep 2026).
WP8 (PR #63) validates the live contract record; this module is the
research/history source. Reconcile the two, do not duplicate: live code
must cross-check its contract lot against lot_size() for that expiry and
fail closed on mismatch. WP9 (#56) verified the exchange/stamp/SEBI/GST
rates against NSE/BSE and broker sources on 23 Dec 2026.

Brokerage default is Rs 80 round trip (Rs 40 per order), deliberately
conservative: the typical flat fee is Rs 20 per executed order (Rs 40
round trip), so reports using the default assume twice the flat fee.
"""
from datetime import date
import math

# STT fractions (sell side): options on premium, futures on turnover.
_STT_OPT = [(date(2024, 10, 1), 0.000625), (date(2026, 4, 1), 0.0010), (None, 0.0015)]
_STT_FUT = [(date(2024, 10, 1), 0.000125), (date(2026, 4, 1), 0.0002), (None, 0.0005)]

def _rate(table, d):
    for until, r in table:
        if until is None or d < until:
            return r
    return table[-1][1]

def stt_opt_rate(d: date) -> float:
    """Return the date-specific option STT rate fraction."""
    return _rate(_STT_OPT, d)
def stt_fut_rate(d: date) -> float:
    """Return the date-specific futures STT rate fraction."""
    return _rate(_STT_FUT, d)

# NSE equity-option exchange charge per side, fraction of premium (incl. 0.01/cr IPFT from Mar 2026).
# 0.05% before 1 Oct 2024; 0.03503% from 1 Oct 2024; 0.0355299% from 1 Mar 2026 (NSE/FA/73061).
_EXCH_OPT = [(date(2024, 10, 1), 0.0005), (date(2026, 3, 1), 0.0003503), (None, 0.000355299)]
# BSE Sensex/Bankex option exchange charge per side, fraction of premium:
# 0.0325% (Rs 3,250/crore) from 1 Oct 2024 (BSE notice 20240927-37) to
# 31 Dec 2026; 0.0355% (Rs 3,550/crore) from 1 Jan 2027 (BSE revision,
# WP9 #56). No verified BSE rate before 1 Oct 2024: fail closed rather
# than extrapolate. Symbol-based: only these BSE index symbols use it;
# every other symbol (and no symbol) keeps the NSE rate.
_EXCH_OPT_BSE = [(date(2027, 1, 1), 0.000325), (None, 0.000355)]
_BSE_RATE_FROM = date(2024, 10, 1)
_BSE_SYMBOLS = {"SENSEX", "BANKEX"}
SEBI_FEE = 0.000001  # Rs 10 per crore of turnover, both sides

def exch_opt_rate(d: date, symbol: str | None = None) -> float:
    """Option exchange-charge fraction of premium for `symbol` on date `d`."""
    if symbol is not None and str(symbol).strip().upper() in _BSE_SYMBOLS:
        if d < _BSE_RATE_FROM:
            raise ValueError(
                "no verified BSE option exchange rate before 2024-10-01")
        return _rate(_EXCH_OPT_BSE, d)
    return _rate(_EXCH_OPT, d)

def _check(buy, sell, lot, brokerage):
    for v in (buy, sell, lot, brokerage):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError("charges inputs must be finite numbers")
    if buy < 0 or sell < 0 or lot <= 0 or brokerage < 0:
        raise ValueError("charges inputs must be non-negative, lot positive")

def opt_charges_detail(buy: float, sell: float, lot: float, d: date, brokerage_round_trip: float = 80.0, symbol: str | None = None) -> dict[str, float]:
    """Itemised option round-trip charges; components sum to total.

    `symbol` selects the exchange rate (SENSEX/BANKEX use the BSE rate;
    omitted/other symbols use NSE). Brokerage default Rs 80 round trip is
    deliberately conservative (twice the Rs 20/order flat fee); see module
    docstring.
    """
    _check(buy, sell, lot, brokerage_round_trip)
    exch = exch_opt_rate(d, symbol) * (buy + sell) * lot
    sebi = SEBI_FEE * (buy + sell) * lot
    parts = {
        "brokerage": float(brokerage_round_trip),
        "stt": stt_opt_rate(d) * sell * lot,
        "exchange": exch,
        "stamp": 0.00003 * buy * lot,
        "sebi": sebi,
        "gst": 0.18 * (brokerage_round_trip + exch + sebi),
    }
    parts["total"] = sum(parts.values())
    return parts

def fut_charges_detail(buy: float, sell: float, lot: float, d: date, brokerage_round_trip: float = 80.0) -> dict[str, float]:
    """Itemised futures round-trip charges; components sum to total."""
    _check(buy, sell, lot, brokerage_round_trip)
    exch = 0.0000183 * (buy + sell) * lot
    sebi = SEBI_FEE * (buy + sell) * lot
    parts = {
        "brokerage": float(brokerage_round_trip),
        "stt": stt_fut_rate(d) * sell * lot,
        "exchange": exch,
        "stamp": 0.00002 * buy * lot,
        "gst": 0.18 * (brokerage_round_trip + exch + sebi),
        "sebi": sebi,
    }
    parts["total"] = sum(parts.values())
    return parts

def opt_charges(buy: float, sell: float, lot: float, d: date, brokerage_round_trip: float = 80.0, symbol: str | None = None) -> float:
    """Return total paper option round-trip charges for the supplied inputs."""
    return opt_charges_detail(buy, sell, lot, d, brokerage_round_trip, symbol)["total"]

def fut_charges(buy: float, sell: float, lot: float, d: date, brokerage_round_trip: float = 80.0) -> float:
    """Return total paper futures round-trip charges for the supplied inputs."""
    return fut_charges_detail(buy, sell, lot, d, brokerage_round_trip)["total"]

# (first expiry with this lot, lot, source). Unknown symbol/expiry -> None.
LOT_HISTORY = {
    "NIFTY": [(date(2026, 1, 1), 65, "NSE/FAOP/70616 3 Oct 2025 (verify before live use)")],
    "BANKNIFTY": [(date(2026, 1, 1), 30, "NSE circular, Jan 2026 lot revision (verify before live use)")],
    "SENSEX": [
        (date(2025, 1, 1), 20, "BSE notice 20241021-13"),
        (date(2027, 1, 1), 25, "BSE Notice 20260930-58 30 Sep 2026, Jan-2027+ expiries"),
    ],
}

def lot_size(symbol: str, expiry: date | None) -> int | None:
    """Lot for a contract expiring on `expiry`; None if unknown, never guess."""
    rows = LOT_HISTORY.get(str(symbol).upper())
    if not rows or expiry is None:
        return None
    out = None
    for eff, lot, _src in rows:
        if expiry >= eff:
            out = lot
    return out

def lot_source(symbol: str, expiry: date | None) -> str | None:
    """Return the lot-history evidence label for this contract expiry, if known."""
    rows = LOT_HISTORY.get(str(symbol).upper())
    if not rows or expiry is None:
        return None
    out = None
    for eff, _lot, src in rows:
        if expiry >= eff:
            out = src
    return out
