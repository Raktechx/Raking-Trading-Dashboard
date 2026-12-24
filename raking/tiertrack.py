"""Result tracking for the tiered stock-option method (15 Dec 2026).

Method: buy the option 2 strikes in-the-money (`itm_option`, premium `itm_premium`), same stock SL / 3R target,
otherwise sell at 15:15 of the next trading day. Fields written on each STOCK signal:
  t_result  OPEN / TP / SL / SLgap / TIME / EXPIRED     t_exit, t_exit_day, t_exit_time (stock price / day / time)
  t_opt_exit  ITM option premium at exit (live quote when available, else estimated from the stock move)
  t_src  quote / candle / est     t_pnl  modelled premium P&L less date-aware charges
Same-day stop / target exits are priced by estimate (entry premium + 0.7 x stock move) because the exact
ITM candle for a past minute is not stored; the next-day 15:15 exit uses the live quote of the ITM option.
All outcomes remain modelled premium outcomes, not confirmed fills. Charges use the date-aware paper
schedule in raking.costs; the calculation does not add a slippage proxy.
"""
from __future__ import annotations

import pandas as pd

from . import config, costs, hold2

EST_DELTA = 0.7
HOLD_DAYS = int((config.STOCKS.get("tiers") or {}).get("hold_days", 1))


def _ok(s: dict) -> bool:
    return bool(s.get("tier") and s.get("itm_premium") and not s.get("blocked"))


def _est_exit(s: dict, stock_exit: float) -> float:
    move = (float(stock_exit) - float(s["entry"])) * (1 if s["side"] == "CE" else -1)
    return max(round(float(s["itm_premium"]) + EST_DELTA * move, 2), 0.05)


def _close(s: dict, res: str, px, day: str, hm: str | None, opt_px=None) -> None:
    s.update(t_result=res, t_exit=px, t_exit_day=day, t_exit_time=hm)
    if opt_px:
        s.update(t_opt_exit=round(float(opt_px), 2), t_src="quote")
    elif px is not None:
        s.update(t_opt_exit=_est_exit(s, px), t_src="est")
    s["t_pnl"] = pnl(s)


def start(s: dict) -> None:
    """Called once the real same-day result is known."""
    if s.get("t_result") or not _ok(s) or s.get("result") in (None, "OPEN"):
        return
    if s["result"] in ("TP", "SL"):
        _close(s, s["result"], s.get("exit"), s["day"], s.get("exit_time"))
    else:
        s.update(t_result="OPEN", t_day=0, t_last=s["day"])


def refine(s: dict, candles: pd.DataFrame | None) -> bool:
    """Replace an estimated exit premium with the real ITM option candle that closed at the exit time."""
    if s.get("t_src") != "est" or not s.get("t_exit_time") or candles is None or len(candles) == 0:
        return False
    hm = candles["ts"] + pd.Timedelta(minutes=5)
    row = candles[hm.dt.strftime("%H:%M") == s["t_exit_time"]]
    if row.empty or not float(row["close"].iloc[-1]) > 0:
        return False
    s.update(t_opt_exit=round(float(row["close"].iloc[-1]), 2), t_src="candle")
    s["t_pnl"] = pnl(s)
    return True


def open_carry(saved: dict, tday: str) -> list[dict]:
    """Return still-open tier-tracked records from previous dates."""
    return [s for s in saved.values() if s.get("t_result") == "OPEN" and s.get("day") != tday]


def walk(s: dict, bars: list[tuple], final: bool) -> dict | None:
    """Evaluate the existing carry model and translate its result to tier-tracking fields."""
    hit = hold2.walk(s, bars, final)
    return {k.replace("h2_", "t_", 1): v for k, v in hit.items()} if hit else None


def pnl(s: dict) -> float | None:
    """Return tracked paper P&L when premium, lot and applicable costs are available."""
    oe, ox = s.get("itm_premium"), s.get("t_opt_exit")
    if oe is None or ox is None or not s.get("lot_size"):
        return None
    try:
        trade_day = pd.Timestamp(s.get("t_exit_day") or s["day"]).date()
        gross = (float(ox) - float(oe)) * int(s["lot_size"])
        charges = costs.opt_charges(float(oe), float(ox), int(s["lot_size"]), trade_day)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    return round(gross - charges, 2)


def apply_hit(s: dict, hit: dict, tday: str, quote_px: float | None = None) -> None:
    """Apply a detected tier-tracking exit to the record."""
    _close(s, hit["t_result"], hit["t_exit"], tday, hit["t_exit_time"], quote_px if hit["t_result"] == "TIME" else None)


def summary(saved: dict, since: str | None = None) -> str | None:
    """Return the existing tier performance summary for completed unblocked records."""
    done = [s for s in saved.values() if s.get("t_pnl") is not None and not s.get("blocked")
            and (since is None or s["day"] >= since)]
    if not done:
        return None
    parts = []
    values = [(s, pnl(s)) for s in done]
    unknown = sum(v is None for _, v in values)
    if unknown:
        parts.append(f"Unknown P&L (excluded): {unknown}")
    for t in ("Strong", "Average", "Weak"):
        for src, label in (("quote", "quote-derived"), ("candle", "candle-derived"), ("est", "delta-estimated"), (None, "source unknown")):
            g = [v for s, v in values if v is not None and s.get("tier") == t
                 and (s.get("t_src") if s.get("t_src") in ("quote", "candle", "est") else None) == src]
            if g:
                w = sum(1 for v in g if v > 0)
                parts.append(f"{t} / {label}: {len(g)} · {w * 100 // len(g)}% · ₹{sum(g):+,.0f}")
    return ("📊 ITM-2 premium method: date-aware modelled charges; no slippage added; "
            "quote/candle/estimated premiums are not confirmed fills\n" + "\n".join(parts))
