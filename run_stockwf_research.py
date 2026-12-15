"""Stock option BUYING - walk-forward check of the improved rule with REAL option prices (Oct 2024 - today). Research only.

Rule: live stock opening-range signal -> option 2 strikes in-the-money -> stop / 3R target on the stock, else sold at the
close of the next day. Real option candles (Upstox expired options). Harsh costs = 1% slippage per side + charges.
Base = relative strength >= 1.0%, prev day / vs 50-day / Nifty-range filters on (as live), SL 0.3-1.5%.
Then a grid of ~1,500 filter settings (SL minimum, puts only, relative strength, volatility cap, days to expiry,
gap in the trade's favour, entry cut-off). Settings are CHOSEN on the early period and judged on the later one:
  split 1: choose Nov 2024 - Jun 2025, test Jul 2025 - today
  split 2: choose Nov 2024 - Dec 2025, test 2026
Also: rank correlation between choose / test profit over all settings (is there anything to find?), profit without the
top-3 stocks and with one trade per stock per week (concentration), stock-level caps.
Saves data/stockwf_research.csv.gz (every priced trade). Output: data/stockwf_research.txt
Run on GitHub: Actions -> "Raking the Trader - backtest" -> years = stockwf
"""
from __future__ import annotations

from datetime import date, timedelta
from itertools import product

import numpy as np
import pandas as pd

import run_backtest_2024 as B
import run_sigfeat_research as SF
import run_stockopt_research as SO
import run_stockfinal_research as F
from raking import config
from run_stkfilter_research import StockLegs

pd.set_option("display.width", 250)
OUT = config.DATA_DIR / "stockwf_research.csv.gz"
FEATS = ["sl_pct", "rs_nifty", "prev_day", "vs50", "rv20", "nifty_or", "gap", "dte", "weekday", "time"]


def collect() -> pd.DataFrame:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.12
    B.START = SF.START
    B.CACHE = config.CACHE_DIR / "bt2022"
    end = date.today() - timedelta(days=1)
    n = B.prep(B.load(api, config.INDICES["NIFTY"]["spot_key"], "spot_NIFTY", end), has_vol=False)
    nctx = SF.nifty_ctx(n)
    legs, C, wl, rows = StockLegs(api), config.STOCKS, set(config.STOCKS["whitelist"]), []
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
        f3 = feat[(feat.rr == 3.0) & (feat.time <= "10:00") & (feat.day >= exps[0]) & (feat.sl_pct >= 0.3) & (feat.sl_pct <= 1.5)
                  & (feat.rs_nifty >= 1.0) & ~(feat.prev_day > C["max_prev_day_pct"]) & ~(feat.vs50 > C["max_vs50_pct"])
                  & (feat.nifty_or != -1)]
        days = sorted(df["day"].unique())
        df_days = {d: list(zip(g["hm"], g["high"], g["low"], g["close"], g["open"])) for d, g in df.groupby("day")}
        cfg = {**B.BASE, "rr": 3.0, "htf": False, "last_entry": "11:30", "nifty_filter": False, "stock_sl": (0.3, 1.5)}
        sigs = {(t["day"], t["side"], t["time"]): t for t in B.signals(df, sym, "Stock", cfg, None)}
        for f in f3.itertuples():
            t = sigs.get((f.day, f.side, f.time))
            if t is None:
                continue
            ex = F.stock_exit(df_days, days, t, 1, 3.0, False)
            if ex is None:
                continue
            ed, eh, why = ex
            later = [e for e in exps if e > ed and np.busday_count(t["day"], e) >= 3]
            if not later:
                continue
            e = min(later)
            ks = {k: v for k, v in legs.contracts(ukey, e).items() if k[1] == t["side"]}
            if not ks:
                continue
            key = ks[(F.pick_strike(ks, t["side"], t["entry"], 2), t["side"])]
            b, x = legs.price(key, e, t["day"], t["time"]), legs.price(key, e, ed, eh)
            if b is None or x is None:
                continue
            row = {"sym": sym, "day": str(t["day"]), "side": t["side"], "why": why, **{k: getattr(f, k) for k in FEATS}}
            for sc, sl in F.SL_.items():
                buy, sell = b * (1 + sl), x * (1 - sl)
                row[sc] = (sell - buy) * lot - SO.opt_charges(buy, sell, lot, t["day"])
            rows.append(row)
        print(f"  {sym}: {sum(x['sym'] == sym for x in rows)} rows")
    return pd.DataFrame(rows)


def pf(v):
    return v[v > 0].sum() / max(-v[v <= 0].sum(), 1)


def summ(g, label):
    if g.empty:
        return f"{label:58s} none"
    yr = g.groupby(g.day.dt.year).harsh.sum().round(-2).astype(int).to_dict()
    return (f"{label:58s} n{len(g):4d} win {(g.harsh > 0).mean() * 100:3.0f}% PF {pf(g.harsh):4.2f} harsh {g.harsh.sum():+9,.0f} "
            f"avg {g.harsh.mean():+6,.0f} | {yr}")


def mask(T, c):
    sl, side, rs, rv, dte, gap, cut = c
    m = (T.sl_pct >= sl) & (T.rs_nifty >= rs) & (T.rv20 <= rv) & (T.dte >= dte[0]) & (T.dte <= dte[1]) & (T.time <= cut)
    if side != "both":
        m &= T.side == side
    if gap:
        m &= T.gap >= 0
    return m


def name(c):
    sl, side, rs, rv, dte, gap, cut = c
    return f"SL>={sl} {side} RS>={rs} rv<={rv} dte {dte[0]}-{dte[1]} gap{'+' if gap else '*'} by {cut}"


def main() -> None:
    print(__doc__)
    T = collect()
    T.to_csv(OUT, index=False, compression="gzip")
    T["day"] = pd.to_datetime(T.day)
    print(f"\n{len(T)} priced trades, {T.day.min().date()} to {T.day.max().date()}\n")
    grid = list(product((0.5, 0.7, 0.9, 1.0), ("both", "PE"), (1.0, 1.5, 2.0), (0.36, 0.45, 0.55, 9.0),
                        ((3, 99), (10, 99), (10, 20), (12, 16)), (False, True), ("09:45", "10:00")))
    LIVE = (0.5, "both", 1.5, 0.55, (3, 99), False, "10:00")
    print(summ(T[mask(T, LIVE)], "CURRENT live filters (reference)"))
    for sp, (cut_day, lab) in enumerate(((pd.Timestamp("2025-06-30"), "split 1: choose to Jun 2025, test Jul 2025 on"),
                                         (pd.Timestamp("2025-12-31"), "split 2: choose to Dec 2025, test 2026"))):
        tr, te = T[T.day <= cut_day], T[T.day > cut_day]
        rows = []
        for c in grid:
            a, b = tr[mask(tr, c)], te[mask(te, c)]
            if len(a) < 40 or len(b) < 15:
                continue
            rows.append((c, len(a), a.harsh.sum(), pf(a.harsh), len(b), b.harsh.sum(), pf(b.harsh)))
        R = pd.DataFrame(rows, columns=["c", "n_tr", "tr", "pf_tr", "n_te", "te", "pf_te"])
        print(f"\n=== {lab}: {len(R)} settings with enough trades")
        print(f"rank correlation choose-vs-test profit over all settings: {R.tr.rank().corr(R.te.rank()):+.2f} "
              f"(0 = nothing carries over, +1 = perfect)")
        best = R.sort_values("tr", ascending=False).head(10)
        print("Top 10 by CHOOSE-period profit and how they did on the TEST period:")
        for r in best.itertuples():
            print(f"  {name(r.c):62s} choose n{r.n_tr:4d} PF{r.pf_tr:4.2f} {r.tr:+9,.0f} | TEST n{r.n_te:4d} PF{r.pf_te:4.2f} {r.te:+9,.0f}")
        base = R[R.c == LIVE]
        if len(base):
            b = base.iloc[0]
            print(f"  {'CURRENT live filters':62s} choose n{b.n_tr:4d} PF{b.pf_tr:4.2f} {b.tr:+9,.0f} | TEST n{b.n_te:4d} PF{b.pf_te:4.2f} {b.te:+9,.0f}")
        print(f"  share of ALL settings that made money on TEST: {(R.te > 0).mean() * 100:.0f}% | of the top-10 chosen: {(best.te > 0).mean() * 100:.0f}%")
        pick = R.sort_values("tr", ascending=False).iloc[0].c
        print("  Chosen rule (best choose-period profit):", name(pick))
    # simple, robust candidates over the whole period + concentration
    print("\n=== Simple candidates over the whole period (harsh):")
    cands = {"current live": LIVE, "SL>=0.9": (0.9, "both", 1.5, 0.55, (3, 99), False, "10:00"),
             "SL>=0.7": (0.7, "both", 1.5, 0.55, (3, 99), False, "10:00"),
             "puts only": (0.5, "PE", 1.5, 0.55, (3, 99), False, "10:00"),
             "SL>=0.7 + puts": (0.7, "PE", 1.5, 0.55, (3, 99), False, "10:00"),
             "SL>=0.7 + vol<=0.36": (0.7, "both", 1.5, 0.36, (3, 99), False, "10:00"),
             "SL>=0.7 + dte>=10": (0.7, "both", 1.5, 0.55, (10, 99), False, "10:00"),
             "SL>=0.7 + gap in favour": (0.7, "both", 1.5, 0.55, (3, 99), True, "10:00"),
             "SL>=0.7, RS>=2": (0.7, "both", 2.0, 0.55, (3, 99), False, "10:00")}
    for k, c in cands.items():
        g = T[mask(T, c)]
        s = g.groupby("sym").harsh.sum().sort_values(ascending=False)
        wk = g.assign(w=g.day.dt.strftime("%G-%V")).drop_duplicates(["sym", "w"])
        cum = g.sort_values("day").harsh.cumsum()
        print(summ(g, k))
        print(f"{'':58s}   w/o top-3 stocks {s.iloc[3:].sum():+9,.0f} | 1 trade/stock/week {wk.harsh.sum():+9,.0f} (n{len(wk)}) | "
              f"max drawdown {int((cum - cum.cummax()).min()):+,} | losing stocks {(s < 0).sum()}/{len(s)}")


if __name__ == "__main__":
    main()
