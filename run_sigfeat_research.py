"""Stock options, BOTH sides (CE + PE): every live-rule signal 2022-today with its market context, so filters
that raise accuracy and profit can be found and checked year by year (train 2022-24, test 2025-26).

Signals: live price rule (opening-range break after 9:30, EMA20/50, VWAP, volume, SL = previous candle,
stock SL 0.3-1.5%, entries to 11:30), targets 2R / 3R / 4R, exit 15:15. Each trade row carries:
  Nifty: EMA20/50 trend, % move from open and from previous close, side of its 9:15-9:30 range
  Stock: gap %, % move from open at entry, previous-day return, 5-day return, vs 20/50-day average,
         opening relative volume (first 15 min vs 14-day average), entry-bar volume ratio, range width / ATR,
         distance from VWAP, break size, relative strength vs Nifty, days to expiry, 20-day realised vol
  Result: R on the stock, Rs per lot for FUT and bought ATM / ITM3 option, fair and harsh pricing.
Output: data/sigfeat_research.xlsx (one row per trade) + summary text. Alerts only, no orders, no token printed.
"""
from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd

import run_backtest_2024 as B
import run_optbuy_research as OB
import run_stockopt_research as SO
from raking import config

START = date(2022, 1, 1)
OUT = config.DATA_DIR / "sigfeat_research.xlsx"
pd.set_option("display.width", 250)


def nifty_ctx(n: pd.DataFrame) -> dict:
    """(day, hm) -> Nifty context at the close of that 5-min bar."""
    out = {}
    prev = np.nan
    for day, d in n.groupby("day"):
        o = d["open"].iloc[0]
        pre = d[d["hm"] < "09:30"]
        hi, lo = pre["high"].max(), pre["low"].min()
        for hm, c, e20, e50 in zip(d["hm"], d["close"], d["ema20"], d["ema50"]):
            out[(day, hm)] = (int(np.sign(e20 - e50)), (c / o - 1) * 100,
                              (c / prev - 1) * 100 if prev == prev else np.nan,
                              1 if c > hi else (-1 if c < lo else 0))
        prev = d["close"].iloc[-1]
    return out


def stock_rows(df, sym, lot, nctx):
    g = df.groupby("day").agg(o=("open", "first"), h=("high", "max"), l=("low", "min"), c=("close", "last"))
    pc = g.c.shift()
    tr = pd.concat([g.h - g.l, (g.h - pc).abs(), (g.l - pc).abs()], axis=1).max(axis=1)
    daily = pd.DataFrame({
        "pc": pc, "gap": (g.o / pc - 1) * 100, "r1": (pc / g.c.shift(2) - 1) * 100,
        "r5": (pc / g.c.shift(6) - 1) * 100, "vs20": (pc / g.c.rolling(20).mean().shift() - 1) * 100,
        "vs50": (pc / g.c.rolling(50).mean().shift() - 1) * 100, "atrd": tr.rolling(14).mean().shift(),
        "rv": (np.log(g.c / pc).rolling(20).std() * math.sqrt(252)).shift()})
    orv = df[df["hm"] < "09:30"].groupby("day")["volume"].sum()
    daily["relvol"] = orv / orv.rolling(14).mean().shift()
    orr = df[df["hm"] < "09:30"].groupby("day").agg(h=("high", "max"), l=("low", "min"))
    daily["orw"] = (orr.h - orr.l) / daily["atrd"]
    D = daily.to_dict("index")
    bar = df.set_index(["day", "hm"])[["open", "close", "volume", "vavg", "vwap"]].to_dict("index")
    rows = []
    for rr in (2.0, 3.0, 4.0):
        cfg = {**B.BASE, "rr": rr, "htf": False, "last_entry": "11:30", "nifty_filter": False,
               "stock_sl": (0.3, 1.5)}
        for t in B.signals(df, sym, "Stock", cfg, None):
            day = t["day"]
            if day < START or day not in D:
                continue
            x, b = D[day], bar.get((day, t["time"]), {})
            up = t["side"] == "CE"
            sg = 1 if up else -1
            nt, nmo, nmp, nor = nctx.get((day, t["time"]), (0, np.nan, np.nan, 0))
            mo = (t["entry"] / (x["pc"] * (1 + x["gap"] / 100)) - 1) * 100 if x["pc"] == x["pc"] else np.nan
            rv = x["rv"] if x["rv"] == x["rv"] else 0.3
            p = OB.intraday_price(t, lot, rv)
            rows.append({
                "day": day, "year": day.year, "sym": sym, "side": t["side"], "rr": rr, "time": t["time"],
                "exit_time": t["exit_time"], "result": t["result"], "R": t["R"], "sl_pct": t["sl_pct"],
                # context, signed so that + means "in the trade's favour"
                "nifty_trend": nt * sg, "nifty_from_open": nmo * sg, "nifty_from_prev": nmp * sg, "nifty_or": nor * sg,
                "gap": x["gap"] * sg, "stock_from_open": mo * sg, "prev_day": x["r1"] * sg, "ret5": x["r5"] * sg,
                "vs20": x["vs20"] * sg, "vs50": x["vs50"] * sg, "relvol": x["relvol"], "or_width_atr": x["orw"],
                "bar_vol": b.get("volume", np.nan) / b["vavg"] if b.get("vavg") else np.nan,
                "vwap_dist": (t["entry"] / b["vwap"] - 1) * 100 * sg if b.get("vwap") else np.nan,
                "rs_nifty": (mo - nmo) * sg if mo == mo and nmo == nmo else np.nan,
                "dte": int(np.busday_count(day, SO.expiry_for(day))), "rv20": rv, "weekday": day.weekday(),
                "FUT": p["FUT"][0],
                **{k.replace("|", "_"): v[0] for k, v in p.items() if k in ("ATM|base", "ATM|harsh", "ITM3|base", "ITM3|harsh")},
                "ATM_prem": p.get("ATM|base", (0, 0, np.nan))[2]})
    return rows


def show(T, label):
    for side in ("CE", "PE"):
        g = T[T.side == side]
        yr = g.groupby("year")["ATM_base"].sum().round(0).to_dict()
        print(f"{label} {side}: {len(g)} trades, win {(g.R > 0).mean() * 100:.0f}%, R {g.R.sum():+.0f}, "
              f"ATM fair Rs {g.ATM_base.sum():+,.0f}, harsh {g.ATM_harsh.sum():+,.0f} | by year {yr}")


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.25
    B.START = START
    B.CACHE = config.CACHE_DIR / "bt2022"
    print(__doc__)
    end = date.today() - timedelta(days=1)
    n = B.prep(B.load(api, config.INDICES["NIFTY"]["spot_key"], "spot_NIFTY", end), has_vol=False)
    nctx = nifty_ctx(n)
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
        rows += stock_rows(B.prep(df, has_vol=True), sym, int(r["lot_size"]), nctx)
    T = pd.DataFrame(rows)
    T.to_excel(OUT, index=False)
    print(f"\n{T.sym.nunique()} stocks, {len(T)} trade rows, {T.day.min()} to {T.day.max()}")
    live = T[(T.rr == 4) & (T.time <= "10:00") & (T.sl_pct >= 0.35) & (T.sl_pct <= 0.8)]
    show(live, "Live rule 4R to 10:00 SL 0.35-0.8")


if __name__ == "__main__":
    main()
