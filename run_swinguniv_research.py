"""Swing: does a WIDER stock universe give more signals without losing the edge? Offline research, 19 Dec 2026.

Live rule = liquid shares (20-day turnover >= Rs 25 cr, price >= 50), RSI2 < 3, close > 200d average, top 30% 6-month
momentum among them, Nifty > 50d average; limit buy 2% under, stop 6 ATR, target 2 ATR, 10-day hold (as run_swingdeep).
Here the liquidity floor, momentum cut and RSI limit are varied. Needs data/swingbars_research.csv.gz
(Actions -> backtest -> years = swingbars). Run:  python run_swinguniv_research.py | tee data/swinguniv_research.txt
Train 2022-24, test 2025-26. Per-trade % is after 0.3% costs; "sum%/yr" = what equal money in every signal earns.
"""
import numpy as np
import pandas as pd

import run_swingdeep_research as deep

Y_TR, Y_TE = 3.0, 1.95


def sig(p, turn_cr, mom_top, rsi_max, price_min=50, nifty=True):
    C = p.C
    turn = (C * p.V).rolling(20).mean() / 1e7
    liq = (turn >= turn_cr) & (C >= price_min)
    r126 = C / C.shift(126) - 1
    m = liq & (C > p.sma200) & (p.rsi < rsi_max)
    if mom_top < 1:
        m &= r126.where(liq).rank(axis=1, pct=True) >= 1 - mom_top
    if nifty:
        m &= pd.DataFrame(np.repeat(p.nifty_up.values[:, None], m.shape[1], 1), index=m.index, columns=m.columns)
    return m.fillna(False), liq


def line(t, label, liq_n):
    if len(t) < 20:
        return f"{label:<34} n {len(t)} (too few)"
    a, b = t[t.year <= 2024].ret * 100, t[t.year >= 2025].ret * 100
    wk = len(t) / (4.95 * 52)
    pf = t.ret[t.ret > 0].sum() / max(-t.ret[t.ret < 0].sum(), 1e-9)
    yr = t.groupby("year").ret.mean().mul(100).round(1).to_dict()
    return (f"{label:<34} stocks~{liq_n:>4} n {len(t):>4} /wk {wk:4.1f} win {round((t.ret > 0).mean() * 100)}% "
            f"avg {t.ret.mean() * 100:+.2f}% PF {pf:.2f} worst {t.ret.min() * 100:.0f}% | train {a.mean():+.2f}% test {b.mean():+.2f}% "
            f"| sum%/yr train {a.sum() / Y_TR:.0f} test {b.sum() / Y_TE:.0f} | {yr}")


def main() -> None:
    p = deep.load()
    print("LIVE = turnover 25cr, top 30% momentum, RSI2<3")
    for turn in (25, 10, 5):
        for mom in (0.3, 0.5, 1.0):
            for rsi in (3, 5):
                s, liq = sig(p, turn, mom, rsi)
                t = deep.simulate(p, s)
                print(line(t, f"turn {turn}cr mom top{round(mom * 100)}% RSI<{rsi}", int(liq.sum(axis=1).median())))
    print("\nNo Nifty filter, wider turnover:")
    for turn in (25, 10):
        s, liq = sig(p, turn, 0.3, 3, nifty=False)
        print(line(deep.simulate(p, s), f"turn {turn}cr mom top30% noNifty", int(liq.sum(axis=1).median())))
    print("\nOnly the extra shares (turnover 10-25cr, live momentum rule):")
    s25, _ = sig(p, 25, 0.3, 3)
    s10, liq = sig(p, 10, 0.3, 3)
    extra = s10 & ~s25
    t = deep.simulate(p, extra)
    print(line(t, "extra 10-25cr shares", int(liq.sum(axis=1).median())))


if __name__ == "__main__":
    main()
