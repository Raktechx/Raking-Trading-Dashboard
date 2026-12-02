"""Stock strategy search from 1 Jan 2024 (price-only, same rules as run_backtest_2024.py).

Grid: target 3R/4R x 15-min trend on/off x last entry 10:00/11:30/13:00/15:00 x sides (CE+PE / PE / CE)
x universe (all F&O stocks / 50 most liquid / 100 most liquid). Picked on 2024-2025, checked on 2026.
Output: data/stock_research.xlsx + printed summary. The token is never printed.
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from raking import config
from run_backtest_2024 import BASE, load, prep, signals
from run_research_2024 import TRAIN_END, pf

OUT = config.DATA_DIR / "stock_research.xlsx"


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.25
    end = date.today() - timedelta(days=1)
    n = prep(load(api, config.INDICES["NIFTY"]["spot_key"], "spot_NIFTY", end), has_vol=False)
    trend = dict(zip(n["ts"], np.sign(n["ema20"] - n["ema50"])))
    series, liq = {}, {}
    stocks = api.fno_stock_futures(date.today())
    for k, row in enumerate(stocks.to_dict("records"), 1):
        sym = row["underlying_symbol"]
        df = load(api, row["underlying_key"], f"eq_{sym}", end)
        if len(df) > 100:
            series[sym] = prep(df, has_vol=True)
            tr = df[df["ts"] <= TRAIN_END.tz_localize(config.TZ)]
            liq[sym] = float((tr["close"] * tr["volume"]).groupby(tr["ts"].dt.date).sum().median()) if len(tr) else 0.0
        if k % 50 == 0:
            print(f"  loaded {k}/{len(stocks)}")
    ranked = sorted(liq, key=liq.get, reverse=True)
    universes = {"all": set(series), "top50": set(ranked[:50]), "top100": set(ranked[:100])}
    rows = []
    for rr in (3.0, 4.0):
        for htf in (True, False):
            cfg = {**BASE, "rr": rr, "htf": htf, "last_entry": "15:00"}
            t = pd.DataFrame([s for sym, df in series.items() for s in signals(df, sym, "Stock", cfg, trend)])
            if t.empty:
                continue
            d = pd.to_datetime(t["day"])
            t["train"] = d <= TRAIN_END
            t["year"] = d.dt.year
            for last in ("10:00", "11:30", "13:00", "15:00"):
                for sides in (("CE", "PE"), ("PE",), ("CE",)):
                    for uname, uni in universes.items():
                        g = t[(t["time"] <= last) & t["side"].isin(sides) & t["instrument"].isin(uni)]
                        if g.empty:
                            continue
                        a, b = g[g["train"]], g[~g["train"]]
                        rows.append({"Config": f"{rr:g}R | trend {'on' if htf else 'off'} | to {last} | "
                                               f"{'+'.join(sides)} | {uname}",
                                     "Trades": len(g), "Total R": round(g["R"].sum(), 1), "PF": pf(g),
                                     "2024-25 R": round(a["R"].sum(), 1), "2024-25 PF": pf(a),
                                     "2026 trades": len(b), "2026 R": round(b["R"].sum(), 1), "2026 PF": pf(b),
                                     **{f"{y} R": round(gy["R"].sum(), 1) for y, gy in g.groupby("year")}})
            print(f"done {rr}R trend {htf}")
    res = pd.DataFrame(rows)
    cand = res[res["2026 trades"] >= 60].sort_values("2024-25 PF", ascending=False)
    print("\nTop 15 picked on 2024-25 PF (then 2026 check):")
    for _, r in cand.head(15).iterrows():
        print(f"  {r['Config']}: trades {r['Trades']}, 2024-25 R {r['2024-25 R']} PF {r['2024-25 PF']} | "
              f"2026 R {r['2026 R']} PF {r['2026 PF']} ({r['2026 trades']} tr) | total {r['Total R']}")
    both = cand[(cand["2024-25 R"] > 0) & (cand["2026 R"] > 0)].sort_values("Total R", ascending=False)
    print(f"\nPositive in BOTH 2024-25 and 2026: {len(both)} configs")
    for _, r in both.head(10).iterrows():
        print(f"  {r['Config']}: total {r['Total R']} PF {r['PF']} | 2026 R {r['2026 R']} PF {r['2026 PF']}")
    print("\nTop 50 liquid:", ", ".join(ranked[:50]))
    with pd.ExcelWriter(OUT, engine="openpyxl") as xw:
        res.sort_values("2024-25 PF", ascending=False).to_excel(xw, sheet_name="Stock grid", index=False)
        pd.DataFrame({"rank": range(1, len(ranked) + 1), "stock": ranked,
                      "median daily turnover 2024-25": [round(liq[s]) for s in ranked]}).to_excel(
            xw, sheet_name="Liquidity", index=False)
    print("Saved:", OUT)


if __name__ == "__main__":
    main()
