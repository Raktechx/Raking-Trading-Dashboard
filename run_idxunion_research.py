"""Index setups priced with REAL option candles (Upstox expired options, Oct 2024 on).

Signals come from run_idxnew_research.py (data/idxnew_research.csv.gz): LIVE (opening-range break), PDHL (previous-day
high/low break) and VWAPPB (VWAP / EMA20 pullback), all with the live wide-range filter (opening range >= 0.43 x daily ATR).
Compared: LIVE alone, PDHL / VWAPPB alone, and UNION (first signal of the day per index from the three). Exits: 4R target,
no target (15:15) and EMA20 trail. ATM option of the nearest expiry, 0.5% slippage each side + charges, 1 lot.
Output: data/idxunion_research.txt. Run on GitHub: Actions -> backtest -> years = idxunion. No orders.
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
    data = I.load()
    days = N.prep(data)
    s = pd.read_csv(config.DATA_DIR / "idxnew_research.csv.gz")
    s["day"] = pd.to_datetime(s.day).dt.date
    w = s[(s.orw >= 0.43) & (s.day >= first)]
    u = w[w.tag.isin(["LIVE", "PDHL", "VWAPPB"])].sort_values(["name", "day", "i"]).groupby(["name", "day"]).head(1)
    sets = {"LIVE": w[w.tag == "LIVE"], "PDHL": w[w.tag == "PDHL"], "VWAPPB": w[w.tag == "VWAPPB"], "UNION": u,
            "UNION extra (not LIVE)": u[u.tag != "LIVE"]}
    legs = Legs(api)
    for ex in ("fix4", "none", "ematrail"):
        print(f"\n=== exit {ex}")
        for lab, st in sets.items():
            st = st.reset_index(drop=True)
            hms: list = []
            N.sim(st, days, ex, hms)
            rows = []
            for t, xh in zip(st.itertuples(), hms):
                e = nearest(exps[t.name], t.day) if exps.get(t.name) else None
                if e is None:
                    continue
                k = round(t.entry / I.STEP[t.name]) * I.STEP[t.name]
                b = legs.price(t.name, e, k, t.side, t.day, t.hm)
                x = legs.price(t.name, e, k, t.side, t.day, xh)
                if b is None or x is None:
                    continue
                lot = I.LOT[t.name]
                buy, sell = b * (1 + SLIP), x * (1 - SLIP)
                rows.append({"day": t.day, "year": t.day.year, "side": t.side, "name": t.name, "tag": t.tag,
                             "rs": (sell - buy) * lot - A.idx_charges(buy, sell, lot, t.day)})
            T = pd.DataFrame(rows)
            print(line(T, f"{lab} ({len(st)} sig)"))
            if lab == "UNION" and ex == "none" and len(T):
                for tg, h in T.groupby("tag"):
                    print(line(h, f"   by setup {tg}"))
                for sd, h in T.groupby("side"):
                    print(line(h, f"   side {sd}"))
    print("missing candles:", legs.miss)


if __name__ == "__main__":
    main()
