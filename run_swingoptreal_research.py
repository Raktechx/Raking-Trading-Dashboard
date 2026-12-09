"""Swing -> bought CALL options, re-checked with REAL option prices (Upstox Plus expired options).

Signals: the live swing rule on F&O stocks only (Nifty above its 50-day average, stock liquid, above its
200-day average, 6-month return in the top 30%, RSI(2) < 3; buy limit 2% below the close next day;
stock SL 6 ATR, target 2 ATR, last day 10). Each fill is also traded as a bought call.
Option prices: the real option's daily close (15:25 bar) on the entry and exit day gives that day's
implied volatility; the premium at the stock's fill / exit price is then worked out with that real IV
(the stock fills and exits intraday, the 5-minute stock path is not known). A time exit uses the real close.
Variants: strike ATM / 5% ITM / 10% ITM; expiry with >= 15 or >= 25 trading days left; option sold by
day 3, 5 or 10 (or earlier at the stock's SL/TP); all signals or only 'quiet' stocks (20-day vol below its
1-year median). LIVE alert = ATM, >= 15 days, day 5, all.
Costs: 1% slippage per side + charges. Periods: A = Oct 2024 - Dec 2025, B = 2026.
Output: data/swingoptreal_research.txt.  Run on GitHub: Actions -> backtest -> years = swingoptreal
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from itertools import product

import numpy as np
import pandas as pd

import run_short_research as rsr
import run_stockopt_research as SO
from raking import config
from run_stkfilter_research import StockLegs

pd.set_option("display.width", 250)
START = date(2024, 10, 1)
SLIP = 0.01
MNY = {"ATM": 0.0, "ITM5": 0.05, "ITM10": 0.10}


def _call(S, K, T, v):
    if T <= 0 or v <= 0:
        return max(S - K, 0.0)
    d1 = (math.log(S / K) + v * v * T / 2) / (v * math.sqrt(T))
    nd = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))   # noqa: E731
    return S * nd(d1) - K * nd(d1 - v * math.sqrt(T))


def iv_of(prem, S, K, T):
    if prem <= max(S - K, 0) + 0.01:
        return 0.05
    lo, hi = 0.01, 3.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _call(S, K, T, mid) < prem else (lo, mid)
    return (lo + hi) / 2


def stock_trade(p, j, i):
    """Live swing exits on the stock: (entry_idx, exit_idx, fill, exit_price, why) or None."""
    O, H, L, C, A = (p.a[k][:, j] for k in ("O", "H", "L", "C", "atr"))
    n, e = len(p.dates), i + 1
    if e >= n or np.isnan(O[e]) or np.isnan(C[i]) or np.isnan(A[i]) or A[i] <= 0:
        return None
    lim, atr = C[i] * 0.98, A[i]
    if L[e] > lim:
        return None
    px = min(O[e], lim)
    sl, tp = lim - 6.0 * atr, lim + 2.0 * atr
    path = []
    for k in range(e, min(e + 10, n - 1) + 1):
        if np.isnan(C[k]):
            continue
        xs = None
        if k > e and O[k] <= sl:
            xs = O[k]
        elif L[k] <= sl:
            xs = sl
        elif k > e and O[k] >= tp:
            xs = O[k]
        elif k > e and H[k] >= tp:
            xs = tp
        path.append((k, xs))
        if xs is not None:
            break
    return e, px, path


def main() -> None:
    from raking.upstox import Upstox, UpstoxError
    from run_pullback_research import extras
    api = Upstox()
    api.min_gap = 0.12
    print(__doc__)
    rsr.FROM = "2023-06-01"
    end = date.today() - timedelta(days=1)
    fno = api.fno_stock_futures(date.today())
    info = {r["underlying_symbol"]: (r["underlying_key"], int(r["lot_size"])) for r in fno.to_dict("records")}
    nf = rsr.daily(api, config.INDICES["NIFTY"]["spot_key"], end)["close"]
    frames = {}
    for sym, (ukey, _) in info.items():
        try:
            d = rsr.daily(api, ukey, end)
        except UpstoxError:
            continue
        if len(d) > 220:
            frames[sym] = d
    p = rsr.Panel(frames, nf.index)
    extras(p)
    rv_df = np.log(p.C / p.C.shift()).rolling(20).std() * math.sqrt(252)
    quiet = (rv_df < rv_df.rolling(250, min_periods=120).median()).values
    nifty_up = (nf > nf.rolling(50).mean()).reindex(nf.index).fillna(False).values[:, None]
    S = (p.liq25 & (p.C > p.sma200) & p.F["F1"] & nifty_up & (p.rsi < 3)).fillna(False).values
    cols = list(p.C.columns)
    t0 = next(i for i, d in enumerate(p.dates) if d >= str(START))
    legs = StockLegs(api)
    busy, rows = np.full(S.shape[1], -1), []
    Cl = p.a["C"]
    for i in range(t0, len(p.dates) - 1):
        for j in np.flatnonzero(S[i]):
            if busy[j] >= i:
                continue
            t = stock_trade(p, j, i)
            if not t:
                continue
            e, px, path = t
            busy[j] = path[-1][0]
            sym = cols[j]
            ukey, lot = info[sym]
            d0 = date.fromisoformat(p.dates[e])
            exps = legs.expiries(ukey)
            for (mname, mny), mind in product(MNY.items(), (15, 25)):
                later = [x for x in exps if np.busday_count(d0, x) >= mind]
                if not later:
                    continue
                ex = min(later)
                ks = {k[0]: v for k, v in legs.contracts(ukey, ex).items() if k[1] == "CE"}
                if not ks:
                    continue
                K = min(ks, key=lambda k: abs(k - px * (1 - mny)))
                key = ks[K]
                c0 = legs.price(key, ex, d0, "15:25")
                if c0 is None:
                    continue
                T0 = np.busday_count(d0, ex) / 252
                buy = _call(px, K, T0, iv_of(c0, Cl[e, j], K, T0)) * (1 + SLIP)
                if buy < 1:
                    continue
                for hold in (3, 5, 10):
                    xk, xs = None, None
                    for k, s_ in path:
                        if s_ is not None:
                            xk, xs = k, s_
                            break
                        if k - e >= hold:
                            xk = k
                            break
                    if xk is None:
                        xk = path[-1][0]
                    d1 = date.fromisoformat(p.dates[xk])
                    c1 = legs.price(key, ex, d1, "15:25")
                    if c1 is None:
                        continue
                    T1 = max(np.busday_count(d1, ex), 0) / 252
                    sell = (c1 if xs is None else _call(xs, K, T1, iv_of(c1, Cl[xk, j], K, T1))) * (1 - SLIP)
                    rs = (sell - buy) * lot - SO.opt_charges(buy, sell, lot, d1)
                    rows.append({"sym": sym, "day": d0, "per": "A" if d0.year <= 2025 else "B", "mny": mname,
                                 "min": mind, "hold": hold, "quiet": bool(quiet[i, j]), "rs": rs,
                                 "cap": buy * lot})
            s_exit = next((s_ for _, s_ in path if s_ is not None), Cl[path[-1][0], j])
            rows.append({"sym": sym, "day": d0, "per": "A" if d0.year <= 2025 else "B", "mny": "shares",
                         "min": 0, "hold": 10, "quiet": bool(quiet[i, j]),
                         "rs": (s_exit * 0.9985 - px * 1.0015) * lot, "cap": px * lot})
    T = pd.DataFrame(rows)
    print(f"\n{T[T.mny == 'shares'].shape[0]} swing fills on F&O stocks priced, {T.day.min()} to {T.day.max()} "
          f"(missing option candles: {legs.miss})\n")
    out = []
    for (m, mn, h), g in T.groupby(["mny", "min", "hold"]):
        for q in ("all", "quiet"):
            x = g if q == "all" else g[g.quiet]
            if x.empty:
                continue
            win, loss = x.rs[x.rs > 0].sum(), -x.rs[x.rs < 0].sum()
            out.append({"bought": m, "min days": mn, "exit day": h, "stocks": q, "trades": len(x),
                        "win %": round((x.rs > 0).mean() * 100), "PF": round(win / loss, 2) if loss else np.nan,
                        "A Rs": round(x[x.per == "A"].rs.sum()), "B Rs": round(x[x.per == "B"].rs.sum()),
                        "total Rs": round(x.rs.sum()), "worst Rs": round(x.rs.min()),
                        "avg capital": round(x.cap.mean()),
                        "live": "<= LIVE" if (m, mn, h, q) == ("ATM", 15, 5, "all") else ""})
    R = pd.DataFrame(out).sort_values("total Rs", ascending=False)
    print(R.to_string(index=False))


if __name__ == "__main__":
    main()
