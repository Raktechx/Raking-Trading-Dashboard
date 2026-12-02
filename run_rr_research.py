"""Stop-loss / target research for the leader-pullback setup (every signal, no slot cap), data from 1 Jan 2024.

Signal (day t): liquid stock (>= 25 cr/day) above its 200-day average, 6-month return in the top 30%,
Nifty above its 50-day average, RSI(2) below 5 (or 10). Entry: limit 1% below the day-t close on day t+1.
One open trade per stock at a time. Cost 0.30% per round trip. Max hold 10 days (exit at that close).
SL: none / 1.5, 2, 3 ATR below entry / swing (lowest low of the last 3 days - 0.5%).
TP: close above prior day high (dynamic) / fixed 1R, 1.5R, 2R / 3 ATR (R = entry - SL; with no SL, R = 2 ATR).
BE: after price reaches +1R, the stop moves to entry. Same-day SL and TP: SL is assumed first (conservative).
Train Jan 2024 - Jun 2025, test Jul 2025 - today. Output: data/rr_research.xlsx / .txt
"""
from __future__ import annotations

from datetime import date, timedelta
from itertools import product

import numpy as np
import pandas as pd

from raking import config
from run_short_research import Panel, START, SPLIT, daily
from run_pullback_research import extras

COST, HOLD = 0.003, 10
OUT = config.DATA_DIR / "rr_research.xlsx"


def trade(p, j, i, sl_rule, tp_rule, be):
    """Return (entry_idx, exit_idx, net_ret, R_multiple) or None if the limit is not filled."""
    O, H, L, C, A = (p.a[k][:, j] for k in ("O", "H", "L", "C", "atr"))
    n, e = len(p.dates), i + 1
    if e >= n or np.isnan(O[e]) or np.isnan(C[i]) or np.isnan(A[i]):
        return None
    lim = C[i] * 0.99
    if L[e] > lim:
        return None
    px, atr = min(O[e], lim), A[i]
    if sl_rule == "none":
        sl, risk = -np.inf, 2 * atr
    elif sl_rule == "swing":
        sl = np.nanmin(L[max(0, i - 2):i + 1]) * 0.995
        sl = min(sl, px - 0.5 * atr)
        risk = px - sl
    else:
        k = float(sl_rule.split("atr")[0])
        sl, risk = px - k * atr, k * atr
    tp = {"1R": px + risk, "1.5R": px + 1.5 * risk, "2R": px + 2 * risk, "3atr": px + 3 * atr}.get(tp_rule, np.inf)
    stop, last = sl, min(e + HOLD, n - 1)
    xp, k = None, last
    for k in range(e, last + 1):
        if np.isnan(C[k]):
            continue
        if k > e:                                            # entry day: price came down to the limit, skip intraday tests
            if O[k] <= stop:
                xp = O[k]
            elif L[k] <= stop:
                xp = stop
            elif O[k] >= tp:
                xp = O[k]
            elif H[k] >= tp:
                xp = tp
        elif L[k] <= stop:                                   # stop hit on the entry day after the fill
            xp = stop
        if xp is None and tp_rule == "phigh" and k >= 1 and C[k] > H[k - 1]:
            xp = C[k]
        if xp is not None:
            break
        if be and H[k] >= px + risk:
            stop = max(stop, px)
    if xp is None:
        k = last
        xp = p.a["Cf"][last, j]
    if np.isnan(xp):
        return None
    ret = xp / px * (1 - COST / 2) ** 2 - 1
    return e, k, ret, (xp - px) / risk


def run(p, sig, sl_rule, tp_rule, be):
    S, rows = sig.values, []
    t0 = p.dates.index(next(d for d in p.dates if d >= START))
    busy = np.full(S.shape[1], -1)
    for i in range(t0, len(p.dates) - 1):
        for j in np.flatnonzero(S[i]):
            if busy[j] >= i:
                continue
            t = trade(p, j, i, sl_rule, tp_rule, be)
            if t:
                busy[j] = t[1]
                rows.append((p.dates[t[0]], t[1] - t[0] + 1, t[2], t[3]))
    return rows


def stats(rows) -> dict:
    if len(rows) < 20:
        return {"Trades": len(rows)}
    d = pd.DataFrame(rows, columns=["date", "days", "ret", "R"])
    w, l = d.ret[d.ret > 0], d.ret[d.ret <= 0]
    streak = cur = 0
    for x in d.ret:
        cur = cur + 1 if x <= 0 else 0
        streak = max(streak, cur)
    out = {"Trades": len(d), "Trades/week": round(len(d) / 152, 1), "Win %": round(len(w) / len(d) * 100, 1),
           "Avg win %": round(w.mean() * 100, 2), "Avg loss %": round(l.mean() * 100, 2),
           "Payoff": round(w.mean() / -l.mean(), 2), "Profit factor": round(w.sum() / -l.sum(), 2),
           "Exp % / trade": round(d.ret.mean() * 100, 2), "Worst trade %": round(d.ret.min() * 100, 1),
           "Max losing streak": streak, "Avg days": round(d.days.mean(), 1), "Median days": int(d.days.median())}
    for lab, m in (("Train", d.date < SPLIT), ("Test", d.date >= SPLIT), ("2024", d.date.str[:4] == "2024"),
                   ("2025", d.date.str[:4] == "2025"), ("2026", d.date.str[:4] == "2026")):
        out[f"{lab} exp %"] = round(d.ret[m].mean() * 100, 2) if m.any() else np.nan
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
    base = p.liq25 & (p.C > p.sma200) & p.F["F1"] & nifty_up
    print(f"Stocks loaded: {len(frames)}. Every signal taken (no slot cap). Cost {COST * 100:.2f}% per round trip. "
          f"Train to {SPLIT}, test after.")
    res = []
    for thr, sl, tp, be in product((5, 10), ("none", "1.5atr", "2atr", "3atr", "swing"),
                                   ("phigh", "1R", "1.5R", "2R", "3atr"), (False, True)):
        if sl == "none" and be:
            continue
        rows = run(p, (base & (p.rsi < thr)).fillna(False), sl, tp, be)
        res.append({"RSI2 <": thr, "SL": sl, "TP": tp, "BE": be, **stats(rows)})
    df = pd.DataFrame(res)
    df["Worst exp %"] = df[["Train exp %", "Test exp %"]].min(axis=1)
    df.to_excel(OUT, index=False)
    pd.set_option("display.width", 330)
    cols = ["RSI2 <", "SL", "TP", "BE", "Trades/week", "Win %", "Avg win %", "Avg loss %", "Payoff", "Profit factor",
            "Exp % / trade", "Train exp %", "Test exp %", "2024 exp %", "2025 exp %", "2026 exp %",
            "Worst trade %", "Max losing streak", "Median days"]
    print("\nCurrent rule (no SL, exit close > prior high):")
    print(df[(df.SL == "none") & (df.TP == "phigh")][cols].to_string(index=False))
    print("\nTop 15 by the WORSE of train/test expectancy (must hold in both halves):")
    print(df.sort_values("Worst exp %", ascending=False)[cols].head(15).to_string(index=False))
    good = df[(df["Payoff"] >= 1.0) & (df["Worst exp %"] > 0)].sort_values("Worst exp %", ascending=False)
    print(f"\nWith avg win >= avg loss (payoff >= 1) AND positive in both halves: {len(good)}")
    print(good[cols].head(10).to_string(index=False) if len(good) else "  none")


if __name__ == "__main__":
    main()
