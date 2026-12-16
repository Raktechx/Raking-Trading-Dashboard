"""Index entry window: do breakouts after 10:00 work? (live filters: trend + wide range), REAL option prices (Upstox Plus expired options, Oct 2024 on).

Every index opening-range breakout (EMA20/50, SL previous candle, entries to 10:00, 4R, exit 15:15),
priced with the real ATM option of the nearest expiry, then split by the live filters:
  15-min trend (EMA60/150 agreeing)   and   wide opening range (09:15-09:30 range >= 0.43 x daily ATR).
Question (8 Dec 2026): is the "narrow opening range" block still worth it with real prices?
Costs: 0.5% slippage per side + brokerage/taxes. Output: data/idxfilter_research.txt. No orders.
Run on GitHub: Actions -> backtest -> years = idxfilter
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

import idx_sim as I
import run_all2022_research as A
from run_realopt_research import SLIP, Legs, line, nearest

pd.set_option("display.width", 250)


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.12
    print(__doc__)
    exps = {}
    for idx in ("NIFTY", "BANKNIFTY", "SENSEX"):
        try:
            exps[idx] = [x for x in api.expired_expiries(idx) if x >= date(2022, 1, 1)]
        except Exception as ex:
            print(idx, "no access", type(ex).__name__)
    legs = Legs(api)
    data = I.load()
    sig = I.signals(data, last_entry="12:00")
    first = min((e[0] for e in exps.values() if e), default=None)
    if first is None:
        print("No expired-option access. Stopping.")
        return
    sig = sig[sig.day >= first]
    rows = []
    for t in sig.itertuples():
        if not exps.get(t.name):
            continue
        e = nearest(exps[t.name], t.day)
        if e is None:
            continue
        up = t.side == "CE"
        k = round(t.entry / I.STEP[t.name]) * I.STEP[t.name]
        tg = t.entry + 4 * t.risk if up else t.entry - 4 * t.risk
        ex_hm = None
        for hm, h, low, c, vx in t.path[1:]:
            if ((low <= t.sl) if up else (h >= t.sl)) or ((h >= tg) if up else (low <= tg)) or hm >= "15:15":
                ex_hm = hm
                break
        ex_hm = ex_hm or t.path[-1][0]
        b = legs.price(t.name, e, k, t.side, t.day, t.hm)
        x = legs.price(t.name, e, k, t.side, t.day, ex_hm)
        if b is None or x is None:
            continue
        lot = I.LOT[t.name]
        buy, sell = b * (1 + SLIP), x * (1 - SLIP)
        rows.append({"index": t.name, "day": t.day, "year": t.day.year, "side": t.side, "htf": t.htf, "orw": t.orw,
                     "dte": int(np.busday_count(t.day, e)),
                     "hm": t.hm, "rs": (sell - buy) * lot - A.idx_charges(buy, sell, lot, t.day)})
    T = pd.DataFrame(rows)
    print(f"\n{len(T)} of {len(sig)} signals priced with real options (missing candles: {legs.miss})\n")
    trend, wide = T.htf > 0, T.orw >= 0.43
    T["slot"] = pd.cut(T.hm.str.replace(":", "").astype(int), [0, 1000, 1030, 1100, 1200], labels=["to 10:00 (live)", "10:00-10:30", "10:30-11:00", "11:00-12:00"])
    print("Live filters (trend + wide range), by entry time:")
    for s, h in T[trend & wide].groupby("slot", observed=True):
        print(line(h, "  " + str(s)))
    print("\nTrend + range >= 0.30, by entry time:")
    for s, h in T[trend & (T.orw >= 0.30)].groupby("slot", observed=True):
        print(line(h, "  " + str(s)))
    print("\nLive filters, entry window cumulative:")
    for lab, lim in (("to 10:00", 1000), ("to 10:30", 1030), ("to 11:00", 1100), ("to 12:00", 1200)):
        print(line(T[trend & wide & (T.hm.str.replace(":", "").astype(int) <= lim)], "  " + lab))


if __name__ == "__main__":
    main()
