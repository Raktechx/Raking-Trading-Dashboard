"""Swing (leader pullback) deep dive, 7 Dec 2026, offline on data/swingbars_research.csv.gz.

Mirrors pullback_alerts.py (limit fill, same-day stop, gap exits, SL checked before TP) on 1,236 liquid NSE
shares 2022-26 - including 2022, which the earlier swing research (2024-26) never covered. Choose on 2022-24,
check on 2025-26. The bars file (~25 MB) is not kept in the repo: make it first on GitHub with
Actions -> "Raking the Trader - backtest" -> years = swingbars, then run:
    python run_swingdeep_research.py | tee data/swingdeep_research.txt
"""

import numpy as np, pandas as pd

from run_short_research import Panel
from run_pullback_research import extras
from raking import config

COST = 0.003


def load():
    b = pd.read_csv(str(config.DATA_DIR / "swingbars_research.csv.gz"))
    nf = b[b.sym == "NIFTY50"].set_index("date").sort_index()
    frames = {s: g.set_index("date").sort_index() for s, g in b[b.sym != "NIFTY50"].groupby("sym")}
    p = Panel(frames, nf.index)
    extras(p)
    nc = nf["close"]
    p.nifty = nc
    p.nifty_up = (nc > nc.rolling(50).mean()).fillna(False)
    p.r126 = p.C / p.C.shift(126) - 1
    return p


def signals(p, rsi_max=3, leader=True, need_nifty=True, extra=None):
    m = p.liq25 & (p.C > p.sma200) & (p.rsi < rsi_max)
    if leader:
        m &= p.F["F1"]
    if need_nifty:
        m &= pd.DataFrame(np.repeat(p.nifty_up.values[:, None], m.shape[1], 1), index=m.index, columns=m.columns)
    if extra is not None:
        m &= extra
    return m.fillna(False)


def simulate(p, sig, limit=0.98, sl_atr=3.0, tp_atr=2.0, hold=10, start="2022-01-01", exit_rule=None, sl_close=False):
    """Every signal taken (one position per stock at a time). Returns one row per FILLED trade."""
    O, H, L, C, A = (p.a[k] for k in ("O", "H", "L", "C", "atr"))
    S5, R2 = p.sma5.values, p.rsi.values
    dates = p.dates
    n = len(dates)
    S = sig.values
    out = []
    for j, sym in enumerate(sig.columns):
        busy_until = -1
        for i in np.where(S[:, j])[0]:
            if dates[i] < start or i + 1 >= n or i <= busy_until:
                continue
            c, atr = C[i, j], A[i, j]
            if not (atr > 0) or atr / c * 100 > 8:
                continue
            lim = c * limit
            sl, tp = lim - sl_atr * atr, (lim + tp_atr * atr) if tp_atr else np.inf
            e = i + 1
            if np.isnan(L[e, j]) or L[e, j] > lim:
                busy_until = e
                continue
            px = min(O[e, j], lim) if not np.isnan(O[e, j]) else lim
            if not sl_close and L[e, j] <= sl:
                out.append((sym, dates[i], dates[e], px, sl, "SL0", 0, i, j)); busy_until = e; continue
            days, k, res = 0, e, None
            while k + 1 < n:
                k += 1
                if np.isnan(C[k, j]):
                    continue
                days += 1
                o = O[k, j]
                if not sl_close and not np.isnan(o) and o <= sl: res = (o, "SLgap"); break
                if not sl_close and L[k, j] <= sl: res = (sl, "SL"); break
                if sl_close and C[k, j] <= sl: res = (C[k, j], "SLclose"); break
                if not np.isnan(o) and o >= tp: res = (o, "TPgap"); break
                if H[k, j] >= tp: res = (tp, "TP"); break
                if exit_rule == "sma5" and C[k, j] > S5[k, j]: res = (C[k, j], "SMA5"); break
                if exit_rule == "rsi70" and R2[k, j] > 70: res = (C[k, j], "RSI70"); break
                if exit_rule == "upclose" and C[k, j] > C[k - 1, j]: res = (C[k, j], "UP"); break
                if exit_rule == "profit" and C[k, j] > px * 1.01: res = (C[k, j], "PROFIT"); break
                if exit_rule == "cut5" and days >= 5 and C[k, j] < px: res = (C[k, j], "CUT"); break
                if exit_rule == "cut3" and days >= 3 and C[k, j] < px * 0.97: res = (C[k, j], "CUT"); break
                if days >= hold: res = (C[k, j], "TIME"); break
            if res is None:
                continue   # still open at the end of data
            out.append((sym, dates[i], dates[k], px, res[0], res[1], days, i, j))
            busy_until = k
    t = pd.DataFrame(out, columns=["sym", "signal", "exit_date", "entry", "exit", "why", "days", "i", "j"])
    t["ret"] = t.exit / t.entry * (1 - COST / 2) ** 2 - 1
    t["year"] = t.signal.str[:4].astype(int)
    return t


def summ(t, label=""):
    if t.empty:
        return f"{label}: none"
    r = t.ret * 100
    yr = t.groupby("year").ret.mean().mul(100).round(2).to_dict()
    pf = r[r > 0].sum() / max(-r[r <= 0].sum(), 1e-9)
    wk = t.signal.nunique() / 5 if False else len(t) / ((pd.Timestamp(t.signal.max()) - pd.Timestamp(t.signal.min())).days / 7)
    return (f"{label:44s} n{len(t):5d} /wk{wk:4.1f} win{(r > 0).mean() * 100:3.0f}% avg{r.mean():+5.2f}% "
            f"PF{pf:4.2f} worst{r.min():+6.1f}% | avg%/yr {yr}")


def tt(t):
    a, b = t[t.year <= 2024].ret, t[t.year >= 2025].ret
    return f"| train {a.mean() * 100:+.2f}% test {b.mean() * 100:+.2f}%"


def main() -> None:
    p = load()
    sig = signals(p)
    V = {"OLD live (SL 3 ATR)": dict(sl_atr=3), "LIVE now (SL 6 ATR)": {},
         "hold 7": dict(hold=7), "hold 15": dict(hold=15), "TP 1.5 ATR": dict(tp_atr=1.5), "TP 3 ATR": dict(tp_atr=3),
         "SL 2 ATR": dict(sl_atr=2), "SL 4 ATR": dict(sl_atr=4), "SL 5 ATR": dict(sl_atr=5), "no SL": dict(sl_atr=99),
         "SL 3 ATR on close": dict(sl_atr=3, sl_close=True), "exit close > SMA5": dict(exit_rule="sma5"),
         "exit RSI2 > 70": dict(exit_rule="rsi70"), "exit first close > +1%": dict(exit_rule="profit"),
         "limit 1%": dict(limit=0.99), "limit 3%": dict(limit=0.97)}
    for nm, kw in V.items():
        kw = {"sl_atr": 6.0, **kw}
        t = simulate(p, sig, **kw)
        print(summ(t, nm), tt(t))


if __name__ == "__main__":
    main()
