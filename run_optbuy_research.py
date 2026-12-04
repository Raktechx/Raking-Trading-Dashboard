"""Option BUYING only: which way of buying stock options made money every year, Jan 2022 - today?

Two signal sources, each traded only by BUYING options (no selling, no spreads), Rs per lot after all costs:
A. SWING (daily data, F&O stocks only): the live leader-pullback scan (RSI(2) < 3 or 5, buy limit 1-2% below
   the close, SL 3 ATR / TP 2 ATR on the stock, exit by day 3, 5 or 10). Traded as a bought CALL:
   ATM, 5% ITM or 10% ITM, monthly expiry with >= 15 trading days left (sold well before expiry, so no
   physical settlement). Shares shown for comparison.
B. INTRADAY (5-min, top-50 whitelist): opening-range signals (2/3/4R, CE/PE/both, Nifty with/against/any,
   entry to 10:00 or 11:30, SL bands) traded as a bought ATM, 3% ITM, 6% ITM option of the current month, or
   3% ITM of the next month when fewer than 10 trading days are left. Futures shown for comparison only.
Both: optional 'quiet stock' filter (20-day volatility below its 1-year median = cheaper options).
Option prices are MODELLED (Black-Scholes; no history of real quotes is available):
  base : IV = 20-day realised vol x 1.15 at entry and at exit (exit uses the vol known that day)
  harsh: swing IV x 1.30 at entry and x 1.00 at exit (volatility crush); intraday 1.20 -> 1.10;
         and 1.5x the bid-ask slippage.
Slippage per side: swing ATM 1%, ITM5 1.25%, ITM10 1.75%; intraday ATM 0.5%, ITM3 0.75%, ITM6 1%.
Charges: Rs 80 brokerage per round trip, exchange fee, stamp, GST and STT on the sell side by date:
options 0.0625% (to Sep 2024), 0.10% (Oct 2024 - Mar 2026), 0.15% (from Apr 2026); futures 0.0125/0.02/0.05%.
A setting must make money in EVERY year under the HARSH case to count. Today's stock list and lot sizes are used
for all years (survivorship bias). Output: data/optbuy_research.txt / .xlsx. Alerts only, no orders.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from itertools import product

import numpy as np
import pandas as pd

import run_backtest_2024 as B
import run_short_research as rsr
import run_stockopt_research as SO
from raking import config

START = date(2022, 1, 1)
OUT = config.DATA_DIR / "optbuy_research.xlsx"
YEARS = ("2022", "2023", "2024", "2025", "2026")
pd.set_option("display.width", 340)
pd.set_option("display.max_columns", 40)


def stt_opt(d):
    return 0.000625 if d < date(2024, 10, 1) else 0.001 if d < date(2026, 4, 1) else 0.0015


def stt_fut(d):
    return 0.000125 if d < date(2024, 10, 1) else 0.0002 if d < date(2026, 4, 1) else 0.0005


def opt_charges(buy, sell, lot, d):
    exch = (0.0005 if d < date(2024, 10, 1) else 0.00035) * (buy + sell) * lot
    return 80 + stt_opt(d) * sell * lot + exch + 0.00003 * buy * lot + 0.18 * (80 + exch)


def fut_charges(buy, sell, lot, d):
    exch = 0.000017 * (buy + sell) * lot
    return 80 + stt_fut(d) * sell * lot + exch + 0.00002 * buy * lot + 0.18 * (80 + exch) + 0.0002 * buy * lot


def next_month_expiry(d):
    n = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return SO.monthly_expiry(n.year, n.month)


def expiry_min(d, min_days):
    e = SO.monthly_expiry(d.year, d.month)
    while np.busday_count(d, e) < min_days:
        e = next_month_expiry(e)
    return e


def pf(x):
    x = pd.Series(x).dropna()
    return round(x[x > 0].sum() / -x[x <= 0].sum(), 2) if (x <= 0).any() and len(x) else np.nan


def summary(dates, rs, pct, prem, weeks):
    d = pd.DataFrame({"y": pd.Series(dates).astype(str).str[:4].values, "v": np.asarray(rs, float),
                      "p": np.asarray(pct, float), "m": np.asarray(prem, float)}).dropna()
    if len(d) < 30:
        return None
    out = {"Trades": len(d), "Trades/week": round(len(d) / weeks, 2), "Win %": round((d.v > 0).mean() * 100, 1),
           "PF": pf(d.v), "Avg Rs": int(d.v.mean()), "Avg % on premium": round(d.p.mean() * 100, 1),
           "Avg premium Rs": int(d.m.mean()), "Worst trade Rs": int(d.v.min())}
    yrs = []
    for y in YEARS:
        g = d[d.y == y].v
        out[f"{y} Rs"] = int(g.sum()) if len(g) else np.nan
        if len(g):
            yrs.append(g.sum())
    out["Total Rs"] = int(d.v.sum())
    out["Worst year"] = int(min(yrs)) if yrs else np.nan
    out["Losing years"] = sum(v < 0 for v in yrs)
    return out


# ------------------------------------------------------------------ A. swing -> bought calls
SW_SLIP = {"ATM": 0.01, "ITM5": 0.0125, "ITM10": 0.0175}
SW_MNY = {"ATM": 0.0, "ITM5": 0.05, "ITM10": 0.10}
SW_SCEN = {"base": (1.15, 1.15, 1.0), "harsh": (1.30, 1.00, 1.5)}


def swing_trade(p, j, i, limit, hold):
    """Live swing exits on the stock: (entry_idx, exit_idx, fill, exit_price) or None."""
    O, H, L, C, A = (p.a[k][:, j] for k in ("O", "H", "L", "C", "atr"))
    n, e = len(p.dates), i + 1
    if e >= n or np.isnan(O[e]) or np.isnan(C[i]) or np.isnan(A[i]) or A[i] <= 0:
        return None
    lim, atr = C[i] * (1 - limit), A[i]
    if L[e] > lim:
        return None
    px = min(O[e], lim)
    sl, tp = lim - 3.0 * atr, lim + 2.0 * atr
    last, xs, k = min(e + hold, n - 1), None, e
    for k in range(e, last + 1):
        if np.isnan(C[k]):
            continue
        if k > e and O[k] <= sl:
            xs = O[k]
        elif L[k] <= sl:
            xs = sl
        elif k > e and O[k] >= tp:
            xs = O[k]
        elif k > e and H[k] >= tp:
            xs = tp
        if xs is not None:
            break
    if xs is None:
        k, xs = last, p.a["Cf"][last, j]
    return None if np.isnan(xs) else (e, k, px, xs)


def swing_price(p, j, i, e, k, px, xs, lot, rv):
    d0, d1 = (date.fromisoformat(p.dates[x]) for x in (e, k))
    out = {"stock": ((xs * 0.9985 - px * 1.0015) * lot, xs / px * 0.997 - 1, px * lot)}
    exp = expiry_min(d0, 15)
    t0 = np.busday_count(d0, exp) / 252
    t1 = np.busday_count(d1, exp) / 252
    v0 = rv[i, j] if not np.isnan(rv[i, j]) else 0.3
    v1 = rv[k - 1, j] if k > e and not np.isnan(rv[k - 1, j]) else v0
    st = SO.step(px)
    for name, mny in SW_MNY.items():
        kk = round(px * (1 - mny) / st) * st
        for sc, (m0, m1, sk) in SW_SCEN.items():
            b = SO.bs(px, kk, t0, max(v0 * m0, 0.2), True)
            x = SO.bs(xs, kk, t1, max(v1 * m1, 0.2), True)
            if b < 1:
                continue
            buy, sell = b * (1 + SW_SLIP[name] * sk), x * (1 - SW_SLIP[name] * sk)
            rs = (sell - buy) * lot - opt_charges(buy, sell, lot, d1)
            out[f"{name}|{sc}"] = (rs, rs / (buy * lot), buy * lot)
    return out


def swing(api) -> pd.DataFrame:
    from raking.upstox import UpstoxError
    from run_swing_research import equities
    from run_pullback_research import extras
    rsr.FROM = "2021-01-01"
    end = date.today() - timedelta(days=1)
    fno = api.fno_stock_futures(date.today())
    lot_of = dict(zip(fno["underlying_symbol"], fno["lot_size"]))
    nf = rsr.daily(api, config.INDICES["NIFTY"]["spot_key"], end)["close"]
    idx, frames = nf.index, {}
    for sym, key in equities(api):
        if sym not in lot_of:
            continue
        try:
            d = rsr.daily(api, key, end)
        except UpstoxError:
            continue
        if len(d) > 220:
            frames[sym] = d
    p = rsr.Panel(frames, idx)
    extras(p)
    rv_df = np.log(p.C / p.C.shift()).rolling(20).std() * math.sqrt(252)
    low = (rv_df < rv_df.rolling(250, min_periods=120).median()).values
    rv = rv_df.values
    lots = np.array([int(lot_of.get(c, 1)) for c in p.C.columns])
    nifty_up = (nf > nf.rolling(50).mean()).reindex(idx).fillna(False).values[:, None]
    base = p.liq25 & (p.C > p.sma200) & p.F["F1"] & nifty_up
    t0 = p.dates.index(next(d for d in p.dates if d >= str(START)))
    weeks = (len(p.dates) - t0) / 5
    print(f"\n=== A. SWING -> BOUGHT CALLS: {len(frames)} F&O stocks, {p.dates[t0]} to {p.dates[-1]} ({weeks:.0f} weeks) ===")
    res = []
    for thr, limit, hold, vf in product((3, 5), (0.01, 0.02), (3, 5, 10), ("any", "quiet")):
        S = (base & (p.rsi < thr)).fillna(False).values
        if vf == "quiet":
            S = S & low
        busy, trades = np.full(S.shape[1], -1), []
        for i in range(t0, len(p.dates) - 1):
            for j in np.flatnonzero(S[i]):
                if busy[j] >= i:
                    continue
                t = swing_trade(p, j, i, limit, hold)
                if t:
                    busy[j] = t[1]
                    trades.append((p.dates[t[0]], swing_price(p, j, i, *t, lots[j], rv)))
        live = (thr, limit, hold, vf) == (3, 0.02, 10, "any")
        name = f"RSI2<{thr} limit {limit:.0%} exit by day {hold} {vf}{' <= LIVE swing' if live else ''}"
        for inst in ["stock"] + [f"{m}|{s}" for m in SW_MNY for s in SW_SCEN]:
            got = [(dt, tr[inst]) for dt, tr in trades if inst in tr]
            s = summary([g[0] for g in got], [g[1][0] for g in got], [g[1][1] for g in got],
                        [g[1][2] for g in got], weeks)
            if s:
                m, _, sc = inst.partition("|")
                res.append({"Part": "A swing", "Setting": name, "Bought": m if m == "stock" else f"{m} call",
                            "Case": sc or "-", **s})
    return pd.DataFrame(res)


# ------------------------------------------------------------------ B. intraday -> bought options
IN_SLIP = {"ATM": 0.005, "ITM3": 0.0075, "ITM6": 0.01, "ITM3 next": 0.0075}
IN_MNY = {"ATM": 0.0, "ITM3": 0.03, "ITM6": 0.06, "ITM3 next": 0.03}
IN_SCEN = {"base": (1.15, 1.15, 1.0), "harsh": (1.20, 1.10, 1.5)}


def intraday_price(t, lot, rv):
    d, up = t["day"], t["side"] == "CE"
    s0, s1, sgn = t["entry"], t["exit"], 1 if t["side"] == "CE" else -1
    out = {"FUT": (sgn * (s1 - s0) * lot - fut_charges(s0, s1, lot, d), np.nan, s0 * lot)}
    h0 = (15.5 - int(t["time"][:2]) - int(t["time"][3:]) / 60) / 6.25
    h1 = (15.5 - int(t["exit_time"][:2]) - int(t["exit_time"][3:]) / 60) / 6.25
    cur = SO.expiry_for(d)
    st = SO.step(s0)
    for name, mny in IN_MNY.items():
        exp = cur
        if name.endswith("next") and np.busday_count(d, cur) < 10:
            exp = next_month_expiry(cur)
        days = max(np.busday_count(d, exp), 0)
        ta, tb = (days + h0) / 252, (days + h1) / 252
        kk = round((s0 * (1 - mny) if up else s0 * (1 + mny)) / st) * st
        for sc, (m0, m1, sk) in IN_SCEN.items():
            b = SO.bs(s0, kk, ta, max(rv * m0, 0.2), up)
            x = SO.bs(s1, kk, tb, max(rv * m1, 0.2), up)
            if b < 1:
                continue
            buy, sell = b * (1 + IN_SLIP[name] * sk), x * (1 - IN_SLIP[name] * sk)
            rs = (sell - buy) * lot - opt_charges(buy, sell, lot, d)
            out[f"{name}|{sc}"] = (rs, rs / (buy * lot), buy * lot)
    return out


def intraday(api, trend) -> pd.DataFrame:
    end = date.today() - timedelta(days=1)
    wl = set(config.STOCKS["whitelist"])
    series, lots, rvs, lows = {}, {}, {}, {}
    for row in api.fno_stock_futures(date.today()).to_dict("records"):
        sym = row["underlying_symbol"]
        if sym in wl:
            df = B.load(api, row["underlying_key"], f"eq_{sym}", end)
            if len(df) > 100:
                series[sym] = B.prep(df, has_vol=True)
                lots[sym] = int(row["lot_size"])
                dc = df.groupby(df["ts"].dt.date)["close"].last()
                r = (np.log(dc / dc.shift()).rolling(20).std() * math.sqrt(252)).shift(1)   # known before the day
                rvs[sym], lows[sym] = r, r < r.rolling(250, min_periods=120).median()
    days = sorted({d for s in series.values() for d in s["day"].unique() if d >= START})
    weeks = len(days) / 5
    print(f"\n=== B. INTRADAY -> BOUGHT OPTIONS: {len(series)} whitelist stocks 5-min, {days[0]} to {days[-1]} "
          f"({weeks:.0f} weeks) ===")
    rows = []
    for rr in (2.0, 3.0, 4.0):
        cfg = {**B.BASE, "rr": rr, "htf": False, "last_entry": "11:30", "nifty_filter": False, "stock_sl": (0.35, 1.2)}
        for sym, df in series.items():
            tsm = dict(zip(zip(df["day"], df["hm"]), df["ts"]))
            for t in B.signals(df, sym, "Stock", cfg, trend):
                if t["day"] < START:
                    continue
                v = rvs[sym].get(t["day"], np.nan)
                v = 0.3 if v != v else float(v)
                nt = trend.get(tsm.get((t["day"], t["time"])))
                rows.append({"day": t["day"], "time": t["time"], "side": t["side"], "sl_pct": t["sl_pct"], "rr": rr,
                             "nifty": "with" if (nt or 0) == (1 if t["side"] == "CE" else -1) else "against",
                             "quiet": bool(lows[sym].get(t["day"], False)), **intraday_price(t, lots[sym], v)})
    T = pd.DataFrame(rows)
    insts = ["FUT"] + [f"{m}|{s}" for m in IN_MNY for s in IN_SCEN]
    sl_sets = {"0.35-0.8": (0.35, 0.8), "0.5-1.2": (0.5, 1.2), "0.35-1.2": (0.35, 1.2)}
    res = []
    for rr, side, nif, last, sls, vf in product((2.0, 3.0, 4.0), ("CE", "PE", "both"), ("any", "with", "against"),
                                                ("10:00", "11:30"), sl_sets, ("any", "quiet")):
        lo, hi = sl_sets[sls]
        g = T[(T.rr == rr) & (T.time <= last) & (T.sl_pct >= lo) & (T.sl_pct <= hi)]
        if side != "both":
            g = g[g.side == side]
        if nif != "any":
            g = g[g.nifty == nif]
        if vf == "quiet":
            g = g[g.quiet]
        tag = " <= LIVE" if (rr, side, nif, last, sls, vf) == (4.0, "PE", "any", "10:00", "0.35-0.8", "any") else \
              (" <= futures candidate" if (rr, side, nif, last, sls, vf) == (4.0, "PE", "against", "10:00", "0.35-1.2", "any") else "")
        name = f"{rr:g}R {side} Nifty-{nif} to {last} SL {sls} {vf}{tag}"
        for inst in insts:
            if inst not in g:
                continue
            h = g[g[inst].notna()]
            s = summary(h["day"], [x[0] for x in h[inst]], [x[1] for x in h[inst]], [x[2] for x in h[inst]], weeks)
            if s:
                m, _, sc = inst.partition("|")
                res.append({"Part": "B intraday", "Setting": name, "Bought": m, "Case": sc or "-", **s})
    return pd.DataFrame(res)


# ------------------------------------------------------------------ report
COLS = ["Setting", "Bought", "Case", "Trades/week", "Win %", "PF", "Avg Rs", "Avg % on premium", "Avg premium Rs"] + \
       [f"{y} Rs" for y in YEARS] + ["Losing years"]


def report(df: pd.DataFrame, part: str, min_week: float) -> None:
    if df.empty or "Part" not in df:
        print(f"\n(no {part} setting had 30+ trades)")
        return
    d = df[df.Part == part]
    print("\n-- reference rows (live rule) --")
    print(d[d.Setting.str.contains("<=")][COLS].to_string(index=False))
    opt = d[(d.Bought != "stock") & (d.Bought != "FUT")]
    harsh = opt[(opt.Case == "harsh") & (opt["Trades/week"] >= min_week)]
    good = harsh[harsh["Losing years"] == 0]
    print(f"\n-- option buys profitable in EVERY year in the HARSH case (>= {min_week} trades/week): "
          f"{len(good)} of {len(harsh)} --")
    print(harsh.sort_values("Worst year", ascending=False)[COLS].head(15).to_string(index=False))
    if len(good):
        keys = good.sort_values("Worst year", ascending=False).head(5)[["Setting", "Bought"]]
        both = d.merge(keys, on=["Setting", "Bought"])
        print("\n-- same top 5, base vs harsh --")
        print(both.sort_values(["Setting", "Bought", "Case"])[COLS].to_string(index=False))


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.25
    B.START = START
    B.CACHE = config.CACHE_DIR / "bt2022"
    print(__doc__)
    parts = []
    try:
        parts.append(swing(api))
        report(parts[-1], "A swing", 0.3)
    except Exception as e:       # one part failing must not lose the other
        print(f"\n!! swing part failed: {type(e).__name__}: {str(e)[:200]}")
    try:
        end = date.today() - timedelta(days=1)
        n = B.prep(B.load(api, config.INDICES["NIFTY"]["spot_key"], "spot_NIFTY", end), has_vol=False)
        trend = dict(zip(n["ts"], np.sign(n["ema20"] - n["ema50"])))
        parts.append(intraday(api, trend))
        report(parts[-1], "B intraday", 1.0)
    except Exception as e:
        print(f"\n!! intraday part failed: {type(e).__name__}: {str(e)[:200]}")
    if parts:
        pd.concat(parts, ignore_index=True).to_excel(OUT, index=False)


if __name__ == "__main__":
    main()
