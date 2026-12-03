"""Does the Nifty-trend block help stock options? (price-only backtest from 1 Jan 2024, same rules as live)

Live stock rules: top-50 whitelist, 4R target, 15-min trend off, entries 9:35-10:00, CE+PE, SL 0.35-0.8%.
Compares the Nifty-trend block ON (live now) vs OFF, plus later entry cut-offs with the block OFF.
Picked on 2024-25, checked on 2026. Output: data/niftyfilter_research.txt (printed). No token is printed.
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from raking import config
from run_backtest_2024 import BASE, load, prep, signals
from run_research_2024 import TRAIN_END, pf


def stats(g: pd.DataFrame) -> str:
    if g.empty:
        return "no trades"
    g = g.sort_values(["day", "time"])
    cum = g["R"].cumsum()
    dd = float((cum - cum.cummax()).min())
    a, b = g[pd.to_datetime(g["day"]) <= TRAIN_END], g[pd.to_datetime(g["day"]) > TRAIN_END]
    yrs = " | ".join(f"{y}: {gy['R'].sum():+.1f}R ({len(gy)})" for y, gy in g.groupby(pd.to_datetime(g["day"]).dt.year))
    return (f"trades {len(g)}, win {100 * (g['R'] > 0).mean():.0f}%, total {g['R'].sum():+.1f}R, PF {pf(g)}, "
            f"avg {g['R'].mean():+.3f}R, max DD {dd:.1f}R | 2024-25 {a['R'].sum():+.1f}R PF {pf(a)} | "
            f"2026 {b['R'].sum():+.1f}R PF {pf(b)} | {yrs}")


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.25
    end = date.today() - timedelta(days=1)
    n = prep(load(api, config.INDICES["NIFTY"]["spot_key"], "spot_NIFTY", end), has_vol=False)
    trend = dict(zip(n["ts"], np.sign(n["ema20"] - n["ema50"])))
    wl = set(config.STOCKS["whitelist"])
    series = {}
    for row in api.fno_stock_futures(date.today()).to_dict("records"):
        sym = row["underlying_symbol"]
        if sym in wl:
            df = load(api, row["underlying_key"], f"eq_{sym}", end)
            if len(df) > 100:
                series[sym] = prep(df, has_vol=True)
    print(f"Loaded {len(series)}/{len(wl)} whitelist stocks, Nifty bars {len(n)}")
    base = {**BASE, "rr": 4.0, "htf": False, "last_entry": "15:00"}
    runs = {}
    for flt in (True, False):
        t = pd.DataFrame([s for sym, df in series.items() for s in signals(df, sym, "Stock", {**base, "nifty_filter": flt}, trend)])
        if not t.empty:
            ts = {(sym, d, hm): x for sym, df in series.items() for d, hm, x in zip(df["day"], df["hm"], df["ts"])}
            t["nifty"] = [trend.get(ts.get((r.instrument, r.day, r.time))) for r in t.itertuples()]
            t["with"] = [(x or 0) == (1 if s == "CE" else -1) for x, s in zip(t["nifty"], t["side"])]
        runs[flt] = t
    off = runs[False]
    print("\n=== Stock options, 4R, entries to 10:00, CE+PE, top-50 ===")
    for last in ("10:00", "11:30", "13:00"):
        for flt in (True, False):
            g = runs[flt]
            g = g[g["time"] <= last] if not g.empty else g
            print(f"Nifty block {'ON ' if flt else 'OFF'} | to {last}: {stats(g)}")
    if not off.empty:
        o = off[off["time"] <= "10:00"]
        print("\n=== Block OFF, to 10:00, split by Nifty direction at entry ===")
        print(f"With Nifty trend   : {stats(o[o['with']])}")
        print(f"Against/mixed      : {stats(o[~o['with']])}")
        for side in ("CE", "PE"):
            s = o[o["side"] == side]
            print(f"{side} with {stats(s[s['with']])}")
            print(f"{side} against {stats(s[~s['with']])}")


if __name__ == "__main__":
    main()
