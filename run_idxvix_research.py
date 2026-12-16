"""LIVE index signal (wide range) split by India VIX at entry, REAL option prices (Oct 2024 on), 4R and no-target exits.
Output: data/idxvix_research.txt. Run on GitHub: Actions -> backtest -> years = idxvix. No orders."""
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
    st = s[(s.tag == "LIVE") & (s.orw >= 0.43) & (s.day >= first)].reset_index(drop=True)
    legs = Legs(api)
    for ex in ("fix4", "none"):
        hms: list = []
        N.sim(st, days, ex, hms)
        rows = []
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
            rows.append({"day": t.day, "year": t.day.year, "vix": t.vix, "side": t.side, "htf": t.htf,
                         "rs": (sell - buy) * lot - A.idx_charges(buy, sell, lot, t.day)})
        T = pd.DataFrame(rows)
        print(f"\n=== exit {ex}")
        for lab, m in (("all wide-range", T.vix == T.vix), ("VIX < 13", T.vix < 13), ("VIX 13-15", (T.vix >= 13) & (T.vix < 15)),
                       ("VIX < 15", T.vix < 15), ("VIX >= 15", T.vix >= 15), ("VIX 15-20", (T.vix >= 15) & (T.vix < 20)),
                       ("VIX >= 20", T.vix >= 20), ("VIX >= 15 + htf agrees", (T.vix >= 15) & (T.htf > 0))):
            print(line(T[m], lab))
    print("missing candles:", legs.miss)


if __name__ == "__main__":
    main()
