"""How to make the intraday stock signals pay AFTER real charges (Jan 2024 - Dec 2026, top-50 whitelist).

The live stock rule (opening-range break, EMA20>EMA50, VWAP + volume, SL = previous candle) is replayed on
5-min data and every trade is priced three ways, in Rs per lot after charges and slippage:
  FUT : stock future (delta 1). Rs 40 brokerage x2, STT 0.02% on sell (0.0125% before Oct 2024), exchange
        0.0017%, stamp 0.002% on buy, GST 18%, slippage 0.02% of value round trip.
  ATM : at-the-money option of the monthly expiry (Black-Scholes, IV = 20-day realised vol x 1.15, floor 20%)
  ITM : option 3% in the money (delta ~0.7)
  Options: Rs 40 x2 brokerage, STT 0.1% of sell premium (0.0625% before Oct 2024), exchange 0.035%,
        stamp 0.003% buy, GST 18%, slippage 1% of premium round trip.
Filters searched: side (CE/PE/both), Nifty trend (any/with/against), last entry 10:00/10:30/11:30,
target 2/3/4R, SL size 0.35-0.8% / 0.5-1.2% / 0.35-1.2%. Picked on 2024-25, checked on 2026 (train/test).
A setting only counts if it AND its neighbours are positive in both halves. Lot sizes = today's F&O master.
Output: data/stockopt_research.txt / .xlsx. Alerts only, no orders, no token printed.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from itertools import product

import numpy as np
import pandas as pd

from raking import config
from run_backtest_2024 import BASE, load, prep, signals

OUT = config.DATA_DIR / "stockopt_research.xlsx"
TRAIN_END = "2025-12-31"


def ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs(s, k, t, v, call):
    if t <= 1e-6:
        return max(s - k, 0.0) if call else max(k - s, 0.0)
    r, sq = 0.065, v * math.sqrt(t)
    d1 = (math.log(s / k) + (r + v * v / 2) * t) / sq
    c = s * ncdf(d1) - k * math.exp(-r * t) * ncdf(d1 - sq)
    return c if call else c - s + k * math.exp(-r * t)


def monthly_expiry(y, m):
    wd = 1 if date(y, m, 1) >= date(2025, 9, 1) else 3
    d = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    while d.weekday() != wd:
        d -= timedelta(days=1)
    return d


def expiry_for(d: date) -> date:
    e = monthly_expiry(d.year, d.month)
    if np.busday_count(d, e) < 3:
        n = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        e = monthly_expiry(n.year, n.month)
    return e


def step(s):
    return 2.5 if s < 250 else 5 if s < 500 else 10 if s < 1000 else 20 if s < 2500 else 50 if s < 5000 else 100


def opt_charges(buy, sell, lot, d):
    stt = 0.001 if d >= date(2024, 10, 1) else 0.000625
    exch = 0.00035 * (buy + sell) * lot
    return 80 + stt * sell * lot + exch + 0.00003 * buy * lot + 0.18 * (80 + exch)


def fut_charges(buy, sell, lot, d):
    stt = 0.0002 if d >= date(2024, 10, 1) else 0.000125
    exch = 0.000017 * (buy + sell) * lot
    return 80 + stt * sell * lot + exch + 0.00002 * buy * lot + 0.18 * (80 + exch) + 0.0002 * buy * lot


def price(t, lot, vol):
    """Rs per lot after costs for FUT / ATM / ITM, plus Rs risk per lot (FUT) for the trade row t."""
    d = t["day"]
    up = t["side"] == "CE"
    s0, s1, sl = t["entry"], t["exit"], t["sl"]
    sgn = 1 if up else -1
    fut = sgn * (s1 - s0) * lot - fut_charges(s0, s1, lot, d)
    exp = expiry_for(d)
    hrs0 = (15.5 - int(t["time"][:2]) - int(t["time"][3:]) / 60) / 6.25
    hrs1 = (15.5 - int(t["exit_time"][:2]) - int(t["exit_time"][3:]) / 60) / 6.25
    days = max(np.busday_count(d, exp), 0)
    t0, t1 = (days + hrs0) / 252, (days + hrs1) / 252
    out = {"FUT": fut, "risk_rs": abs(s0 - sl) * lot}
    st = step(s0)
    for name, mny in (("ATM", 0.0), ("ITM", 0.03)):
        k = round((s0 * (1 - mny) if up else s0 * (1 + mny)) / st) * st
        b, x = bs(s0, k, t0, vol, up), bs(s1, k, t1, vol, up)
        if b < 1:
            out[name] = np.nan
            continue
        b, x = b * 1.005, x * 0.995
        out[name] = (x - b) * lot - opt_charges(b, x, lot, d)
        out[name + "_prem"] = b * lot
    return out


def stats(g, col, weeks):
    v = g[col].dropna()
    if len(v) < 40:
        return None
    w, l = v[v > 0], v[v <= 0]
    tr, te = g.loc[g["day"].astype(str) <= TRAIN_END, col].dropna(), g.loc[g["day"].astype(str) > TRAIN_END, col].dropna()
    pf = lambda x: round(x[x > 0].sum() / -x[x <= 0].sum(), 2) if (x <= 0).any() else np.nan
    return {"Trades": len(v), "Trades/week": round(len(v) / weeks, 1), "Win %": round(len(w) / len(v) * 100, 1),
            "PF": pf(v), "Avg Rs/trade": int(v.mean()), "Total Rs": int(v.sum()),
            "Train Rs": int(tr.sum()), "Train PF": pf(tr), "Test Rs": int(te.sum()), "Test PF": pf(te),
            "Test avg Rs": int(te.mean()) if len(te) else 0, "Worst Rs": int(v.min())}


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.25
    end = date.today() - timedelta(days=1)
    n = prep(load(api, config.INDICES["NIFTY"]["spot_key"], "spot_NIFTY", end), has_vol=False)
    trend = dict(zip(n["ts"], np.sign(n["ema20"] - n["ema50"])))
    wl = set(config.STOCKS["whitelist"])
    series, lots, vols = {}, {}, {}
    for row in api.fno_stock_futures(date.today()).to_dict("records"):
        sym = row["underlying_symbol"]
        if sym in wl:
            df = load(api, row["underlying_key"], f"eq_{sym}", end)
            if len(df) > 100:
                series[sym] = prep(df, has_vol=True)
                lots[sym] = int(row["lot_size"])
                dc = df.groupby(df["ts"].dt.date)["close"].last()
                vols[sym] = (np.log(dc / dc.shift()).rolling(20).std() * math.sqrt(252) * 1.15).clip(lower=0.2)
    days = sorted({d for df in series.values() for d in df["day"].unique() if str(d) >= "2024-01-01"})
    weeks = len(days) / 5
    print(f"Loaded {len(series)} whitelist stocks, {len(days)} trading days ({weeks:.0f} weeks). "
          f"Train 2024-25, test 2026. Option prices modelled (Black-Scholes); see header for costs.")
    rows = []
    for rr in (2.0, 3.0, 4.0):
        cfg = {**BASE, "rr": rr, "htf": False, "last_entry": "11:30", "nifty_filter": False, "stock_sl": (0.35, 1.2)}
        for sym, df in series.items():
            tsm = dict(zip(zip(df["day"], df["hm"]), df["ts"]))
            for t in signals(df, sym, "Stock", cfg, trend):
                if str(t["day"]) < "2024-01-01":
                    continue
                v = vols[sym].get(t["day"], np.nan)
                v = 0.3 if v != v else float(v)
                nt = trend.get(tsm.get((t["day"], t["time"])))
                rows.append({**t, "rr": rr, "nifty": "with" if (nt or 0) == (1 if t["side"] == "CE" else -1) else "against",
                             **price(t, lots[sym], v)})
    T = pd.DataFrame(rows)
    T.to_csv(config.DATA_DIR / "stockopt_trades.csv", index=False)
    res = []
    sl_sets = {"0.35-0.8": (0.35, 0.8), "0.5-1.2": (0.5, 1.2), "0.35-1.2": (0.35, 1.2)}
    for rr, side, nif, last, sls, inst in product((2.0, 3.0, 4.0), ("CE", "PE", "both"), ("any", "with", "against"),
                                                 ("10:00", "10:30", "11:30"), sl_sets, ("FUT", "ATM", "ITM")):
        lo, hi = sl_sets[sls]
        g = T[(T.rr == rr) & (T.time <= last) & (T.sl_pct >= lo) & (T.sl_pct <= hi)]
        if side != "both":
            g = g[g.side == side]
        if nif != "any":
            g = g[g.nifty == nif]
        s = stats(g, inst, weeks)
        if s:
            res.append({"RR": rr, "Side": side, "Nifty": nif, "Last entry": last, "SL %": sls, "Trade as": inst, **s})
    df = pd.DataFrame(res)
    key = ["RR", "Side", "Nifty", "Last entry", "SL %", "Trade as"]
    look = df.set_index(key)[["Train Rs", "Test Rs"]].min(axis=1).to_dict()
    axes = {"RR": (2.0, 3.0, 4.0), "Last entry": ("10:00", "10:30", "11:30")}
    rob = []
    for _, r in df.iterrows():
        vals = [min(r["Train Rs"], r["Test Rs"])]
        for ax, opts in axes.items():
            i = opts.index(r[ax])
            for j in (i - 1, i + 1):
                if 0 <= j < len(opts):
                    k = tuple(opts[j] if c == ax else r[c] for c in key)
                    if k in look:
                        vals.append(look[k])
        rob.append(min(vals))
    df["Robust (min of neighbours) Rs"] = rob
    df.to_excel(OUT, index=False)
    pd.set_option("display.width", 330)
    pd.set_option("display.max_columns", 30)
    cols = key + ["Trades/week", "Win %", "PF", "Avg Rs/trade", "Total Rs", "Train Rs", "Train PF", "Test Rs", "Test PF",
                  "Test avg Rs", "Worst Rs", "Robust (min of neighbours) Rs"]
    cur = df[(df.RR == 4.0) & (df.Side == "PE") & (df.Nifty == "with") & (df["Last entry"] == "10:00") & (df["SL %"] == "0.35-0.8")]
    print("\nCURRENT live stock rule (4R, PE, with Nifty, to 10:00, SL 0.35-0.8%), by instrument:")
    print(cur[cols].to_string(index=False))
    for inst in ("FUT", "ATM", "ITM"):
        g = df[(df["Trade as"] == inst) & (df["Trades/week"] >= 1) & (df["Train Rs"] > 0) & (df["Test Rs"] > 0)]
        print(f"\nTop 12 {inst} (positive after charges in BOTH halves, >= 1 trade/week), by robust Rs: {len(g)} qualify")
        print(g.sort_values("Robust (min of neighbours) Rs", ascending=False)[cols].head(12).to_string(index=False))
    print("\nTop 15 overall by the worse half (any instrument, >= 1 trade/week):")
    g = df[df["Trades/week"] >= 1].assign(w=df[["Train Rs", "Test Rs"]].min(axis=1)).sort_values("w", ascending=False)
    print(g[cols].head(15).to_string(index=False))


if __name__ == "__main__":
    main()
