"""All three strategies replayed from 1 Jan 2022 to today, year by year, after costs.

1. SWING (daily data, all liquid NSE shares): live rule RSI(2)<3, limit 2% below close, SL 3 ATR, TP 2 ATR,
   exit by day 10, plus 11 nearby settings (RSI 3/5, limit 1/2/3%, TP 2/3 ATR). 0.30% cost round trip.
2. INDEX OPTIONS (5-min Nifty, Bank Nifty, Sensex): live rule = opening-range break, 4R, entries 9:35-10:00,
   15-min trend off, plus 2/3R, 11:30 cut-off and trend on. Result in R (on the index) and in Rs per lot for an
   ATM option of the nearest expiry (Black-Scholes, IV = realised vol x 1.15, floor 11%; expiry-day skipped;
   weekly/monthly calendar per index; charges + 0.6% slippage).
3. STOCK OPTIONS (5-min, top-50 whitelist): live rule (puts, with Nifty trend, 4R, to 10:00, SL 0.35-0.8%) and
   the futures-short candidate (puts against Nifty trend, SL 0.35-1.2%), priced as FUT / ATM / ITM after charges.
   Full grid saved; the best settings are ranked by their WORST year (must hold every year).
Caveats: today's stock lists and lot sizes are used for all years (survivorship); option prices are modelled.
The live quality grade / OI checks cannot be replayed on history. Output: data/all2022_research.txt/.xlsx.
Alerts only, no orders, no token printed.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from itertools import product

import numpy as np
import pandas as pd

import run_backtest_2024 as B
import run_short_research as rsr
import run_setup_research as SR
import run_stockopt_research as SO
from raking import config

START = date(2022, 1, 1)
OUT = config.DATA_DIR / "all2022_research.xlsx"
YEARS = ("2022", "2023", "2024", "2025", "2026")
pd.set_option("display.width", 320)
pd.set_option("display.max_columns", 40)


def pf(x):
    x = pd.Series(x).dropna()
    return round(x[x > 0].sum() / -x[x <= 0].sum(), 2) if (x <= 0).any() and len(x) else np.nan


def per_year(dates, vals, weeks, label, unit):
    d = pd.DataFrame({"y": pd.Series(dates).astype(str).str[:4].values, "v": pd.Series(vals).values}).dropna()
    out = {"Trades": len(d), "Trades/week": round(len(d) / weeks, 1), "Win %": round((d.v > 0).mean() * 100, 1),
           "PF": pf(d.v), f"Avg {unit}": round(d.v.mean(), 2), f"Total {unit}": round(d.v.sum(), 1)}
    for y in YEARS:
        g = d[d.y == y].v
        out[f"{y} {label}"] = round(g.sum(), 1) if len(g) else np.nan
        out[f"{y} PF"] = pf(g) if len(g) else np.nan
    yrs = [out[f"{y} {label}"] for y in YEARS if not pd.isna(out[f"{y} {label}"])]
    out["Worst year"] = min(yrs) if yrs else np.nan
    out["Losing years"] = sum(v < 0 for v in yrs)
    return out


# ------------------------------------------------------------------ 1. swing
def swing(api) -> pd.DataFrame:
    from raking.upstox import UpstoxError
    from run_swing_research import equities
    from run_pullback_research import extras
    rsr.FROM = "2021-01-01"
    end = date.today() - timedelta(days=1)
    nf = rsr.daily(api, config.INDICES["NIFTY"]["spot_key"], end)["close"]
    idx, frames = nf.index, {}
    for sym, key in equities(api):
        try:
            d = rsr.daily(api, key, end)
        except UpstoxError:
            continue
        if len(d) > 220 and (d["close"] * d["volume"]).tail(260).mean() >= 1e8:
            frames[sym] = d
    p = rsr.Panel(frames, idx)
    extras(p)
    nifty_up = (nf > nf.rolling(50).mean()).reindex(idx).fillna(False).values[:, None]
    base = p.liq25 & (p.C > p.sma200) & p.F["F1"] & nifty_up
    t0 = p.dates.index(next(d for d in p.dates if d >= str(START)))
    weeks = (len(p.dates) - t0) / 5
    print(f"\n=== 1. SWING: {len(frames)} liquid NSE shares, {p.dates[t0]} to {p.dates[-1]} ({weeks:.0f} weeks) ===")
    res = []
    for thr, entry, tp in product((3, 5), ("1%", "2%", "3%"), ("2atr", "3atr")):
        S = (base & (p.rsi < thr)).fillna(False).values
        busy, rows = np.full(S.shape[1], -1), []
        for i in range(t0, len(p.dates) - 1):
            for j in np.flatnonzero(S[i]):
                if busy[j] >= i:
                    continue
                t = SR.trade(p, j, i, entry, "3atr", tp, 10)
                if t:
                    busy[j] = t[1]
                    rows.append((p.dates[t[0]], t[2] * 100))
        tag = " <= LIVE" if (thr, entry, tp) == (3, "2%", "2atr") else (" <= old rule" if (thr, entry, tp) == (5, "1%", "3atr") else "")
        res.append({"Strategy": "Swing", "Setting": f"RSI2<{thr} limit {entry} SL 3ATR TP {tp[0]}ATR{tag}",
                    **per_year([r[0] for r in rows], [r[1] for r in rows], weeks, "sum %", "%")})
    df = pd.DataFrame(res)
    cols = ["Setting", "Trades/week", "Win %", "PF", "Avg %"] + [f"{y} sum %" for y in YEARS] + \
           [f"{y} PF" for y in YEARS] + ["Losing years"]
    print("(% = return per trade after costs; 'sum %' = all trades of the year added, 10 shares each scales with price)")
    print(df.sort_values("Worst year", ascending=False)[cols].to_string(index=False))
    return df


# ------------------------------------------------------------------ 2. index options
def idx_expiry(name: str, d: date) -> date:
    def nxt_wd(wd):
        k = d + timedelta(days=(wd - d.weekday()) % 7)
        return k + timedelta(days=7) if k == d else k

    def last_wd(y, m, wd):
        x = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
        while x.weekday() != wd:
            x -= timedelta(days=1)
        return x
    if name == "BANKNIFTY" and d > date(2024, 11, 13):
        wd = 3 if d < date(2025, 9, 1) else 1
        e = last_wd(d.year, d.month, wd)
        if e <= d:
            n = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
            e = last_wd(n.year, n.month, wd)
        return e
    if name == "BANKNIFTY":
        return nxt_wd(2 if d >= date(2023, 9, 4) else 3)
    if name == "SENSEX":
        return nxt_wd(4 if d < date(2025, 1, 1) else (1 if d < date(2025, 9, 1) else 3))
    return nxt_wd(3 if d < date(2025, 9, 1) else 1)


def idx_charges(b, x, lot, d):
    stt = 0.001 if d >= date(2024, 10, 1) else 0.000625
    exch = 0.00035 * (b + x) * lot
    return 80 + stt * x * lot + exch + 0.00003 * b * lot + 0.18 * (80 + exch)


def index_opts(api, trend) -> pd.DataFrame:
    end = date.today() - timedelta(days=1)
    step = {"NIFTY": 50, "BANKNIFTY": 100, "SENSEX": 100}
    lots, series, vols = {}, {}, {}
    for name in ("NIFTY", "BANKNIFTY", "SENSEX"):
        try:
            lots[name] = int(api._listed(name, ["CE"])["lot_size"].iloc[0])
        except Exception:
            lots[name] = {"NIFTY": 65, "BANKNIFTY": 30, "SENSEX": 20}[name]
        df = B.load(api, config.INDICES[name]["spot_key"], f"spot_{name}", end)
        series[name] = B.prep(df, has_vol=False)
        dc = df.groupby(df["ts"].dt.date)["close"].last()
        vols[name] = (np.log(dc / dc.shift()).rolling(20).std() * math.sqrt(252) * 1.15).clip(lower=0.11)
    days = sorted({d for s in series.values() for d in s["day"].unique() if d >= START})
    weeks = len(days) / 5
    print(f"\n=== 2. INDEX OPTIONS: Nifty, Bank Nifty, Sensex 5-min, {days[0]} to {days[-1]} ({weeks:.0f} weeks); "
          f"lots {lots} ===")
    res = []
    for rr, last, htf in product((2.0, 3.0, 4.0), ("10:00", "11:30"), (False, True)):
        cfg = {**B.BASE, "rr": rr, "htf": htf, "last_entry": last}
        rows = []
        for name, s in series.items():
            for t in B.signals(s, name, "Index", cfg, None):
                d = t["day"]
                if d < START:
                    continue
                up = t["side"] == "CE"
                e = idx_expiry(name, d)
                h0 = (15.5 - int(t["time"][:2]) - int(t["time"][3:]) / 60) / 6.25
                h1 = (15.5 - int(t["exit_time"][:2]) - int(t["exit_time"][3:]) / 60) / 6.25
                n = max(np.busday_count(d, e), 1)
                v = vols[name].get(d, np.nan)
                v = 0.14 if v != v else float(v)
                k = round(t["entry"] / step[name]) * step[name]
                b = SO.bs(t["entry"], k, (n + h0) / 252, v, up) * 1.003
                x = SO.bs(t["exit"], k, (n + h1) / 252, v, up) * 0.997
                rs = (x - b) * lots[name] - idx_charges(b, x, lots[name], d)
                rows.append((d, name, t["R"], rs))
        tag = " <= LIVE" if (rr, last, htf) == (4.0, "10:00", False) else ""
        set_ = f"{rr:g}R to {last} 15m-trend {'on' if htf else 'off'}{tag}"
        r = pd.DataFrame(rows, columns=["d", "name", "R", "rs"])
        res.append({"Strategy": "Index", "Setting": set_, "Measured as": "R (index)",
                    **per_year(r.d, r.R, weeks, "R", "R")})
        res.append({"Strategy": "Index", "Setting": set_, "Measured as": "Rs/lot ATM option",
                    **per_year(r.d, r.rs, weeks, "Rs", "Rs")})
        if tag:
            for name in series:
                g = r[r.name == name]
                res.append({"Strategy": "Index", "Setting": f"  LIVE, {name} only", "Measured as": "Rs/lot ATM option",
                            **per_year(g.d, g.rs, weeks, "Rs", "Rs")})
    df = pd.DataFrame(res)
    for unit, lab in (("R (index)", "R"), ("Rs/lot ATM option", "Rs")):
        g = df[df["Measured as"] == unit]
        cols = ["Setting", "Trades/week", "Win %", "PF", f"Avg {lab}"] + [f"{y} {lab}" for y in YEARS] + \
               [f"{y} PF" for y in YEARS] + ["Losing years"]
        print(f"\n-- measured as {unit} --")
        print(g[cols].to_string(index=False))
    return df


# ------------------------------------------------------------------ 3. stock options / futures
def stocks(api, trend) -> pd.DataFrame:
    end = date.today() - timedelta(days=1)
    wl = set(config.STOCKS["whitelist"])
    series, lots, vols = {}, {}, {}
    for row in api.fno_stock_futures(date.today()).to_dict("records"):
        sym = row["underlying_symbol"]
        if sym in wl:
            df = B.load(api, row["underlying_key"], f"eq_{sym}", end)
            if len(df) > 100:
                series[sym] = B.prep(df, has_vol=True)
                lots[sym] = int(row["lot_size"])
                dc = df.groupby(df["ts"].dt.date)["close"].last()
                vols[sym] = (np.log(dc / dc.shift()).rolling(20).std() * math.sqrt(252) * 1.15).clip(lower=0.2)
    days = sorted({d for s in series.values() for d in s["day"].unique() if d >= START})
    weeks = len(days) / 5
    print(f"\n=== 3. STOCK OPTIONS / FUTURES: {len(series)} whitelist stocks 5-min, {days[0]} to {days[-1]} "
          f"({weeks:.0f} weeks); Rs per lot after charges ===")
    rows = []
    for rr in (2.0, 3.0, 4.0):
        cfg = {**B.BASE, "rr": rr, "htf": False, "last_entry": "11:30", "nifty_filter": False, "stock_sl": (0.35, 1.2)}
        for sym, df in series.items():
            tsm = dict(zip(zip(df["day"], df["hm"]), df["ts"]))
            for t in B.signals(df, sym, "Stock", cfg, trend):
                if t["day"] < START:
                    continue
                v = vols[sym].get(t["day"], np.nan)
                v = 0.3 if v != v else float(v)
                nt = trend.get(tsm.get((t["day"], t["time"])))
                rows.append({**t, "rr": rr, "nifty": "with" if (nt or 0) == (1 if t["side"] == "CE" else -1) else "against",
                             **SO.price(t, lots[sym], v)})
    T = pd.DataFrame(rows)
    sl_sets = {"0.35-0.8": (0.35, 0.8), "0.5-1.2": (0.5, 1.2), "0.35-1.2": (0.35, 1.2)}
    res = []
    for rr, side, nif, last, sls, inst in product((2.0, 3.0, 4.0), ("CE", "PE", "both"), ("any", "with", "against"),
                                                 ("10:00", "10:30", "11:30"), sl_sets, ("FUT", "ATM", "ITM")):
        lo, hi = sl_sets[sls]
        g = T[(T.rr == rr) & (T.time <= last) & (T.sl_pct >= lo) & (T.sl_pct <= hi)]
        if side != "both":
            g = g[g.side == side]
        if nif != "any":
            g = g[g.nifty == nif]
        if g[inst].notna().sum() < 50:
            continue
        tag = " <= LIVE" if (rr, side, nif, last, sls) == (4.0, "PE", "with", "10:00", "0.35-0.8") else \
              (" <= futures candidate" if (rr, side, nif, last, sls) == (4.0, "PE", "against", "10:00", "0.35-1.2") else "")
        res.append({"Strategy": "Stocks", "Setting": f"{rr:g}R {side} Nifty-{nif} to {last} SL {sls}{tag}",
                    "Measured as": inst, **per_year(g["day"], g[inst], weeks, "Rs", "Rs")})
    df = pd.DataFrame(res)
    cols = ["Setting", "Measured as", "Trades/week", "Win %", "PF", "Avg Rs"] + [f"{y} Rs" for y in YEARS] + \
           [f"{y} PF" for y in YEARS] + ["Losing years"]
    print("\n-- live rule and futures candidate --")
    print(df[df.Setting.str.contains("<=")][cols].to_string(index=False))
    for inst in ("FUT", "ATM", "ITM"):
        g = df[(df["Measured as"] == inst) & (df["Trades/week"] >= 1)]
        print(f"\n-- top 10 {inst} by WORST year (>= 1 trade/week); profitable every year: "
              f"{int((g['Losing years'] == 0).sum())} of {len(g)} settings --")
        print(g.sort_values("Worst year", ascending=False)[cols].head(10).to_string(index=False))
    return df


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.25
    B.START = START
    B.CACHE = config.CACHE_DIR / "bt2022"
    end = date.today() - timedelta(days=1)
    n = B.prep(B.load(api, config.INDICES["NIFTY"]["spot_key"], "spot_NIFTY", end), has_vol=False)
    trend = dict(zip(n["ts"], np.sign(n["ema20"] - n["ema50"])))
    parts = []
    for fn in (lambda: swing(api), lambda: index_opts(api, trend), lambda: stocks(api, trend)):
        try:
            parts.append(fn())
        except Exception as e:   # one part failing must not lose the others
            print(f"\n!! part failed: {type(e).__name__}: {str(e)[:200]}")
    if parts:
        pd.concat(parts, ignore_index=True).to_excel(OUT, index=False)


if __name__ == "__main__":
    main()
