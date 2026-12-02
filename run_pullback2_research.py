"""Pullback upgrade round 2 (long only, delivery, 1-10 days), data from 1 Jan 2024 only.

Base A-grade: liquid stock (>= 25 cr/day) above its 200-day average, Nifty above its 50-day average,
RSI(2) very low, 5 slots, max 10 days, cost 0.30% per round trip.
Tests:
  Leader filter: grade>=3 (previous best) / F1 6-month leader (top 30%) / F1 + rising 50-day trend /
                 MOMLV top 20% (6-month risk-adjusted momentum + low volatility rank) / none
  Sizing: equal money per slot, or risk-based (volatile stocks get less, never more than one slot)
  Exit: close above 5-day average / first up close / close above prior day high (max 10 days)
  Entry: 3:20 pm close or limit 1% below the signal close next day
(Sector filter not tested: the Upstox data has no sector field.)
Train Jan 2024 - Jun 2025, test Jul 2025 - today, plus each calendar year. Output: data/pullback2_research.xlsx/.txt
"""
from __future__ import annotations

from datetime import date, timedelta
from itertools import product

import numpy as np
import pandas as pd

from raking import config
from run_short_research import Panel, START, SPLIT, daily, window_stats
from run_pullback_research import extras, stats

COST, SLOTS, HOLD = 0.003, 5, 10
OUT = config.DATA_DIR / "pullback2_research.xlsx"


def exit_of(p, j, e, rule, first):
    n = len(p.dates)
    C, H, s5 = p.a["C"][:, j], p.a["H"][:, j], p.a["sma5"][:, j]
    last = min(e + HOLD, n - 1)
    for k in range(first, last + 1):
        c = C[k]
        if np.isnan(c) or k < 1:
            continue
        if (rule == "sma5" and c > s5[k]) or (rule == "upclose" and c > C[k - 1]) or \
                (rule == "phigh" and c > H[k - 1]):
            return k, c
    return last, p.a["Cf"][last, j]


def cands(p, sig, prio, wgt, entry, rule):
    out, n = [], len(p.dates)
    t0 = p.dates.index(next(d for d in p.dates if d >= START))
    S, P, W, C, O, L = sig.values, prio.values, wgt.values, p.a["C"], p.a["O"], p.a["L"]
    for i in range(t0, n - 1):
        js = np.flatnonzero(S[i])
        for j in js[np.argsort(P[i, js])][:15]:
            if entry == "close":
                e, px, first = i, C[i, j], i + 1
            else:
                e, lim = i + 1, C[i, j] * 0.99
                if np.isnan(O[e, j]) or L[e, j] > lim:
                    continue
                px, first = min(O[e, j], lim), e
            if np.isnan(px):
                continue
            k, xp = exit_of(p, j, e, rule, first)
            w = W[i, j]
            if not np.isnan(xp):
                out.append((e, float(P[i, j]), int(j), float(px), k, float(xp), 1.0 if np.isnan(w) else float(w)))
    return out


def simulate(p, cands_, cost, at_open):
    n, Cf = len(p.dates), p.a["Cf"]
    by = {}
    for c in sorted(cands_, key=lambda x: (x[0], x[1])):
        by.setdefault(c[0], []).append(c)
    t0 = p.dates.index(next(d for d in p.dates if d >= START))
    cash, pos, eq, rets, half = 1.0, [], np.full(n, np.nan), [], cost / 2

    def exits(t):
        nonlocal cash, pos
        keep = []
        for q in pos:
            if q["x"] == t:
                cash += q["sh"] * q["xp"] * (1 - half)
                rets.append(q["xp"] * (1 - half) ** 2 / q["px"] - 1)
            else:
                keep.append(q)
        pos = keep

    def entries(t):
        nonlocal cash
        held = {q["j"] for q in pos}
        val = cash + sum(q["sh"] * Cf[t, q["j"]] for q in pos)
        for e, _, j, px, x, xp, w in by.get(t, []):
            if len(pos) >= SLOTS:
                break
            if j in held:
                continue
            alloc = min(val / SLOTS * w, cash)
            if alloc <= 1e-9:
                break
            cash -= alloc
            pos.append({"j": j, "sh": alloc * (1 - half) / px, "px": px, "x": x, "xp": xp})
            held.add(j)

    for t in range(t0, n):
        (entries(t), exits(t)) if at_open else (exits(t), entries(t))
        eq[t] = cash + sum(q["sh"] * Cf[t, q["j"]] for q in pos)
    return eq, rets


def main() -> None:
    from raking.upstox import Upstox, UpstoxError
    from run_swing_research import equities
    api = Upstox()
    api.min_gap = 0.2
    end = date.today() - timedelta(days=1)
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
    C, liq = p.C, p.liq25
    vol126 = C.pct_change(fill_method=None).rolling(126, min_periods=100).std()
    r126 = C / C.shift(126) - 1
    rk = lambda X: X.where(liq).rank(axis=1, pct=True)
    momlv = (rk(r126 / vol126) + rk(-vol126)).where(liq).rank(axis=1, pct=True)
    atrp = p.atr / C
    risk_w = (atrp.where(liq).median(axis=1).values[:, None] / atrp).clip(0.4, 1.0)
    nifty_up = (nf > nf.rolling(50).mean()).reindex(idx).fillna(False).values[:, None]
    base = liq & (C > p.sma200) & nifty_up
    leaders = {"grade>=3": p.grade >= 3, "F1 leader": p.F["F1"], "F1+F2": p.F["F1"] & p.F["F2"],
               "MOMLV top20%": momlv >= 0.8, "none": pd.DataFrame(True, index=C.index, columns=C.columns)}
    ones = pd.DataFrame(1.0, index=C.index, columns=C.columns)
    print(f"Stocks loaded: {len(frames)}. Period {START} to {idx[-1]}. Train to {SPLIT}, test after. "
          f"Cost {COST * 100:.2f}% per round trip, {SLOTS} slots, max {HOLD} days.")
    for lab, a, b in (("all", START, None), ("train", START, SPLIT), ("test", SPLIT, None)):
        s = window_stats(nf.values, list(idx), a, b)
        print(f"Nifty 50 {lab}: CAGR {s['CAGR']}%, max DD {s['DD']}%")
    res, keep = [], {}
    for thr, lead, size, rule, entry in product((5, 10), leaders, ("equal", "risk"), ("sma5", "upclose", "phigh"),
                                                ("limit1%", "close")):
        sig = (base & (p.rsi < thr) & leaders[lead]).fillna(False)
        cl = cands(p, sig, p.rsi, risk_w if size == "risk" else ones, entry, rule)
        eq, rets = simulate(p, cl, COST, entry != "close")
        key = (thr, lead, size, rule, entry)
        keep[key] = cl
        res.append({"RSI2 <": thr, "Leader": lead, "Size": size, "Exit": rule, "Entry": entry, **stats(p, eq, rets)})
    df = pd.DataFrame(res)
    df.to_excel(OUT, index=False)
    pd.set_option("display.width", 330)
    cols = ["RSI2 <", "Leader", "Size", "Exit", "Entry", "Trades/yr", "Win %", "Avg win %", "Avg loss %", "Payoff",
            "Avg net %", "All CAGR %", "All DD %", "All Sharpe", "Train Sharpe", "Test Sharpe",
            "2024 CAGR %", "2025 CAGR %", "2026 CAGR %"]
    df["Worst Sharpe"] = df[["Train Sharpe", "Test Sharpe"]].min(axis=1)
    print(f"\nSettings tested: {len(df)}. Reference (previous best): RSI2<5, grade>=3, equal, sma5, limit1%:")
    print(df[(df["RSI2 <"] == 5) & (df.Leader == "grade>=3") & (df.Size == "equal") & (df.Exit == "sma5")
             & (df.Entry == "limit1%")][cols].to_string(index=False))
    for col, lab in (("Leader", "leader filter"), ("Size", "sizing"), ("Exit", "exit"), ("Entry", "entry")):
        g = df.groupby(col)[["All CAGR %", "All DD %", "Win %", "Worst Sharpe"]].median().round(2)
        print(f"\nMedian over all other settings, by {lab}:\n{g.to_string()}")
    print("\nTop 12 by the WORSE of train/test Sharpe (must hold in both halves):")
    print(df.sort_values("Worst Sharpe", ascending=False)[cols].head(12).to_string(index=False))
    ok = df[(df["2024 CAGR %"] > 0) & (df["2025 CAGR %"] > 0) & (df["2026 CAGR %"] > 0) & (df["Trades"] >= 60)
            & (df["Worst Sharpe"] >= 0.7)].sort_values("Worst Sharpe", ascending=False)
    print(f"\nROBUST (profit every year, Sharpe >= 0.7 in train AND test): {len(ok)}")
    print(ok[cols].head(10).to_string(index=False) if len(ok) else "  none")
    for _, b in df.sort_values("Worst Sharpe", ascending=False).head(3).iterrows():
        key = (b["RSI2 <"], b["Leader"], b["Size"], b["Exit"], b["Entry"])
        eq, rets = simulate(p, keep[key], COST * 1.5, b["Entry"] != "close")
        s = stats(p, eq, rets)
        print(f"  cost x1.5 -> {key}: CAGR {s['All CAGR %']}%, DD {s['All DD %']}%, test CAGR {s['Test CAGR %']}%")


if __name__ == "__main__":
    main()
