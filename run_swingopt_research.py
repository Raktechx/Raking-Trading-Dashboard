"""Can the swing setup be traded with stock options? Jan 2024 - Dec 2026, F&O stocks only.

Signals are exactly the live swing scan (leader pullback, RSI(2) below 3 or 5, buy limit 2% below the close,
SL 3 ATR, TP 2 ATR on the stock, exit by the 10th trading day). Each signal is then traded four ways:
  stock   : the shares themselves (the live swing rule, for comparison)
  ATM CE  : buy the at-the-money call of the monthly expiry with >= 15 trading days left
  ITM CE  : buy the call 5% in the money (delta ~0.7, less time decay)
  CE+exit5: ATM call but exit by day 5 (less decay)
Option prices are MODELLED (Black-Scholes), not real quotes: IV = 20-day realised volatility x 1.15
(floor 20%), held constant; time decay uses the real expiry calendar (last Thursday, last Tuesday from
Sep 2025). Costs per option trade: Rs 60 brokerage + 0.125% STT on the sell + 0.05% other fees on turnover
+ 2% of premium bid-ask slippage (round trip). Stock costs 0.30% round trip.
Result per trade in % of money put in, and in Rs per lot (lot size from today's F&O master).
Train Jan 2024 - Jun 2025, test Jul 2025 - today. Output: data/swingopt_research.txt / .xlsx (alerts only).
"""
from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd

from raking import config
from run_short_research import Panel, START, SPLIT, daily
from run_pullback_research import extras

OUT = config.DATA_DIR / "swingopt_research.xlsx"
SL_ATR, TP_ATR, LIMIT = 3.0, 2.0, 0.98


def ncdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def call(s: float, k: float, t: float, v: float) -> float:
    """Black-Scholes call value (rate 6.5%), t in years."""
    if t <= 1e-6:
        return max(s - k, 0.0)
    r, sq = 0.065, v * math.sqrt(t)
    d1 = (math.log(s / k) + (r + v * v / 2) * t) / sq
    return s * ncdf(d1) - k * math.exp(-r * t) * ncdf(d1 - sq)


def monthly_expiry(y: int, m: int) -> date:
    wd = 1 if date(y, m, 1) >= date(2025, 9, 1) else 3       # Tuesday from Sep 2025, Thursday before
    d = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    while d.weekday() != wd:
        d -= timedelta(days=1)
    return d


def pick_expiry(d: date) -> date:
    e = monthly_expiry(d.year, d.month)
    if np.busday_count(d, e) < 15:
        n = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        e = monthly_expiry(n.year, n.month)
    return e


def step_strike(s: float) -> float:
    st = 2.5 if s < 250 else 5 if s < 500 else 10 if s < 1000 else 20 if s < 2500 else 50 if s < 5000 else 100
    return st


def trade(p, j, i, mode: str, hold: int, lot: int):
    """Return (entry_date, days, ret_on_money, rs_per_lot) or None."""
    O, H, L, C, A, V = (p.a[k][:, j] for k in ("O", "H", "L", "C", "atr", "vol"))
    n, e = len(p.dates), i + 1
    if e >= n or np.isnan(O[e]) or np.isnan(C[i]) or np.isnan(A[i]) or A[i] <= 0:
        return None
    lim, atr = C[i] * LIMIT, A[i]
    if L[e] > lim:
        return None
    px = min(O[e], lim)
    sl, tp = lim - SL_ATR * atr, lim + TP_ATR * atr
    last = min(e + hold, n - 1)
    xs, k = None, e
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
    if np.isnan(xs):
        return None
    if mode == "stock":
        r = xs / px * (1 - 0.0015) ** 2 - 1
        return p.dates[e], k - e + 1, r, r * px * lot
    d0, d1 = (date.fromisoformat(p.dates[x]) for x in (e, k))
    exp = pick_expiry(d0)
    v = V[i] if not np.isnan(V[i]) else 0.3
    st = step_strike(px)
    kk = round((px * (0.95 if mode == "itm" else 1.0)) / st) * st
    t0 = max(np.busday_count(d0, exp), 0) / 252
    t1 = max(np.busday_count(d1, exp), 0) / 252
    b, sell = call(px, kk, t0, v), call(xs, kk, t1, v)
    if b < 1:
        return None
    buy, sell = b * 1.01, sell * 0.99                          # 2% round-trip bid-ask
    cost = 60 + 0.00125 * sell * lot + 0.0005 * (buy + sell) * lot
    rs = (sell - buy) * lot - cost
    return p.dates[e], k - e + 1, rs / (buy * lot), rs


def run(p, sig, lots, mode, hold):
    S, rows = sig.values, []
    t0 = p.dates.index(next(d for d in p.dates if d >= START))
    busy = np.full(S.shape[1], -1)
    for i in range(t0, len(p.dates) - 1):
        for j in np.flatnonzero(S[i]):
            if busy[j] >= i:
                continue
            t = trade(p, j, i, mode, hold, lots[j])
            if t:
                busy[j] = i + t[1]
                rows.append(t)
    return rows


def stats(rows, weeks):
    if len(rows) < 20:
        return {"Trades": len(rows)}
    d = pd.DataFrame(rows, columns=["date", "days", "ret", "rs"])
    w, l = d.ret[d.ret > 0], d.ret[d.ret <= 0]
    out = {"Trades": len(d), "Trades/week": round(len(d) / weeks, 1), "Win %": round(len(w) / len(d) * 100, 1),
           "Avg % on money": round(d.ret.mean() * 100, 2), "Profit factor": round(w.sum() / -l.sum(), 2) if len(l) else np.nan,
           "Avg Rs/lot": int(d.rs.mean()), "Total Rs/lot": int(d.rs.sum()), "Worst %": round(d.ret.min() * 100, 1)}
    for lab, m in (("Train", d.date < SPLIT), ("Test", d.date >= SPLIT), ("2024", d.date.str[:4] == "2024"),
                   ("2025", d.date.str[:4] == "2025"), ("2026", d.date.str[:4] == "2026")):
        out[f"{lab} Rs/lot"] = int(d.rs[m].sum()) if m.any() else 0
        out[f"{lab} PF"] = round(d.ret[m & (d.ret > 0)].sum() / -d.ret[m & (d.ret <= 0)].sum(), 2) if (m & (d.ret <= 0)).any() else np.nan
    return out


def main() -> None:
    from raking.upstox import Upstox, UpstoxError
    from run_swing_research import equities
    api = Upstox()
    api.min_gap = 0.2
    end = date.today() - timedelta(days=1)
    fno = api.fno_stock_futures(date.today())
    lot_of = dict(zip(fno["underlying_symbol"], fno["lot_size"]))
    nf = daily(api, config.INDICES["NIFTY"]["spot_key"], end)["close"]
    idx = nf.index
    frames = {}
    for sym, key in equities(api):
        try:
            d = daily(api, key, end)
        except UpstoxError:
            continue
        if len(d) > 220 and (d["close"] * d["volume"]).tail(260).mean() >= 1e8:
            frames[sym] = d
    p = Panel(frames, idx)
    extras(p)
    vol = np.log(p.C / p.C.shift()).rolling(20).std() * math.sqrt(252) * 1.15
    p.a["vol"] = vol.clip(lower=0.20).values
    nifty_up = (nf > nf.rolling(50).mean()).reindex(idx).fillna(False).values[:, None]
    is_fno = np.array([c in lot_of for c in p.C.columns])[None, :]
    lots = np.array([int(lot_of.get(c, 1)) for c in p.C.columns])
    base = p.liq25 & (p.C > p.sma200) & p.F["F1"] & nifty_up & is_fno
    weeks = sum(1 for d in p.dates if d >= START) / 5
    print(f"Stocks loaded: {len(frames)}, of them F&O: {int(is_fno.sum())}. {weeks:.0f} weeks. "
          f"Train {START} - {SPLIT}, test after. Option prices modelled (Black-Scholes), see the header.")
    res = []
    for thr in (3, 5):
        sig = (base & (p.rsi < thr)).fillna(False)
        for mode, hold, name in (("stock", 10, "Stock (live swing rule)"), ("atm", 10, "ATM call, 10 days"),
                                 ("itm", 10, "ITM call (5% ITM), 10 days"), ("atm", 5, "ATM call, exit by day 5"),
                                 ("itm", 5, "ITM call, exit by day 5")):
            res.append({"RSI2 <": thr, "Trade": name, **stats(run(p, sig, lots, mode, hold), weeks)})
    df = pd.DataFrame(res)
    df.to_excel(OUT, index=False)
    pd.set_option("display.width", 320)
    pd.set_option("display.max_columns", 40)
    print(df.to_string(index=False))


if __name__ == "__main__":
    main()
