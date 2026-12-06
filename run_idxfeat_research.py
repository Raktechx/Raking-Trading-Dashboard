"""Index options buying, feature research (Nifty 50, Bank Nifty, Sensex), 2022 - today.

Every live-rule index signal (opening-range break after 9:30, EMA20/50, SL = previous candle, min 0.6 ATR /
0.15%, max 2 ATR) for targets 2R / 3R / 4R and entries up to 11:30, each with its market context, so
filters that raise profit for BOUGHT ATM OPTIONS can be found and checked year by year
(choose on 2022-24, check on 2025-26). Index spot has no volume, so VWAP / volume / OI are not in the test.

Context per trade (signed so that + means "in the trade's favour"):
  gap %, move from open %, previous-day move %, 5-day move %, vs 20/50-day average %, 15-min trend (EMA60/150),
  opening-range width / daily ATR, break size / ATR, SL %, other two indexes' EMA trend agreeing (0-2),
  20-day realised volatility, days to expiry, weekday.
Result: R on the index, Rs per lot of the ATM option bought, fair and harsh pricing
  fair  = IV 1.15 x realised vol, 0.3% slippage each side
  harsh = IV 1.20 x at entry, 1.10 x at exit, 0.45% slippage each side
Output: data/idxfeat_research.xlsx (one row per trade) + summary text. No orders, no token printed.
Run on GitHub: Actions -> "Raking the Trader - backtest" -> years = idxfeat
"""
from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd

import run_all2022_research as A
import run_backtest_2024 as B
import run_stockopt_research as SO
from raking import config

START = date(2022, 1, 1)
OUT = config.DATA_DIR / "idxfeat_research.xlsx"
NAMES = ("NIFTY", "BANKNIFTY", "SENSEX")
STEP = {"NIFTY": 50, "BANKNIFTY": 100, "SENSEX": 100}
LOT = {"NIFTY": 65, "BANKNIFTY": 30, "SENSEX": 20}
pd.set_option("display.width", 250)


def daily_ctx(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("day").agg(o=("open", "first"), h=("high", "max"), l=("low", "min"), c=("close", "last"))
    pc = g.c.shift()
    tr = pd.concat([g.h - g.l, (g.h - pc).abs(), (g.l - pc).abs()], axis=1).max(axis=1)
    pre = df[df["hm"] < "09:30"].groupby("day").agg(h=("high", "max"), l=("low", "min"))
    return pd.DataFrame({
        "pc": pc, "o": g.o, "gap": (g.o / pc - 1) * 100, "r1": (pc / g.c.shift(2) - 1) * 100,
        "r5": (pc / g.c.shift(6) - 1) * 100, "vs20": (pc / g.c.rolling(20).mean().shift() - 1) * 100,
        "vs50": (pc / g.c.rolling(50).mean().shift() - 1) * 100, "atrd": tr.rolling(14).mean().shift(),
        "rv": (np.log(g.c / pc).rolling(20).std() * math.sqrt(252)).shift(),
        "orw": (pre.h - pre.l), "orh": pre.h, "orl": pre.l})


def price(t, name, lot, v, case):
    up = t["side"] == "CE"
    d = t["day"]
    e = A.idx_expiry(name, d)
    h0 = (15.5 - int(t["time"][:2]) - int(t["time"][3:]) / 60) / 6.25
    h1 = (15.5 - int(t["exit_time"][:2]) - int(t["exit_time"][3:]) / 60) / 6.25
    n = max(np.busday_count(d, e), 0)
    k = round(t["entry"] / STEP[name]) * STEP[name]
    m0, m1, sl = (1.15, 1.15, 0.003) if case == "fair" else (1.20, 1.10, 0.0045)
    b = SO.bs(t["entry"], k, (n + h0) / 252, max(v * m0, 0.11), up) * (1 + sl)
    x = SO.bs(t["exit"], k, (n + h1) / 252, max(v * m1, 0.11), up) * (1 - sl)
    return (x - b) * lot - A.idx_charges(b, x, lot, d), b * lot, int(n)


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.25
    B.START = START
    B.CACHE = config.CACHE_DIR / "bt2022"
    print(__doc__)
    end = date.today() - timedelta(days=1)
    series, ctx, trend = {}, {}, {}
    for name in NAMES:
        try:
            LOT[name] = int(api._listed(name, ["CE"])["lot_size"].iloc[0])
        except Exception:
            pass
        s = B.prep(B.load(api, config.INDICES[name]["spot_key"], f"spot_{name}", end), has_vol=False)
        series[name], ctx[name] = s, daily_ctx(s).to_dict("index")
        trend[name] = dict(zip(zip(s["day"], s["hm"]), np.sign(s["ema20"] - s["ema50"])))
    rows = []
    for rr in (2.0, 3.0, 4.0):
        cfg = {**B.BASE, "rr": rr, "htf": False, "last_entry": "11:30"}
        for name, s in series.items():
            bar = s.set_index(["day", "hm"])[["open", "atr", "ema60", "ema150"]].to_dict("index")
            for t in B.signals(s, name, "Index", cfg, None):
                day = t["day"]
                if day < START or day not in ctx[name]:
                    continue
                x, b = ctx[name][day], bar.get((day, t["time"]), {})
                sg = 1 if t["side"] == "CE" else -1
                v = x["rv"] if x["rv"] == x["rv"] else 0.14
                fair, prem, dte = price(t, name, LOT[name], v, "fair")
                harsh, _, _ = price(t, name, LOT[name], v, "harsh")
                edge = x["orh"] if sg > 0 else x["orl"]
                atr = b.get("atr", np.nan)
                rows.append({
                    "day": day, "year": day.year, "index": name, "side": t["side"], "rr": rr, "time": t["time"],
                    "exit_time": t["exit_time"], "result": t["result"], "R": t["R"], "sl_pct": t["sl_pct"],
                    "gap": x["gap"] * sg, "from_open": (t["entry"] / x["o"] - 1) * 100 * sg,
                    "prev_day": x["r1"] * sg, "ret5": x["r5"] * sg, "vs20": x["vs20"] * sg, "vs50": x["vs50"] * sg,
                    "htf": int(np.sign(b.get("ema60", 0) - b.get("ema150", 0))) * sg,
                    "or_width_atr": x["orw"] / x["atrd"] if x["atrd"] else np.nan,
                    "break_atr": abs(t["entry"] - edge) / atr if atr == atr and atr else np.nan,
                    "others_agree": sum(trend[o].get((day, t["time"]), 0) == sg for o in NAMES if o != name),
                    "rv20": v, "dte": dte, "weekday": day.weekday(),
                    "ATM_fair": fair, "ATM_harsh": harsh, "ATM_prem": prem})
    T = pd.DataFrame(rows)
    T.to_excel(OUT, index=False)
    print(f"\n{len(T)} trade rows, {T.day.min()} to {T.day.max()}, lots {LOT}")
    live = T[(T.rr == 4) & (T.time <= "10:00") & (T.sl_pct <= config.STOCKS.get("index_max_risk_pct", 0.8))]
    for name in NAMES:
        g = live[live["index"] == name]
        yr = g.groupby("year")["ATM_fair"].sum().round(0).to_dict()
        print(f"LIVE rule {name}: {len(g)} trades, win {(g.ATM_fair > 0).mean() * 100:.0f}%, R {g.R.sum():+.0f}, "
              f"fair Rs {g.ATM_fair.sum():+,.0f}, harsh Rs {g.ATM_harsh.sum():+,.0f} | by year {yr}")


if __name__ == "__main__":
    main()
