"""Live index rule (opening-range break, wide-range days) priced with REAL option candles, split per index.

Same pricing as run_idxunion_research.py (ATM option, nearest expiry, 0.5% slippage each side + charges, 1 lot, Oct 2024 on).
Split by index, side, weekday, VIX band and opening-range band, for the 4R target exit and for no target (15:15).
Trades saved to data/idxper_research.csv.gz for offline work. Output: data/idxper_research.txt.
Run on GitHub: Actions -> backtest -> years = idxper. No orders.
"""
from __future__ import annotations

from datetime import date

import pandas as pd

import idx_sim as I
import run_all2022_research as A
import run_idxnew_research as N
from raking import config
from run_realopt_research import SLIP, Legs, line, nearest


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.12
    print(__doc__)
    exps = {i: [x for x in api.expired_expiries(i) if x >= date(2022, 1, 1)] for i in ("NIFTY", "BANKNIFTY", "SENSEX")}
    first = min(e[0] for e in exps.values() if e)
    days = N.prep(I.load())
    s = pd.read_csv(config.DATA_DIR / "idxnew_research.csv.gz")
    s["day"] = pd.to_datetime(s.day).dt.date
    st = s[(s.orw >= 0.43) & (s.day >= first) & (s.tag == "LIVE")].reset_index(drop=True)
    legs = Legs(api)
    allrows = []
    for ex in ("fix4", "none"):
        hms: list = []
        N.sim(st, days, ex, hms)
        for t, xh in zip(st.itertuples(), hms):
            e = nearest(exps[t.name], t.day) if exps.get(t.name) else None
            if e is None:
                continue
            k = round(t.entry / I.STEP[t.name]) * I.STEP[t.name]
            b, x = legs.price(t.name, e, k, t.side, t.day, t.hm), legs.price(t.name, e, k, t.side, t.day, xh)
            if b is None or x is None:
                continue
            lot = I.LOT[t.name]
            buy, sell = b * (1 + SLIP), x * (1 - SLIP)
            allrows.append({"exit": ex, "day": t.day, "year": t.day.year, "name": t.name, "side": t.side, "hm": t.hm,
                            "wd": pd.Timestamp(t.day).weekday(), "vix": t.vix, "orw": t.orw, "gap": t.gap,
                            "rs": (sell - buy) * lot - A.idx_charges(buy, sell, lot, t.day)})
    T = pd.DataFrame(allrows)
    T.to_csv(config.DATA_DIR / "idxper_research.csv.gz", index=False, compression="gzip")
    for ex in ("fix4", "none"):
        X = T[T["exit"] == ex]
        print(f"\n=== exit {ex}")
        print(line(X, "ALL"))
        for col in ("name", "side", "wd"):
            for v, h in X.groupby(col):
                print(line(h, f"{col}={v}"))
        for nm, h in X.groupby("name"):
            for sd, g in h.groupby("side"):
                print(line(g, f"{nm} {sd}"))
        X = X.assign(vb=pd.cut(X.vix, [0, 13, 15, 18, 99]).astype(str), ob=pd.cut(X.orw, [0.43, 0.5, 0.6, 0.8, 9]).astype(str))
        for col in ("vb", "ob"):
            for v, h in X.groupby(col):
                print(line(h, f"{col}={v}"))
    print("missing candles:", legs.miss)


if __name__ == "__main__":
    main()
