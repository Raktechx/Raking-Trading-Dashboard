"""Stock options: same-day exit (live rule) vs holding the option 1 or 2 more days. 2022 - today.

Signals: exactly the live stock rule + all current filters (the 50-stock list, 3R, entries to 10:00,
SL 0.9-1.5%, 1.5%+ stronger than Nifty, prev day / 50-day / volatility / Nifty-range filters).
Exits: stock SL or target (3R, 4R, 6R) or the close (15:15) of day 0 / 1 / 2.
Option: ATM, bought at the signal; if its monthly expiry falls inside the hold, next month is used.
Pricing per lot after costs, fair and harsh (same as run_optbuy_research.py).
Train 2022-24, test 2025-26. Output: data/stockhold_research.xlsx + summary text. No orders.
Run on GitHub: Actions -> "Raking the Trader - backtest" -> years = stockhold
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

import run_backtest_2024 as B
import run_optbuy_research as OB
import run_sigfeat_research as SF
import run_stockopt_research as SO
import run_wideuni_research as W
from raking import config

OUT = config.DATA_DIR / "stockhold_research.xlsx"
TRAIN_END = date(2024, 12, 31)
SCEN = {"fair": (1.15, 1.15, 1.0), "harsh": (1.20, 1.10, 1.5)}
SLIP = OB.IN_SLIP["ATM"]
pd.set_option("display.width", 250)


def hours_left(hm: str) -> float:
    return (15.5 - int(hm[:2]) - int(hm[3:]) / 60) / 6.25


def trade(df_days, days, t, lot, rv, hold, rr):
    """Walk the stock bars from the signal through the close of day +hold. Returns rows per pricing case."""
    up = t["side"] == "CE"
    k0 = days.index(t["day"])
    if k0 + hold >= len(days):
        return None
    last = days[k0 + hold]
    risk = abs(t["entry"] - t["sl"])
    tg = t["entry"] + rr * risk if up else t["entry"] - rr * risk
    ex, ed, eh, why = None, None, None, "TIME"
    for d in days[k0:k0 + hold + 1]:
        bars = df_days[d]
        for n_, (hm, hi, lo, cl, op) in enumerate(bars):
            if d == t["day"] and hm <= t["time"]:
                continue
            if n_ == 0 and d != t["day"] and ((op <= t["sl"]) if up else (op >= t["sl"])):
                ex, ed, eh, why = op, d, hm, "SLgap"   # opened through the stop: sold at the open
                break
            if (lo <= t["sl"]) if up else (hi >= t["sl"]):
                ex, ed, eh, why = t["sl"], d, hm, "SL"
                break
            if (hi >= tg) if up else (lo <= tg):
                ex, ed, eh, why = tg, d, hm, "TP"
                break
            if d == last and hm >= "15:15":
                ex, ed, eh = cl, d, hm
                break
        if ex is not None:
            break
    if ex is None:
        hm, _, _, cl, _ = df_days[last][-1]
        ex, ed, eh = cl, last, hm
    exp = SO.expiry_for(t["day"])
    if exp <= last:
        exp = OB.next_month_expiry(exp)
    st = SO.step(t["entry"])
    k = round(t["entry"] / st) * st
    ta = (max(np.busday_count(t["day"], exp), 0) + hours_left(t["time"])) / 252
    tb = (max(np.busday_count(ed, exp), 0) + hours_left(eh)) / 252
    out = {"why": why, "days_held": days.index(ed) - k0}
    for sc, (m0, m1, sk) in SCEN.items():
        b = SO.bs(t["entry"], k, ta, max(rv * m0, 0.2), up)
        x = SO.bs(ex, k, tb, max(rv * m1, 0.2), up)
        if b < 1:
            return None
        buy, sell = b * (1 + SLIP * sk), x * (1 - SLIP * sk)
        out[sc] = (sell - buy) * lot - SO.opt_charges(buy, sell, lot, t["day"])
    return out


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.25
    B.START = SF.START
    B.CACHE = config.CACHE_DIR / "bt2022"
    print(__doc__)
    end = date.today() - timedelta(days=1)
    n = B.prep(B.load(api, config.INDICES["NIFTY"]["spot_key"], "spot_NIFTY", end), has_vol=False)
    nctx = SF.nifty_ctx(n)
    wl = set(config.STOCKS["whitelist"])
    rows = []
    for r in api.fno_stock_futures(date.today()).to_dict("records"):
        sym = r["underlying_symbol"]
        if sym not in wl:
            continue
        try:
            df = B.prep(B.load(api, r["underlying_key"], f"eq_{sym}", end), has_vol=True)
        except Exception as e:
            print("skip", sym, type(e).__name__)
            continue
        if len(df) < 100:
            continue
        lot = int(r["lot_size"])
        ctx = pd.DataFrame(SF.stock_rows(df, sym, lot, nctx))
        if ctx.empty:
            continue
        keep = W.live(ctx)
        keys = set(zip(keep.day, keep.side, keep.time))
        rv = dict(zip(zip(keep.day, keep.side, keep.time), keep.rv20))
        cfg = {**B.BASE, "rr": 3.0, "htf": False, "last_entry": "11:30", "nifty_filter": False, "stock_sl": (0.3, 1.5)}
        sigs = [t for t in B.signals(df, sym, "Stock", cfg, None) if (t["day"], t["side"], t["time"]) in keys]
        days = sorted(df["day"].unique())
        df_days = {d: list(zip(g["hm"], g["high"], g["low"], g["close"], g["open"])) for d, g in df.groupby("day")}
        for t in sigs:
            for hold in (0, 1, 2):
                for rr in (3.0, 4.0, 6.0):
                    o = trade(df_days, days, t, lot, rv[(t["day"], t["side"], t["time"])], hold, rr)
                    if o:
                        rows.append({"sym": sym, "day": t["day"], "year": t["day"].year, "side": t["side"],
                                     "hold": hold, "rr": rr, **o})
        print(f"  {sym}: {len(sigs)} signals")
    T = pd.DataFrame(rows)
    T.to_excel(OUT, index=False)
    print(f"\n{T.groupby(['hold', 'rr']).size().max()} signals, {T.day.min()} to {T.day.max()} (ATM option, 1 lot, after costs)\n")
    print("Overnight stop gaps (sold at the open):", int((T.why == "SLgap").sum()), "trade rows")
    for (hold, rr), g in T.groupby(["hold", "rr"]):
        tr, te = g[g.day <= TRAIN_END], g[g.day > TRAIN_END]
        w, l_ = g.fair[g.fair > 0].sum(), -g.fair[g.fair <= 0].sum()
        yr = g.groupby("year").fair.sum().round(-2).astype(int).to_dict()
        print(f"hold {hold}d target {rr:g}R: n{len(g)} win {(g.fair > 0).mean() * 100:3.0f}% PF {w / max(l_, 1):4.2f} "
              f"fair {g.fair.sum():+10,.0f} harsh {g.harsh.sum():+10,.0f} | train {tr.fair.sum():+9,.0f} "
              f"test {te.fair.sum():+9,.0f} test harsh {te.harsh.sum():+9,.0f} | {yr}")


if __name__ == "__main__":
    main()
