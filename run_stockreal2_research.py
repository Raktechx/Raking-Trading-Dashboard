"""Stock option BUYING with REAL option prices: which way of buying makes money? Oct 2024 - today.

Signals: the live stock opening-range rule on the 50-stock list (EMA20/50, VWAP, volume, SL previous candle, entries
to 10:00) with the strong live filters (stronger than Nifty 1.5%+, prev day <= 2.7%, vs 50-day <= 10%, 20-day vol <= 55%,
Nifty range not against) and a stop 0.5-1.5% away (the SL band the earlier test showed was too tight at 0.9%).
Tested: hold 0 / 1 / 2 days, target 3R / 6R, ATM / 1 strike ITM / 2 strikes ITM, CE vs PE. Priced with the real
option candles (Upstox Plus expired options): entry at the signal, exit at the stock's SL / target / close.
Costs: 0.5% (fair) and 1.0% (harsh) slippage per side + charges. Train = 2024, test = 2025-26.
Output: data/stockreal2_research.txt / .xlsx. Research only, no orders, no token printed.
Run on GitHub: Actions -> "Raking the Trader - backtest" -> years = stockreal2
"""
from __future__ import annotations

from datetime import date, timedelta
from itertools import product

import numpy as np
import pandas as pd

import run_backtest_2024 as B
import run_sigfeat_research as SF
import run_stockopt_research as SO
from raking import config
from run_stkfilter_research import StockLegs

pd.set_option("display.width", 250)
OUT = config.DATA_DIR / "stockreal2_research.xlsx"
TRAIN_END = date(2024, 12, 31)


def stock_exit(df_days, days, t, hold, rr):
    """Walk the stock bars: (exit_day, exit_hm, why) for stop / target / close of day +hold."""
    up = t["side"] == "CE"
    k0 = days.index(t["day"])
    if k0 + hold >= len(days):
        return None
    last = days[k0 + hold]
    risk = abs(t["entry"] - t["sl"])
    tg = t["entry"] + rr * risk if up else t["entry"] - rr * risk
    for d in days[k0:k0 + hold + 1]:
        for n_, (hm, hi, lo, cl, op) in enumerate(df_days[d]):
            if d == t["day"] and hm <= t["time"]:
                continue
            if n_ == 0 and d != t["day"] and ((op <= t["sl"]) if up else (op >= t["sl"])):
                return d, hm, "SLgap"
            if (lo <= t["sl"]) if up else (hi >= t["sl"]):
                return d, hm, "SL"
            if (hi >= tg) if up else (lo <= tg):
                return d, hm, "TP"
            if d == last and hm >= "15:15":
                return d, hm, "TIME"
    hm = df_days[last][-1][0]
    return last, hm, "TIME"


def pick_strike(ks, side, spot, n_itm):
    strikes = sorted({k[0] for k in ks})
    i = min(range(len(strikes)), key=lambda x: abs(strikes[x] - spot))
    j = i - n_itm if side == "CE" else i + n_itm
    return strikes[max(0, min(len(strikes) - 1, j))]


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.12
    B.START = SF.START
    B.CACHE = config.CACHE_DIR / "bt2022"
    print(__doc__)
    end = date.today() - timedelta(days=1)
    n = B.prep(B.load(api, config.INDICES["NIFTY"]["spot_key"], "spot_NIFTY", end), has_vol=False)
    nctx = SF.nifty_ctx(n)
    legs, C = StockLegs(api), config.STOCKS
    wl, rows = set(config.STOCKS["whitelist"]), []
    for r in api.fno_stock_futures(date.today()).to_dict("records"):
        sym, ukey, lot = r["underlying_symbol"], r["underlying_key"], int(r["lot_size"])
        if sym not in wl:
            continue
        exps = legs.expiries(ukey)
        if not exps:
            continue
        try:
            df = B.prep(B.load(api, ukey, f"eq_{sym}", end), has_vol=True)
        except Exception as e:
            print("skip", sym, type(e).__name__)
            continue
        feat = pd.DataFrame(SF.stock_rows(df, sym, lot, nctx))
        if feat.empty:
            continue
        feat = feat[(feat.rr == 3.0) & (feat.time <= "10:00") & (feat.day >= exps[0])]
        ok = ((feat.rs_nifty >= C["min_rel_strength"]) & ~(feat.prev_day > C["max_prev_day_pct"])
              & ~(feat.vs50 > C["max_vs50_pct"]) & ~(feat.rv20 > C["max_rv20"]) & (feat.nifty_or != -1)
              & (feat.sl_pct >= 0.5) & (feat.sl_pct <= 1.5))
        fmap = {(f.day, f.side, f.time): f for f in feat[ok].itertuples()}
        days = sorted(df["day"].unique())
        df_days = {d: list(zip(g["hm"], g["high"], g["low"], g["close"], g["open"])) for d, g in df.groupby("day")}
        cfg = {**B.BASE, "rr": 3.0, "htf": False, "last_entry": "11:30", "nifty_filter": False, "stock_sl": (0.3, 1.5)}
        for t in B.signals(df, sym, "Stock", cfg, None):
            if (t["day"], t["side"], t["time"]) not in fmap:
                continue
            for hold, rr in product((0, 1, 2), (3.0, 6.0)):
                ex = stock_exit(df_days, days, t, hold, rr)
                if ex is None:
                    continue
                ed, eh, why = ex
                later = [e for e in exps if e > ed and np.busday_count(t["day"], e) >= 3]
                e = min(later) if later else None
                if e is None:
                    continue
                ks = {k: v for k, v in legs.contracts(ukey, e).items() if k[1] == t["side"]}
                if not ks:
                    continue
                for nm, n_itm in (("ATM", 0), ("ITM1", 1), ("ITM2", 2)):
                    key = ks[(pick_strike(ks, t["side"], t["entry"], n_itm), t["side"])]
                    b, x = legs.price(key, e, t["day"], t["time"]), legs.price(key, e, ed, eh)
                    if b is None or x is None:
                        continue
                    row = {"sym": sym, "day": t["day"], "year": t["day"].year, "side": t["side"], "hold": hold,
                           "rr": rr, "strike": nm, "why": why}
                    for sc, sl in (("fair", 0.005), ("harsh", 0.01)):
                        buy, sell = b * (1 + sl), x * (1 - sl)
                        row[sc] = (sell - buy) * lot - SO.opt_charges(buy, sell, lot, t["day"])
                    rows.append(row)
        print(f"  {sym}: {sum(x['sym'] == sym for x in rows)} rows")
    T = pd.DataFrame(rows)
    T.to_excel(OUT, index=False)
    print(f"\n{len(T)} priced rows, {T.day.min()} to {T.day.max()}, missing candles: {legs.miss}\n")

    def line(g, label):
        pf = g.fair[g.fair > 0].sum() / max(-g.fair[g.fair <= 0].sum(), 1)
        yr = g.groupby("year").fair.sum().round(-2).astype(int).to_dict()
        return (f"{label:34s} n{len(g):4d} win {(g.fair > 0).mean() * 100:3.0f}% PF {pf:4.2f} fair {g.fair.sum():+9,.0f} "
                f"harsh {g.harsh.sum():+9,.0f} | 2024 {g[g.day <= TRAIN_END].fair.sum():+8,.0f} "
                f"2025-26 {g[g.day > TRAIN_END].fair.sum():+8,.0f} | {yr}")

    res = []
    for (hold, rr, st), g in T.groupby(["hold", "rr", "strike"]):
        res.append((min(g[g.day <= TRAIN_END].harsh.sum(), g[g.day > TRAIN_END].harsh.sum()), line(g, f"hold {hold}d {rr:g}R {st}")))
    print("All variants, best first (sorted by the worse half under HARSH costs):")
    for _, s in sorted(res, reverse=True):
        print(s)
    best = max(T.groupby(["hold", "rr", "strike"]), key=lambda kv: min(kv[1][kv[1].day <= TRAIN_END].harsh.sum(), kv[1][kv[1].day > TRAIN_END].harsh.sum()))
    g = best[1]
    print("\nBest variant split:", best[0])
    for k in ("side", "why"):
        for v, h in g.groupby(k):
            print(line(h, f"  {k} = {v}"))


if __name__ == "__main__":
    main()
