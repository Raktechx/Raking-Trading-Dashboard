"""Swing setup research round 3: entry, stop-loss, target and hold for the leader-pullback swing scan.

Signal (day t), same as the live scan: liquid stock (>= 25 cr/day) above its 200-day average, 6-month return
in the top 30%, Nifty above its 50-day average, RSI(2) below 5 (also tested: below 3).
Entry on day t+1: next open, or a limit 1 / 2 / 3 % or 0.5 / 1 ATR below the day-t close (fill at the open if
it opens below the limit). SL: 2.5 / 3 / 4 ATR below the fill, or none. TP: 2 / 3 / 4 ATR above the fill, or a
trailing stop (highest close since entry minus 2 ATR, never below the first SL). Exit at the close of the 7th / 10th / 15th trading day after entry (live rule: 10th).
Gap through the SL fills at the open; same-day SL and TP counts as SL; TP is not tested on the entry day.
Cost 0.30% per round trip. Every signal taken, one trade per stock at a time.
Train Jan 2024 - Jun 2025, test Jul 2025 - today. The pick must hold in BOTH halves, and so must its neighbours
(next setting up and down), so a lucky one-off setting is not chosen.
Output: data/setup_research.xlsx / .txt (alerts only, no orders).
"""
from __future__ import annotations

from datetime import date, timedelta
from itertools import product

import numpy as np
import pandas as pd

from raking import config
from run_short_research import Panel, START, SPLIT, daily
from run_pullback_research import extras

COST = 0.003
OUT = config.DATA_DIR / "setup_research.xlsx"
ENTRIES = ("open", "1%", "2%", "3%", "0.5atr", "1atr")
SLS = ("2.5atr", "3atr", "4atr", "none")
TPS = ("2atr", "3atr", "4atr", "trail")
HOLDS = (7, 10, 15)
CURRENT = {"RSI2 <": 5, "Entry": "1%", "SL": "3atr", "TP": "3atr", "Hold": 10}


def limit_of(entry: str, c: float, atr: float) -> float:
    if entry == "open":
        return np.inf
    if entry.endswith("%"):
        return c * (1 - float(entry[:-1]) / 100)
    return c - float(entry[:-3]) * atr


def trade(p, j, i, entry, sl_rule, tp_rule, hold):
    """(entry_idx, exit_idx, net_ret) or None if not filled."""
    O, H, L, C, A = (p.a[k][:, j] for k in ("O", "H", "L", "C", "atr"))
    n, e = len(p.dates), i + 1
    if e >= n or np.isnan(O[e]) or np.isnan(C[i]) or np.isnan(A[i]) or A[i] <= 0:
        return None
    lim, atr = limit_of(entry, C[i], A[i]), A[i]
    if L[e] > lim:
        return None
    px = min(O[e], lim)
    sl = -np.inf if sl_rule == "none" else px - float(sl_rule[:-3]) * atr
    tp = np.inf if tp_rule == "trail" else px + float(tp_rule[:-3]) * atr
    stop, last, hi, xp, k = sl, min(e + hold, n - 1), C[e], None, e
    for k in range(e, last + 1):
        if np.isnan(C[k]):
            continue
        if k > e:
            if O[k] <= stop:
                xp = O[k]
            elif L[k] <= stop:
                xp = stop
            elif O[k] >= tp:
                xp = O[k]
            elif H[k] >= tp:
                xp = tp
        elif L[k] <= stop:
            xp = stop
        if xp is not None:
            break
        if tp_rule == "trail":
            hi = max(hi, C[k])
            stop = max(stop, hi - 2 * atr)
    if xp is None:
        k = last
        xp = p.a["Cf"][last, j]
    if np.isnan(xp):
        return None
    return e, k, xp / px * (1 - COST / 2) ** 2 - 1


def run(p, sig, *rule):
    S, rows = sig.values, []
    t0 = p.dates.index(next(d for d in p.dates if d >= START))
    busy = np.full(S.shape[1], -1)
    for i in range(t0, len(p.dates) - 1):
        for j in np.flatnonzero(S[i]):
            if busy[j] >= i:
                continue
            t = trade(p, j, i, *rule)
            if t:
                busy[j] = t[1]
                rows.append((p.dates[t[0]], t[1] - t[0] + 1, t[2]))
    return rows


def stats(rows, weeks: float) -> dict:
    if len(rows) < 30:
        return {"Trades": len(rows)}
    d = pd.DataFrame(rows, columns=["date", "days", "ret"])
    w, l = d.ret[d.ret > 0], d.ret[d.ret <= 0]
    streak = cur = 0
    for x in d.ret:
        cur = cur + 1 if x <= 0 else 0
        streak = max(streak, cur)
    out = {"Trades": len(d), "Trades/week": round(len(d) / weeks, 1), "Win %": round(len(w) / len(d) * 100, 1),
           "Avg win %": round(w.mean() * 100, 2), "Avg loss %": round(l.mean() * 100, 2),
           "Payoff": round(w.mean() / -l.mean(), 2) if len(l) else np.nan,
           "Profit factor": round(w.sum() / -l.sum(), 2) if len(l) else np.nan,
           "Exp % / trade": round(d.ret.mean() * 100, 2), "Sum % / week": round(d.ret.sum() * 100 / weeks, 2),
           "Worst trade %": round(d.ret.min() * 100, 1), "Max losing streak": streak,
           "Avg days": round(d.days.mean(), 1)}
    for lab, m in (("Train", d.date < SPLIT), ("Test", d.date >= SPLIT), ("2024", d.date.str[:4] == "2024"),
                   ("2025", d.date.str[:4] == "2025"), ("2026", d.date.str[:4] == "2026")):
        out[f"{lab} exp %"] = round(d.ret[m].mean() * 100, 2) if m.sum() >= 10 else np.nan
    return out


def robust(df: pd.DataFrame) -> pd.Series:
    """Worst 'Worst exp %' among the setting and its neighbours (one step up/down in SL, TP, hold, entry)."""
    key = ["RSI2 <", "Entry", "SL", "TP", "Hold"]
    look = df.set_index(key)["Worst exp %"].to_dict()
    axes = {"Entry": ENTRIES, "SL": SLS[:3], "TP": TPS[:3], "Hold": HOLDS}
    out = []
    for _, r in df.iterrows():
        vals = [r["Worst exp %"]]
        for ax, opts in axes.items():
            if r[ax] not in opts:
                continue
            ix = opts.index(r[ax])
            for nb in (ix - 1, ix + 1):
                if 0 <= nb < len(opts):
                    k = tuple(opts[nb] if c == ax else r[c] for c in key)
                    if k in look and not pd.isna(look[k]):
                        vals.append(look[k])
        out.append(min(vals))
    return pd.Series(out, index=df.index)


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
    base = p.liq25 & (p.C > p.sma200) & p.F["F1"] & nifty_up
    weeks = sum(1 for d in p.dates if d >= START) / 5
    print(f"Stocks loaded: {len(frames)}. Every signal taken. Cost {COST * 100:.2f}% per round trip. "
          f"Train {START} - {SPLIT}, test after. {weeks:.0f} weeks.")
    res = []
    for thr in (5, 3):
        sig = (base & (p.rsi < thr)).fillna(False)
        for entry, sl, tp, hold in product(ENTRIES, SLS, TPS, HOLDS):
            res.append({"RSI2 <": thr, "Entry": entry, "SL": sl, "TP": tp, "Hold": hold,
                        **stats(run(p, sig, entry, sl, tp, hold), weeks)})
    df = pd.DataFrame(res)
    df["Worst exp %"] = df[["Train exp %", "Test exp %"]].min(axis=1)
    df["Robust exp %"] = robust(df)
    df.to_excel(OUT, index=False)
    pd.set_option("display.width", 360)
    cols = ["RSI2 <", "Entry", "SL", "TP", "Hold", "Trades/week", "Win %", "Avg win %", "Avg loss %", "Payoff",
            "Profit factor", "Exp % / trade", "Sum % / week", "Train exp %", "Test exp %", "2024 exp %",
            "2025 exp %", "2026 exp %", "Worst trade %", "Max losing streak", "Robust exp %"]
    cur = df
    for k, v in CURRENT.items():
        cur = cur[cur[k] == v]
    print("\nCURRENT live setup:")
    print(cur[cols].to_string(index=False))
    ok = df[(df["Trades/week"] >= 2) & (df["Payoff"] >= 1.0) & (df["Worst exp %"] > 0)]
    print(f"\nTop 20 by ROBUST expectancy (setting and its neighbours all positive in train AND test, "
          f"avg win >= avg loss, >= 2 trades/week): {len(ok)} qualify")
    print(ok.sort_values("Robust exp %", ascending=False)[cols].head(20).to_string(index=False))
    print("\nTop 10 by total profit per week (Sum % / week) among the same:")
    print(ok[ok["Robust exp %"] > 0].sort_values("Sum % / week", ascending=False)[cols].head(10).to_string(index=False))
    print("\nTop 10 with a stop-loss and worst trade better than -15%:")
    print(ok[(ok.SL != "none") & (ok["Worst trade %"] > -15)].sort_values("Robust exp %", ascending=False)[cols]
          .head(10).to_string(index=False))


if __name__ == "__main__":
    main()
