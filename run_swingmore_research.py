"""Swing: how to earn more. Grid of exits / entries / filters for the leader-pullback rule, 2022 - today.

Fetches bars (as run_swingbars_research.py), then ranks variants. Choose on 2022-24 ('train'), check on 2025-26 ('test').
Money measure = sum of per-trade % per year (what you earn with equal money in every signal). Research only.
Run on GitHub: Actions -> "Raking the Trader - backtest" -> years = swingmore.
"""
import itertools

import numpy as np
import pandas as pd

import run_swingbars_research as bars
import run_swingdeep_research as deep

Y_TR, Y_TE = 3.0, 1.95


def row(t, label):
    if len(t) < 40:
        return None
    a, b = t[t.year <= 2024].ret * 100, t[t.year >= 2025].ret * 100
    yr = t.groupby("year").ret.mean().mul(100).round(1).to_dict()
    return dict(v=label, n=len(t), wk=round(len(t) / 253 * 5 / 4.95 * 1.0 if False else len(t) / (4.95 * 52), 1),
                win=round((t.ret > 0).mean() * 100), avg=round(t.ret.mean() * 100, 2),
                tr_avg=round(a.mean(), 2), te_avg=round(b.mean(), 2),
                tr_sum_yr=round(a.sum() / Y_TR), te_sum_yr=round(b.sum() / Y_TE),
                worst=round(t.ret.min() * 100, 1), days=round(t.days.mean(), 1), yr=yr)


def show(df, title, k=18):
    print("\n" + title)
    pd.set_option("display.width", 250, "display.max_colwidth", 80)
    print(df.head(k).to_string(index=False))


def main() -> None:
    bars.main()
    p = deep.load()
    base = deep.signals(p)
    rows = []
    # A. exits x entry limit on the live signals
    for lim, hold, tp in itertools.product((0.98, 0.97, 0.96), (5, 7, 10, 15, 20), (1.5, 2, 3, 4)):
        r = row(deep.simulate(p, base, limit=lim, sl_atr=6.0, tp_atr=tp, hold=hold), f"limit {round((1 - lim) * 100)}% hold {hold} tp {tp}")
        if r: rows.append(r)
    for lim, rule in itertools.product((0.98, 0.97), ("cut5", "cut3")):
        r = row(deep.simulate(p, base, limit=lim, sl_atr=6.0, exit_rule=rule), f"limit {round((1 - lim) * 100)}% hold 10 tp 2 {rule}")
        if r: rows.append(r)
    A = pd.DataFrame(rows)
    A["worse"] = A[["tr_sum_yr", "te_sum_yr"]].min(axis=1)
    cur = A[A.v == "limit 2% hold 10 tp 2"]
    show(cur.drop(columns="worse"), "CURRENT live rule")
    show(A.sort_values("worse", ascending=False).drop(columns="worse"), "A. Exits / limit - best by the WORSE of train and test money (sum % per year)")
    show(A.sort_values("te_sum_yr", ascending=False).drop(columns="worse"), "A2. Same grid - best on test 2025-26 money", 8)
    # B. signal filters at the live exit
    nc = p.nifty
    n200 = pd.DataFrame(np.repeat((nc > nc.rolling(200).mean()).fillna(False).values[:, None], base.shape[1], 1),
                        index=base.index, columns=base.columns)
    atrp = p.atr / p.C
    V = {"RSI2<2": deep.signals(p, rsi_max=2), "RSI2<5": deep.signals(p, rsi_max=5), "no Nifty filter": deep.signals(p, need_nifty=False),
         "no leader filter": deep.signals(p, leader=False), "+Nifty>200d": base & n200,
         "+F2 trend 50>200": deep.signals(p, extra=p.F["F2"]), "+F3 calm ATR": deep.signals(p, extra=p.F["F3"]),
         "+F4 low volume": deep.signals(p, extra=p.F["F4"]), "+F5 breadth>50%": deep.signals(p, extra=p.F["F5"]),
         "+F6 above 50d": deep.signals(p, extra=p.F["F6"]), "+ATR% 2-5": deep.signals(p, extra=(atrp > .02) & (atrp < .05)),
         "+ATR% >=4": deep.signals(p, extra=atrp >= .04)}
    rows = []
    for nm, sg in V.items():
        for lim in (0.98, 0.97):
            r = row(deep.simulate(p, sg, limit=lim, sl_atr=6.0), f"{nm} (limit {round((1 - lim) * 100)}%)")
            if r: rows.append(r)
    B = pd.DataFrame(rows)
    B["worse"] = B[["tr_sum_yr", "te_sum_yr"]].min(axis=1)
    show(B.sort_values("worse", ascending=False).drop(columns="worse"), "B. Signal filters at hold 10 / tp 2 - best by worse-half money", 24)
    bars.OUT.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
