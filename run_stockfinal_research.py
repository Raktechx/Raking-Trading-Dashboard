"""Stock option BUYING, improved rule: accuracy + profit analysis, 2022 - today. Research only, no orders.

Improved rule under test: live stock signal (all live filters) -> buy a call/put 2 strikes in-the-money -> hold until the
close of the next day (or the stock's stop / 3R target) instead of the same-day 15:15 exit.

A. REAL option prices (Upstox expired options, Oct 2024 - today): hold 1/2 days x target 2/3/4R x breakeven stop on/off,
   ITM2 strike. Then: which live filters are worth keeping, feature slices (side, weekday, entry time, relative strength,
   volume, gap ...), symbol concentration, months.
B. 2022 - today with the Black-Scholes MODEL (real prices do not exist before Oct 2024): old rule (ATM, same day) vs the
   improved rule, year by year, and the same two rules on Oct 2024 - today to show how far the model is from real prices.
Costs: fair 0.5% / harsh 1.0% slippage per side + charges. Output: data/stockfinal_research.txt
Run on GitHub: Actions -> "Raking the Trader - backtest" -> years = stockfinal
"""
from __future__ import annotations

from datetime import date, timedelta
from itertools import product

import numpy as np
import pandas as pd

import run_backtest_2024 as B
import run_optbuy_research as OB
import run_sigfeat_research as SF
import run_stockopt_research as SO
import run_wideuni_research as W
from raking import config
from raking.research import passes_optional_upper_bound
from run_stkfilter_research import StockLegs

pd.set_option("display.width", 250)
TRAIN_END = date(2024, 12, 31)
SL_ = {"fair": 0.005, "harsh": 0.01}
FEATS = ["sl_pct", "rs_nifty", "prev_day", "vs50", "rv20", "nifty_or", "gap", "relvol", "or_width_atr", "bar_vol",
         "vwap_dist", "stock_from_open", "nifty_trend", "ret5", "vs20", "dte", "weekday", "time", "result"]


def stock_exit(df_days, days, t, hold, rr, be=False):
    """(exit_day, exit_hm, why). be = after the stock moved +1R the stop moves to the entry price."""
    up = t["side"] == "CE"
    k0 = days.index(t["day"])
    if k0 + hold >= len(days):
        return None
    last = days[k0 + hold]
    risk = abs(t["entry"] - t["sl"])
    tg = t["entry"] + rr * risk if up else t["entry"] - rr * risk
    one = t["entry"] + risk if up else t["entry"] - risk
    sl, moved = t["sl"], False
    for d in days[k0:k0 + hold + 1]:
        for n_, (hm, hi, lo, cl, op) in enumerate(df_days[d]):
            if d == t["day"] and hm <= t["time"]:
                continue
            if n_ == 0 and d != t["day"] and ((op <= sl) if up else (op >= sl)):
                return d, hm, "SLgap"
            if (lo <= sl) if up else (hi >= sl):
                return d, hm, "BE" if moved else "SL"
            if (hi >= tg) if up else (lo <= tg):
                return d, hm, "TP"
            if be and not moved and ((hi >= one) if up else (lo <= one)):
                moved, sl = True, t["entry"]
            if d == last and hm >= "15:15":
                return d, hm, "TIME"
    return last, df_days[last][-1][0], "TIME"


def pick_strike(ks, side, spot, n_itm):
    strikes = sorted({k[0] for k in ks})
    i = min(range(len(strikes)), key=lambda x: abs(strikes[x] - spot))
    j = i - n_itm if side == "CE" else i + n_itm
    return strikes[max(0, min(len(strikes) - 1, j))]


def hours_left(hm):
    return (15.5 - int(hm[:2]) - int(hm[3:]) / 60) / 6.25


def model_pnl(t, ed, eh, ex_px, lot, rv, n_itm, sc_slip, exp_days):
    """Black-Scholes pnl (fair / harsh) of the option bought at the signal and sold at (ed, eh)."""
    up = t["side"] == "CE"
    exp = SO.expiry_for(t["day"])
    if exp <= ed:
        exp = OB.next_month_expiry(exp)
    st = SO.step(t["entry"])
    k = round(t["entry"] / st) * st + (-n_itm * st if up else n_itm * st)
    if k <= 0:
        return None
    ta = (max(np.busday_count(t["day"], exp), 0) + hours_left(t["time"])) / 252
    tb = (max(np.busday_count(ed, exp), 0) + hours_left(eh)) / 252
    out = {}
    for sc, (m0, m1, sk) in {"fair": (1.15, 1.15, 1.0), "harsh": (1.20, 1.10, 1.5)}.items():
        b = SO.bs(t["entry"], k, ta, max(rv * m0, 0.2), up)
        x = SO.bs(ex_px, k, tb, max(rv * m1, 0.2), up)
        if b < 1:
            return None
        s = sc_slip * sk
        buy, sell = b * (1 + s), x * (1 - s)
        out[sc] = (sell - buy) * lot - SO.opt_charges(buy, sell, lot, t["day"])
    return out


def pf(v):
    return v[v > 0].sum() / max(-v[v <= 0].sum(), 1)


def line(g, label, col="harsh"):
    if g.empty:
        return f"{label:40s} none"
    yr = g.groupby("year")[col].sum().round(-2).astype(int).to_dict()
    return (f"{label:40s} n{len(g):5d} win {(g[col] > 0).mean() * 100:3.0f}% PF {pf(g[col]):4.2f} "
            f"fair {g.fair.sum():+10,.0f} harsh {g.harsh.sum():+10,.0f} avg/trade {g[col].mean():+6,.0f} | {yr}")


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
    legs, C, wl = StockLegs(api), config.STOCKS, set(config.STOCKS["whitelist"])
    real, model = [], []
    for r in api.fno_stock_futures(date.today()).to_dict("records"):
        sym, ukey, lot = r["underlying_symbol"], r["underlying_key"], int(r["lot_size"])
        if sym not in wl:
            continue
        exps = legs.expiries(ukey)
        try:
            df = B.prep(B.load(api, ukey, f"eq_{sym}", end), has_vol=True)
        except Exception as e:
            print("skip", sym, type(e).__name__)
            continue
        feat = pd.DataFrame(SF.stock_rows(df, sym, lot, nctx))
        if feat.empty:
            continue
        f3 = feat[(feat.rr == 3.0) & (feat.time <= "10:00")]
        days = sorted(df["day"].unique())
        df_days = {d: list(zip(g["hm"], g["high"], g["low"], g["close"], g["open"])) for d, g in df.groupby("day")}
        cfg = {**B.BASE, "rr": 3.0, "htf": False, "last_entry": "11:30", "nifty_filter": False, "stock_sl": (0.3, 1.5)}
        sigs = {(t["day"], t["side"], t["time"]): t for t in B.signals(df, sym, "Stock", cfg, None)}
        # ---- B: model, live filters, 2022 - today
        live = W.live(f3)
        for f in live.itertuples():
            t = sigs.get((f.day, f.side, f.time))
            if t is None:
                continue
            for nm, (n_itm, hold, rr, be) in {"OLD ATM same day 3R": (0, 0, 3.0, False), "NEW ITM2 hold1 3R": (2, 1, 3.0, False),
                                                 "NEW ITM2 hold1 3R +BE": (2, 1, 3.0, True), "ITM2 same day 3R": (2, 0, 3.0, False)}.items():
                ex = stock_exit(df_days, days, t, hold, rr, be)
                if ex is None:
                    continue
                ed, eh, why = ex
                bars = dict((hm, c) for hm, _, _, c, _ in df_days[ed])
                px = (t["sl"] if why in ("SL",) else t["entry"] if why == "BE" else None)
                if px is None:
                    risk = abs(t["entry"] - t["sl"])
                    px = (t["entry"] + (rr * risk if t["side"] == "CE" else -rr * risk)) if why == "TP" else bars.get(eh, t["entry"])
                if why == "SLgap":
                    px = next(o for hm, _, _, _, o in df_days[ed] if hm == eh)
                m = model_pnl(t, ed, eh, px, lot, max(f.rv20, 0.2), n_itm, OB.IN_SLIP["ATM"] if n_itm == 0 else OB.IN_SLIP["ITM3"], 0)
                if m:
                    model.append({"rule": nm, "sym": sym, "day": t["day"], "year": t["day"].year, "side": t["side"], **m})
        # ---- A: real prices, base = SL 0.5-1.5% only; live filters applied later
        if not exps:
            continue
        base = f3[(f3.day >= exps[0]) & (f3.sl_pct >= 0.5) & (f3.sl_pct <= 1.5)]
        for f in base.itertuples():
            t = sigs.get((f.day, f.side, f.time))
            if t is None:
                continue
            for hold, rr, be in product((1, 2), (2.0, 3.0, 4.0), (False, True)):
                ex = stock_exit(df_days, days, t, hold, rr, be)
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
                key = ks[(pick_strike(ks, t["side"], t["entry"], 2), t["side"])]
                b, x = legs.price(key, e, t["day"], t["time"]), legs.price(key, e, ed, eh)
                if b is None or x is None:
                    continue
                row = {"sym": sym, "day": t["day"], "year": t["day"].year, "side": t["side"], "hold": hold, "rr": rr, "be": be,
                       "why": why, **{k: getattr(f, k) for k in FEATS if hasattr(f, k) and k not in ("result",)}}
                for sc, sl in SL_.items():
                    buy, sell = b * (1 + sl), x * (1 - sl)
                    row[sc] = (sell - buy) * lot - SO.opt_charges(buy, sell, lot, t["day"])
                row["strong"] = bool((f.rs_nifty >= C["min_rel_strength"]) and not (f.prev_day > C["max_prev_day_pct"])
                                     and not (f.vs50 > C["max_vs50_pct"]) and passes_optional_upper_bound(f.rv20, C["max_rv20"]) and f.nifty_or != -1)
                real.append(row)
        print(f"  {sym}: real {sum(x['sym'] == sym for x in real)} | model {sum(x['sym'] == sym for x in model)}")
    R, M = pd.DataFrame(real), pd.DataFrame(model)
    R["day"] = pd.to_datetime(R.day).dt.date
    print(f"\nREAL-price rows {len(R)} (Oct 2024 - today, missing candles {legs.miss}); MODEL rows {len(M)}\n")

    # ================= B. 2022 - today, model
    print("B. MODEL (Black-Scholes), live filters, 2022 - today, 1 lot per signal, harsh costs:")
    for nm, g in M.groupby("rule"):
        print(line(g, nm))
    print("\n   same rules, Oct 2024 - today only (model) vs REAL prices of the same signals:")
    M2 = M[M.day >= date(2024, 10, 31)]
    for nm, g in M2.groupby("rule"):
        print(line(g, "model " + nm))
    # ================= A. real prices
    live_r = R[R.strong]
    print("\nA1. REAL prices, ITM2, live filters on - exit variants (worse of 2024 / 2025-26 first):")
    res = []
    for (hold, rr, be), g in live_r.groupby(["hold", "rr", "be"]):
        tr, te = g[g.day <= TRAIN_END].harsh.sum(), g[g.day > TRAIN_END].harsh.sum()
        res.append((min(tr, te), line(g, f"hold {hold}d {rr:g}R BE={be}")))
    for _, s in sorted(res, reverse=True):
        print(s)
    ok = [(g.harsh.sum(), k) for k, g in live_r.groupby(["hold", "rr", "be"]) if (g.groupby("year").harsh.sum() > 0).all()]
    bk = max(ok)[1] if ok else (1, 3.0, False)
    print("\nBest variant with every year positive:", bk)
    G = R[(R.hold == bk[0]) & (R.rr == bk[1]) & (R.be == bk[2])]
    L = G[G.strong]
    print(line(L, "LIVE filters on"))
    print(line(G, "all filters off (SL 0.5-1.5% only)"))
    print("\nA2. Filters one by one (switch each OFF, others on):")
    cond = {"stronger than Nifty 1.5%+": G.rs_nifty >= C["min_rel_strength"], "prev day <= 2.7%": ~(G.prev_day > C["max_prev_day_pct"]),
            "vs 50-day <= 10%": ~(G.vs50 > C["max_vs50_pct"]), "Nifty range not against": G.nifty_or != -1}
    if C["max_rv20"] is not None:
        label = f"20-day vol <= {C['max_rv20']:.0%}"
        cond[label] = G.rv20.map(lambda value: passes_optional_upper_bound(value, C["max_rv20"]))
    for k in cond:
        rest = pd.Series(True, index=G.index)
        for k2, m in cond.items():
            if k2 != k:
                rest &= m
        print(line(G[rest], f"without '{k}'"))
        print(line(G[rest & ~cond[k]], "   only the trades it blocks"))
    print("\nA3. Thresholds (live filters on, one changed):")
    others = lambda drop: np.logical_and.reduce([m for k, m in cond.items() if k != drop])   # noqa: E731
    for v in (0.0, 0.5, 1.0, 1.5, 2.0, 3.0):
        print(line(G[others("stronger than Nifty 1.5%+") & (G.rs_nifty >= v)], f"rs_nifty >= {v}"))
    for lo, hi in ((0.3, 1.5), (0.5, 1.5), (0.7, 1.5), (0.9, 1.5), (0.5, 1.0), (1.0, 1.5)):
        print(line(L[(L.sl_pct >= lo) & (L.sl_pct <= hi)], f"SL {lo}-{hi}%"))
    for cut in ("09:40", "09:45", "09:50", "10:00"):
        print(line(L[L.time <= cut], f"entry by {cut}"))
    print("\nA4. Slices of the live-filter trades (harsh):")
    for k in ("side", "weekday", "why"):
        for v, g in L.groupby(k):
            print(line(g, f"{k} = {v}"))
    for k in ("gap", "relvol", "or_width_atr", "bar_vol", "vwap_dist", "stock_from_open", "nifty_trend", "ret5", "vs20", "rv20", "dte"):
        s = L[k].dropna()
        if s.nunique() < 6:
            continue
        q = pd.qcut(L[k], 3, duplicates="drop", labels=False)
        for i, g in L.groupby(q):
            print(line(g, f"{k} third {int(i) + 1} ({g[k].min():.2f}..{g[k].max():.2f})"))
    sym = L.groupby("sym").harsh.sum().sort_values(ascending=False)
    print("\nA5. Symbols: best 8", sym.head(8).round(-2).astype(int).to_dict(), "| worst 8", sym.tail(8).round(-2).astype(int).to_dict())
    print(f"   top-5 symbols = {sym.head(5).sum() / max(sym.sum(), 1) * 100:.0f}% of profit; profit without them {sym.iloc[5:].sum():+,.0f}; "
          f"symbols {len(sym)}, losing symbols {(sym < 0).sum()}")
    mo = L.assign(m=pd.to_datetime(L.day).dt.strftime("%Y-%m")).groupby("m").harsh.sum().round(-2).astype(int)
    print("   by month:", mo.to_dict(), "| losing months", int((mo < 0).sum()), "of", len(mo))
    cum = L.sort_values("day").harsh.cumsum()
    print(f"   max drawdown (1 lot, harsh) {int((cum - cum.cummax()).min()):+,}; worst trade {int(L.harsh.min()):+,}; "
          f"longest losing streak {max((len(list(g)) for k, g in __import__('itertools').groupby(L.sort_values('day').harsh <= 0) if k), default=0)}")


if __name__ == "__main__":
    main()
