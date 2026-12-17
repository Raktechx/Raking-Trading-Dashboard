"""Nifty weekly options BUYING for a 20-50 point intraday move, REAL option prices (Upstox expired candles, Oct 2024 on).
Signal = momentum candle (body >= 60%, close beyond prior 6-bar extreme, right side of VWAP, EMA20/50 agree), first 2 a day,
09:25-14:30. Exit when NIFTY moves T points for / S points against (index based), else 15:15. Strikes: ATM, 1 and 2 strikes
in-the-money, nearest weekly expiry. 0.5% slippage each side + charges, 1 lot. Output: data/niftyopt_research.txt.
Run on GitHub: Actions -> backtest -> years = niftyopt. No orders."""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

import idx_sim as I
import run_all2022_research as A
from run_realopt_research import SLIP, Legs, line, nearest

COMBOS = ((20, 15), (30, 20), (40, 25), (50, 30), (50, 25))


def signals():
    d, g = I.load()["NIFTY"]
    d = d.copy()
    tp = (d.high + d.low + d.close) / 3
    d["vwap"] = tp.groupby(d.day).transform(lambda s: s.expanding().mean())
    out = []
    for day, x in d.groupby("day"):
        x = x.reset_index(drop=True)
        gd = g.get(day) or {}
        if len(x) < 50 or not gd.get("datr") or day < date(2024, 9, 1):
            continue
        o, h, l, c = (x[k].to_numpy() for k in ("open", "high", "low", "close"))
        body = np.abs(c - o) / np.maximum(h - l, 1e-9)
        p = x.hm < "09:30"
        orw = (x.high[p].max() - x.low[p].min()) / gd["datr"]
        cnt = 0
        for i in range(7, len(x) - 3):
            if x.hm[i] < "09:25" or x.hm[i] > "14:30":
                continue
            up = c[i] > h[i - 6:i].max() and c[i] > o[i] and c[i] > x.vwap[i] and x.ema20[i] > x.ema50[i] and body[i] >= .6
            dn = c[i] < l[i - 6:i].min() and c[i] < o[i] and c[i] < x.vwap[i] and x.ema20[i] < x.ema50[i] and body[i] >= .6
            if up or dn:
                out.append(dict(day=day, hm=x.hm[i], side="CE" if up else "PE", entry=float(c[i]), orw=orw, vix=float(x.vix[i]),
                                path=list(zip(x.hm[i + 1:], h[i + 1:], l[i + 1:], c[i + 1:]))))
                cnt += 1
                if cnt >= 2:
                    break
    return out


def exit_hm(t, T, S):
    up = t["side"] == "CE"
    for hm, h, l, c in t["path"]:
        if ((l <= t["entry"] - S) if up else (h >= t["entry"] + S)):
            return hm
        if ((h >= t["entry"] + T) if up else (l <= t["entry"] - T)):
            return hm
        if hm >= "15:15":
            return hm
    return t["path"][-1][0]


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.12
    print(__doc__)
    exps = [x for x in api.expired_expiries("NIFTY") if x >= date(2022, 1, 1)]
    legs = Legs(api)
    sigs = signals()
    print(f"{len(sigs)} signals from {sigs[0]['day']} to {sigs[-1]['day']}; expiries known {len(exps)}\n")
    lot = I.LOT["NIFTY"]
    rows = []
    for t in sigs:
        e = nearest(exps, t["day"])
        if e is None:
            continue
        atm = round(t["entry"] / 50) * 50
        dte = int(np.busday_count(t["day"], e))
        for nm, step in (("ATM", 0), ("ITM1", 1), ("ITM2", 2)):
            k = atm - 50 * step if t["side"] == "CE" else atm + 50 * step
            b = legs.price("NIFTY", e, k, t["side"], t["day"], t["hm"])
            if b is None:
                continue
            for T, S in COMBOS:
                x = legs.price("NIFTY", e, k, t["side"], t["day"], exit_hm(t, T, S))
                if x is None:
                    continue
                buy, sell = b * (1 + SLIP), x * (1 - SLIP)
                rows.append(dict(day=t["day"], year=t["day"].year, strike=nm, T=T, S=S, side=t["side"], hm=t["hm"], dte=dte,
                                 orw=t["orw"], vix=t["vix"], prem=b, rs=(sell - buy) * lot - A.idx_charges(buy, sell, lot, t["day"])))
    R = pd.DataFrame(rows)
    R.to_csv("data/niftyopt_research.csv.gz", index=False)
    print(f"{len(R)} priced rows (missing candles: {legs.miss})\n")
    print("1. GRID: strike x target/stop (all signals). avg premium shown")
    for nm in ("ATM", "ITM1", "ITM2"):
        for T, S in COMBOS:
            r = R[(R.strike == nm) & (R["T"] == T) & (R.S == S)]
            print(line(r, f"{nm} T{T}/S{S} prem {r.prem.mean():.0f}"))
        print()
    base = R[(R.strike == "ITM1") & (R["T"] == 30) & (R.S == 20)]
    for T, S in ((30, 20), (50, 30)):
        print(f"2. SLICES for ITM1 T{T}/S{S}")
        b = R[(R.strike == "ITM1") & (R["T"] == T) & (R.S == S)]
        h = b.hm
        for lab, m in (("all", b.day == b.day), ("09:25-10:30", h < "10:30"), ("10:30-12:00", (h >= "10:30") & (h < "12:00")),
                       ("12:00-14:30", h >= "12:00"), ("wide range day >= 0.43", b.orw >= .43), ("narrow < 0.43", b.orw < .43),
                       ("VIX < 13", b.vix < 13), ("VIX 13-15", (b.vix >= 13) & (b.vix < 15)), ("VIX >= 15", b.vix >= 15),
                       ("CE", b.side == "CE"), ("PE", b.side == "PE"), ("dte 0 (expiry day)", b.dte == 0), ("dte 1-2", (b.dte >= 1) & (b.dte <= 2)),
                       ("dte 3-5", b.dte >= 3), ("wide + before 11:30", (b.orw >= .43) & (h < "11:30")),
                       ("wide + VIX>=15", (b.orw >= .43) & (b.vix >= 15))):
            print(line(b[m], "  " + lab))
        print()
    print("3. Costs: average cost per round trip (charges + 1% slippage) vs average gross move, ITM1 T30/S20")
    print(f"   avg premium {base.prem.mean():.0f}; slippage alone = {base.prem.mean() * lot * 0.01:.0f} rupees per lot round trip")


if __name__ == "__main__":
    main()
