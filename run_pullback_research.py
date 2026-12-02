"""Pullback strategy upgrade (long only, delivery, 1-10 days), data from 1 Jan 2024 only.

Base (best from run_short_research.py): liquid stock above its 200-day average, RSI(2) very low,
Nifty above its 50-day average; sell on first close above the 5-day average (max 10 days); 5 slots.
This file tests QUALITY GRADES and better ENTRIES / EXITS on top of the base:
  Grade points (0-6): F1 leader (6-month return in top 30%), F2 rising trend (50 > 200 avg, 50 avg rising),
  F3 calm stock (ATR% below median), F4 quiet pullback (volume below 20-day average),
  F5 healthy market (over 50% of liquid stocks above their 50-day average), F6 pullback holds the 50-day average.
  Entry: 3:20 pm close, next open, or limit 1% / 2% below the signal close next day (fills only if reached).
  Exit: close above 5-day avg; same + 2.5 ATR stop; RSI(2) > 70 + 2.5 ATR stop. Max 10 days.
Train Jan 2024 - Jun 2025, test Jul 2025 - today, plus each calendar year. Cost 0.30% per round trip.
Output: data/pullback_research.xlsx / .txt
"""
from __future__ import annotations

from datetime import date, timedelta
from itertools import product

import numpy as np
import pandas as pd

from raking import config
from run_short_research import Panel, START, SPLIT, daily, window_stats

COST, SLOTS, HOLD = 0.003, 5, 10
OUT = config.DATA_DIR / "pullback_research.xlsx"


def extras(p: Panel) -> None:
    C, H, L = p.C, p.H, p.L
    tr = np.fmax(np.fmax((H - L).values, (H - C.shift()).abs().values), (L - C.shift()).abs().values)
    p.atr = pd.DataFrame(tr, index=C.index, columns=C.columns).rolling(14).mean()
    atrp = p.atr / C
    r126 = C / C.shift(126) - 1
    liq = p.liq25
    p.F = {
        "F1": r126.where(liq).rank(axis=1, pct=True) >= 0.7,
        "F2": (p.sma50 > p.sma200) & (p.sma50 > p.sma50.shift(10)),
        "F3": atrp.lt(atrp.where(liq).median(axis=1), axis=0),
        "F4": p.V < p.V.rolling(20).mean(),
        "F5": pd.DataFrame(np.repeat(((C > p.sma50).where(liq).sum(axis=1) / liq.sum(axis=1).replace(0, np.nan)
                                      > 0.5).values[:, None], C.shape[1], 1), index=C.index, columns=C.columns),
        "F6": C > p.sma50,
    }
    p.grade = sum(f.astype(int) for f in p.F.values())
    p.a.update({"L": L.values, "atr": p.atr.values, "rsi": p.rsi.values})


def exit_of(p: Panel, j: int, e: int, px: float, rule: str, first: int, sday: int) -> tuple[int, float]:
    n = len(p.dates)
    C, L, O, s5, rsi = (p.a[k][:, j] for k in ("C", "L", "O", "sma5", "rsi"))
    stop = px - 2.5 * p.a["atr"][sday, j] if rule != "sma5" else -np.inf
    last = min(e + HOLD, n - 1)
    for k in range(first, last + 1):
        if np.isnan(C[k]):
            continue
        if k > e and L[k] <= stop:                       # stop (gap below stop fills at the open)
            return k, min(O[k], stop) if not np.isnan(O[k]) else stop
        if rule in ("sma5", "sma5+stop") and C[k] > s5[k]:
            return k, C[k]
        if rule == "rsi70+stop" and rsi[k] > 70:
            return k, C[k]
    return last, p.a["Cf"][last, j]


def cands(p: Panel, sig: pd.DataFrame, prio: pd.DataFrame, entry: str, rule: str) -> list:
    out, n = [], len(p.dates)
    t0 = p.dates.index(next(d for d in p.dates if d >= START))
    S, P, C, O, L = sig.values, prio.values, p.a["C"], p.a["O"], p.a["L"]
    for i in range(t0, n - 1):
        js = np.flatnonzero(S[i])
        if not len(js):
            continue
        for j in js[np.argsort(P[i, js])][:15]:
            if entry == "close":
                e, px, first = i, C[i, j], i + 1
            else:
                e = i + 1
                if np.isnan(O[e, j]):
                    continue
                if entry == "open":
                    px = O[e, j]
                else:
                    lim = C[i, j] * (1 - (0.01 if entry == "limit1%" else 0.02))
                    if L[e, j] > lim:
                        continue                         # limit not reached: no trade
                    px = min(O[e, j], lim)
                first = e
            if np.isnan(px):
                continue
            k, xp = exit_of(p, j, e, px, rule, first, i)
            if not np.isnan(xp):
                out.append((e, float(P[i, j]), int(j), float(px), k, float(xp)))
    return out


def sim(p: Panel, cl: list, entry: str, cost: float = COST) -> tuple[np.ndarray, list]:
    from run_short_research import simulate
    return simulate(p, cl, SLOTS, cost, entry != "close")


def stats(p, eq, rets) -> dict:
    r = np.array(rets) if rets else np.array([0.0])
    w, l = r[r > 0], r[r <= 0]
    out = {"Trades": len(rets), "Trades/yr": round(len(rets) / 2.9), "Win %": round((r > 0).mean() * 100, 1),
           "Avg win %": round(w.mean() * 100, 2) if len(w) else 0, "Avg loss %": round(l.mean() * 100, 2) if len(l) else 0,
           "Payoff": round(w.mean() / -l.mean(), 2) if len(w) and len(l) and l.mean() < 0 else np.nan,
           "Avg net %": round(r.mean() * 100, 2)}
    for lab, a, b in (("All", START, None), ("Train", START, SPLIT), ("Test", SPLIT, None),
                      ("2024", "2024-01-01", "2025-01-01"), ("2025", "2025-01-01", "2026-01-01"), ("2026", "2026-01-01", None)):
        s = window_stats(eq, p.dates, a, b)
        out[f"{lab} CAGR %"] = s["CAGR"]
        if lab in ("All", "Train", "Test"):
            out[f"{lab} DD %"], out[f"{lab} Sharpe"] = s["DD"], s["Sharpe"]
    return out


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
    nifty_up = (nf > nf.rolling(50).mean()).reindex(idx).fillna(False).values[:, None]
    base = p.liq25 & (p.C > p.sma200) & nifty_up
    print(f"Stocks loaded: {len(frames)}. Period {START} to {idx[-1]}. Train to {SPLIT}, test after. "
          f"Cost {COST * 100:.2f}% per round trip, {SLOTS} slots, max {HOLD} days.")
    for lab, a, b in (("all", START, None), ("train", START, SPLIT), ("test", SPLIT, None)):
        s = window_stats(nf.values, list(idx), a, b)
        print(f"Nifty 50 {lab}: CAGR {s['CAGR']}%, max DD {s['DD']}%")

    # 1) does the grade predict the next-trade result? (every RSI2<10 base signal, close entry, sma5 exit)
    sig = (base & (p.rsi < 10)).fillna(False)
    rows = []
    S = sig.values
    t0 = p.dates.index(next(d for d in p.dates if d >= START))
    G = p.grade.values
    for i in range(t0, len(idx) - 1):
        for j in np.flatnonzero(S[i]):
            px = p.a["C"][i, j]
            k, xp = exit_of(p, j, i, px, "sma5", i + 1, i)
            rows.append((int(G[i, j]), xp / px * (1 - COST / 2) ** 2 - 1, idx[i] >= SPLIT))
    g = pd.DataFrame(rows, columns=["Grade", "Ret", "Test"])
    print("\nEvery RSI2<10 signal by quality grade (0-6), net % per trade:")
    tab = g.groupby("Grade").agg(Trades=("Ret", "size"), Win=("Ret", lambda x: round((x > 0).mean() * 100, 1)),
                                 Avg=("Ret", lambda x: round(x.mean() * 100, 2)))
    tab["Train avg"] = g[~g.Test].groupby("Grade")["Ret"].mean().mul(100).round(2)
    tab["Test avg"] = g[g.Test].groupby("Grade")["Ret"].mean().mul(100).round(2)
    print(tab.to_string())
    for f, X in p.F.items():
        m = np.array([X.values[i, j] for i in range(t0, len(idx) - 1) for j in np.flatnonzero(S[i])])
        print(f"  {f}: with {g.Ret[m].mean() * 100:.2f}% ({m.sum()}) vs without {g.Ret[~m].mean() * 100:.2f}% ({(~m).sum()})")

    # 2) portfolio grid
    res = []
    for thr, gmin, entry, rule in product((5, 10), (0, 3, 4, 5), ("close", "open", "limit1%", "limit2%"),
                                          ("sma5", "sma5+stop", "rsi70+stop")):
        sig = (base & (p.rsi < thr) & (p.grade >= gmin)).fillna(False)
        prio = p.rsi - p.grade * 100                     # best grade first, then deepest pullback
        eq, rets = sim(p, cands(p, sig, prio, entry, rule), entry)
        res.append({"RSI2 <": thr, "Grade >=": gmin, "Entry": entry, "Exit": rule, **stats(p, eq, rets)})
    df = pd.DataFrame(res)
    df.to_excel(OUT, index=False)
    pd.set_option("display.width", 320)
    cols = ["RSI2 <", "Grade >=", "Entry", "Exit", "Trades/yr", "Win %", "Avg win %", "Avg loss %", "Payoff",
            "Avg net %", "All CAGR %", "All DD %", "All Sharpe", "Train CAGR %", "Test CAGR %", "Test Sharpe",
            "2024 CAGR %", "2025 CAGR %", "2026 CAGR %"]
    print(f"\nSettings tested: {len(df)}. Top 12 by TRAIN Sharpe (then test check):")
    print(df.sort_values("Train Sharpe", ascending=False)[cols].head(12).to_string(index=False))
    ok = df[(df["2024 CAGR %"] > 0) & (df["2025 CAGR %"] > 0) & (df["2026 CAGR %"] > 0) & (df["Trades"] >= 60)
            & (df["Train Sharpe"] >= 0.7) & (df["Test Sharpe"] >= 0.7)]
    ok = ok.assign(Worst=ok[["Train Sharpe", "Test Sharpe"]].min(axis=1)).sort_values("Worst", ascending=False)
    print(f"\nROBUST (profit every year, Sharpe >= 0.7 in train AND test): {len(ok)}")
    print(ok[cols].head(12).to_string(index=False) if len(ok) else "  none")
    for _, b in ok.head(3).iterrows():
        sig = (base & (p.rsi < b["RSI2 <"]) & (p.grade >= b["Grade >="])).fillna(False)
        eq, rets = sim(p, cands(p, sig, p.rsi - p.grade * 100, b["Entry"], b["Exit"]), b["Entry"], COST * 1.5)
        s = stats(p, eq, rets)
        print(f"  cost x1.5 -> RSI2<{b['RSI2 <']} grade>={b['Grade >=']} {b['Entry']} {b['Exit']}: "
              f"CAGR {s['All CAGR %']}%, DD {s['All DD %']}%, test CAGR {s['Test CAGR %']}%")


if __name__ == "__main__":
    main()
