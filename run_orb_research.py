"""Intraday stock OPTION BUYING, new idea from published research: Opening Range Breakout on 'Stocks in Play'.

Source: Zarattini, Barbon & Aziz (2024) 'A Profitable Day Trading Strategy For The U.S. Equity Market' (SSRN 4729284):
5-min ORB traded only on the stocks with the highest opening RELATIVE VOLUME (opening-range volume / its 14-day
average), in the direction of the first candle, stop 10% of the 14-day ATR, NO profit target, exit at the close.
Also: Crabel (1990) ORB; Taiwan futures study (targets hurt ORB, stops help).

Tested here on the top-50 F&O whitelist, 5-min data, Jan 2022 - today, BUYING options only (no selling):
  opening range 5 or 15 min; first candle up -> buy CALL above the range high, down -> buy PUT below the low
  stocks in play: top 3 / 5 / 10 / all by relative volume (relative volume >= 1 required)
  stop 0.05 / 0.10 / 0.20 x daily ATR(14) on the stock; exit 15:15 (no target) or a 3R target
  entry by 10:00 or 11:30; side CE / PE / both; Nifty first-candle same direction or any
Option prices are MODELLED like run_optbuy_research.py (Black-Scholes, IV = 20-day realised vol x 1.15;
harsh case 1.20 -> 1.10 and 1.5x slippage), ATM and 3% ITM of the current month, full charges and STT by date.
A setting must make money in EVERY year in the HARSH case to count. Alerts only, no orders.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from itertools import product

import numpy as np
import pandas as pd

import run_backtest_2024 as B
import run_optbuy_research as OB
import run_stockopt_research as SO
from raking import config

START = date(2022, 1, 1)
OUT = config.DATA_DIR / "orb_research.xlsx"
MNY = {"ATM": 0.0, "ITM3": 0.03}
SLIP = {"ATM": 0.005, "ITM3": 0.0075}
SCEN = {"base": (1.15, 1.15, 1.0), "harsh": (1.20, 1.10, 1.5)}
STOPS, TARGETS, ORS = (0.05, 0.10, 0.20), (None, 3.0), (1, 3)      # OR = number of 5-min bars
pd.set_option("display.width", 250)


def price(day, side, s0, s1, t0, t1, lot, rv):
    up = side == "CE"
    h0 = (15.5 - int(t0[:2]) - int(t0[3:]) / 60) / 6.25
    h1 = (15.5 - int(t1[:2]) - int(t1[3:]) / 60) / 6.25
    exp = SO.expiry_for(day)
    days = max(np.busday_count(day, exp), 0)
    st, out = SO.step(s0), {}
    for name, m in MNY.items():
        k = round((s0 * (1 - m) if up else s0 * (1 + m)) / st) * st
        for sc, (m0, m1, sk) in SCEN.items():
            b = SO.bs(s0, k, (days + h0) / 252, max(rv * m0, 0.2), up)
            x = SO.bs(s1, k, (days + h1) / 252, max(rv * m1, 0.2), up)
            if b < 1:
                continue
            buy, sell = b * (1 + SLIP[name] * sk), x * (1 - SLIP[name] * sk)
            rs = (sell - buy) * lot - OB.opt_charges(buy, sell, lot, day)
            out[f"{name}|{sc}"] = (rs, rs / (buy * lot), buy * lot)
    return out


def walk(a, i0, up, entry, stop, tgt, last):
    """Exit price/time after a fill at bar i0 (stop first when both touch: conservative)."""
    for i in range(i0, last + 1):
        o, h, l = a["open"][i], a["high"][i], a["low"][i]
        if i > i0 and ((up and o <= stop) or (not up and o >= stop)):
            return o, a["hm"][i]
        if (up and l <= stop) or (not up and h >= stop):
            return stop, a["hm"][i]
        if tgt is not None and i > i0:
            if up and o >= tgt or (not up and o <= tgt):
                return o, a["hm"][i]
            if (up and h >= tgt) or (not up and l <= tgt):
                return tgt, a["hm"][i]
    return a["close"][last], "15:15"


REL = []


def trades(df, sym, lot, rvs, atr, nifty_dir):
    rows = []
    cols = ("hm", "open", "high", "low", "close", "volume")
    days = list(df.groupby("day"))
    orvol = {k: [] for k in ORS}
    for day, d in days:
        a = {c: d[c].to_numpy() for c in cols}
        if len(a["hm"]) < 60 or a["hm"][0] != "09:15":
            continue
        last = int(np.searchsorted(a["hm"], "15:10", side="right")) - 1
        for k in ORS:
            v = float(a["volume"][:k].sum())
            hist = orvol[k][-14:]
            orvol[k].append(v)
            if day < START or len(hist) < 10 or not np.mean(hist):
                continue
            rel = v / np.mean(hist)
            REL.append({"day": day, "sym": sym, "or": k * 5, "rel": rel})
            o, c = a["open"][0], a["close"][k - 1]
            if c == o:
                continue
            up = c > o
            hi, lo = a["high"][:k].max(), a["low"][:k].min()
            A = atr.get(day, np.nan)
            rv = rvs.get(day, np.nan)
            rv = 0.3 if not rv == rv else float(rv)
            if not A == A or A <= 0:
                continue
            for i in range(k, last):
                if a["hm"][i] > "11:30":
                    break
                if (up and a["high"][i] >= hi) or (not up and a["low"][i] <= lo):
                    e = max(a["open"][i], hi) if up else min(a["open"][i], lo)
                    for sm, tr in product(STOPS, TARGETS):
                        risk = sm * A
                        stop = e - risk if up else e + risk
                        tgt = None if tr is None else (e + tr * risk if up else e - tr * risk)
                        x, xt = walk(a, i, up, e, stop, tgt, last)
                        side = "CE" if up else "PE"
                        rows.append({"day": day, "sym": sym, "or": k * 5, "rel": rel, "side": side,
                                     "time": a["hm"][i], "stop": sm, "tgt": tr or 0,
                                     "nifty": nifty_dir.get((day, k)) == (1 if up else -1),
                                     "fut": (x - e) * (1 if up else -1) * lot,
                                     **price(day, side, e, x, a["hm"][i], xt, lot, rv)})
                    break
    return rows


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.25
    B.START = START
    B.CACHE = config.CACHE_DIR / "bt2022"
    print(__doc__)
    end = date.today() - timedelta(days=1)
    n = B.prep(B.load(api, config.INDICES["NIFTY"]["spot_key"], "spot_NIFTY", end), has_vol=False)
    nifty_dir = {}
    for day, d in n.groupby("day"):
        for k in ORS:
            if len(d) > k:
                nifty_dir[(day, k)] = int(np.sign(d["close"].iloc[k - 1] - d["open"].iloc[0]))
    wl = set(config.STOCKS["whitelist"])
    rows = []
    for r in api.fno_stock_futures(date.today()).to_dict("records"):
        sym = r["underlying_symbol"]
        if sym not in wl:
            continue
        try:
            df = B.load(api, r["underlying_key"], f"eq_{sym}", end)
        except Exception as e:
            print("skip", sym, type(e).__name__)
            continue
        if len(df) < 100:
            continue
        df = B.prep(df, has_vol=True)
        g = df.groupby("day").agg(h=("high", "max"), l=("low", "min"), c=("close", "last"))
        tr = pd.concat([g.h - g.l, (g.h - g.c.shift()).abs(), (g.l - g.c.shift()).abs()], axis=1).max(axis=1)
        atr = tr.rolling(14).mean().shift(1).to_dict()
        rvs = (np.log(g.c / g.c.shift()).rolling(20).std() * math.sqrt(252)).shift(1)
        rows += trades(df, sym, int(r["lot_size"]), rvs.to_dict(), atr, nifty_dir)
    T = pd.DataFrame(rows)
    days = sorted(T["day"].unique())
    weeks = len(days) / 5
    print(f"\n{T['sym'].nunique()} stocks, {days[0]} to {days[-1]} ({weeks:.0f} weeks), {len(T)} trade paths")
    Rl = pd.DataFrame(REL)
    Rl["rank"] = Rl.groupby(["day", "or"])["rel"].rank(ascending=False, method="first")
    T = T.merge(Rl[["day", "sym", "or", "rank"]], on=["day", "sym", "or"], how="left")
    insts = [f"{m}|{s}" for m in MNY for s in SCEN]
    res = []
    for orm, top, side, sm, tr, last, nf in product((5, 15), (3, 5, 10, 99), ("CE", "PE", "both"), STOPS,
                                                    (0, 3.0), ("10:00", "11:30"), ("any", "with")):
        g = T[(T["or"] == orm) & (T.stop == sm) & (T.tgt == tr) & (T.time <= last) & (T.rel >= 1)]
        g = g[g["rank"] <= top]
        if side != "both":
            g = g[g.side == side]
        if nf == "with":
            g = g[g.nifty]
        name = (f"ORB{orm} top{top if top < 99 else 'all'} {side} stop {sm:g}ATR "
                f"{'no target' if not tr else f'{tr:g}R'} to {last} Nifty-{nf}")
        for inst in insts:
            h = g[g[inst].notna()] if inst in g else g.iloc[0:0]
            s = OB.summary(h["day"], [x[0] for x in h[inst]], [x[1] for x in h[inst]],
                           [x[2] for x in h[inst]], weeks) if len(h) else None
            if s:
                m, _, sc = inst.partition("|")
                res.append({"Part": "B intraday", "Setting": name, "Bought": m, "Case": sc, **s})
    R = pd.DataFrame(res)
    R.to_excel(OUT, index=False)
    cols = OB.COLS + ["Total Rs"]
    base = R[(R.Case == "base") & (R["Trades/week"] >= 1)]
    print(f"\n-- BASE (fair prices): {len(base)} settings, {int((base['Total Rs'] > 0).sum())} profitable in total, "
          f"{int((base['Losing years'] == 0).sum())} profitable EVERY year --")
    print(base.sort_values("Total Rs", ascending=False)[cols].head(15).to_string(index=False))
    harsh = R[(R.Case == "harsh") & (R["Trades/week"] >= 1)]
    good = harsh[harsh["Losing years"] == 0]
    print(f"\n-- HARSH case: {len(harsh)} settings, {int((harsh['Total Rs'] > 0).sum())} profitable in total, "
          f"{len(good)} profitable EVERY year --")
    print(harsh.sort_values("Worst year", ascending=False)[cols].head(15).to_string(index=False))


if __name__ == "__main__":
    main()
