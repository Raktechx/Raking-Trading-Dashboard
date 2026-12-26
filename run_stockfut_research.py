"""Stock-futures swing study (Claude, lead). Research only, paper only.

Proxy model: cached daily stock bars (data/swingbars_research.csv.gz), no contract data.
Signal at close T, entry T+1 open, hold N days, 2xATR14 stop (gap-through fills at open).
Costs: raking.costs.fut_charges_detail (dated STT) on a fixed Rs 7.5 lakh contract value,
plus slippage 0.05% per side. Train 2021-2024, test 2025-2026. Every grid cell is reported.
"""
from __future__ import annotations

import sys
from datetime import date

import numpy as np
import pandas as pd

from raking.costs import fut_charges_detail

NOTIONAL = 750_000.0
SLIP = 0.0005
RSI_CUTS = (2, 5, 10)
HOLDS = (3, 5, 10)
SKIP = {"NIFTY50", "BANKNIFTY", "SENSEX"}


def rsi2(c: np.ndarray) -> np.ndarray:
    d = np.diff(c, prepend=np.nan)
    up, dn = np.where(d > 0, d, 0.0), np.where(d < 0, -d, 0.0)
    au = pd.Series(up).ewm(alpha=0.5, adjust=False).mean().to_numpy()
    ad = pd.Series(dn).ewm(alpha=0.5, adjust=False).mean().to_numpy()
    return 100 - 100 / (1 + au / np.where(ad == 0, 1e-9, ad))


def atr14(h, l, c):
    pc = np.roll(c, 1)
    tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    return pd.Series(tr).rolling(14).mean().to_numpy()


def cost_pct(entry, exit_, d, direction):
    q = NOTIONAL / entry
    buy, sell = (entry, exit_) if direction == "long" else (exit_, entry)
    ch = fut_charges_detail(buy, sell, q, d)["total"]
    return ch / NOTIONAL + SLIP * 2


def run(df: pd.DataFrame):
    out = []
    for sym, g in df.groupby("sym"):
        if sym in SKIP or len(g) < 260:
            continue
        g = g.sort_values("date")
        days = pd.to_datetime(g["date"]).dt.date.to_numpy()
        o, h, l, c = (g[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        v = g["volume"].to_numpy(float)
        ema50 = pd.Series(c).ewm(span=50, adjust=False).mean().to_numpy()
        r2, at = rsi2(c), atr14(h, l, c)
        turn = pd.Series(c * v).rolling(60).median().to_numpy()
        n = len(c)
        for direction in ("long", "short"):
            for cut in RSI_CUTS:
                for hold in HOLDS:
                    busy = -1
                    for i in range(200, n - hold - 2):
                        if i <= busy or not (turn[i] >= 1e9) or np.isnan(at[i]):
                            continue
                        if direction == "long":
                            ok = c[i] > ema50[i] and r2[i] < cut
                        else:
                            ok = c[i] < ema50[i] and r2[i] > 100 - cut
                        if not ok:
                            continue
                        e = o[i + 1]
                        stop = e - 2 * at[i] if direction == "long" else e + 2 * at[i]
                        x, j = c[i + hold], i + hold
                        for k in range(i + 1, i + hold + 1):
                            if direction == "long" and l[k] <= stop:
                                x, j = min(o[k], stop) if k > i + 1 else stop, k
                                break
                            if direction == "short" and h[k] >= stop:
                                x, j = max(o[k], stop) if k > i + 1 else stop, k
                                break
                        gross = (x - e) / e if direction == "long" else (e - x) / e
                        cp = cost_pct(e, x, days[j], direction)
                        out.append((sym, direction, cut, hold, days[i + 1], gross - cp, cp,
                                    at[i] / c[i] >= 5 * 0.0017))
                        busy = j
    return pd.DataFrame(out, columns=["sym", "dir", "cut", "hold", "day", "net", "cost", "filt"])


def boot_lo(x: np.ndarray, months: np.ndarray, n=2000, seed=7):
    rng = np.random.default_rng(seed)
    ms = np.unique(months)
    sums = {m: x[months == m].sum() for m in ms}
    tot = np.array([sum(sums[m] for m in rng.choice(ms, len(ms))) for _ in range(n)])
    return np.percentile(tot, 2.5)


def main():
    df = pd.read_csv("data/swingbars_research.csv.gz")
    t = run(df)
    t["period"] = np.where(t["day"] < date(2025, 1, 1), "train", "test")
    t["month"] = pd.to_datetime(t["day"]).dt.strftime("%Y-%m")
    rows = []
    for (d, cut, hold, filt), g in [((*k[:3], f), gg[gg.filt == f] if f else gg)
                                    for k, gg in t.groupby(["dir", "cut", "hold"]) for f in (False, True)]:
        for per in ("train", "test"):
            s = g[g.period == per]
            if len(s) < 20:
                continue
            rows.append((d, cut, hold, "filter" if filt else "all", per, len(s), (s.net > 0).mean(),
                         s.net.mean() * 100, s.net.sum() * NOTIONAL,
                         boot_lo((s.net * NOTIONAL).to_numpy(), s.month.to_numpy()) if per == "test" else np.nan))
    r = pd.DataFrame(rows, columns=["dir", "rsi<", "hold", "set", "period", "n", "win", "avg_%", "net_rs", "boot95_lo"])
    pd.set_option("display.width", 200, "display.max_rows", 500)
    txt = r.to_string(index=False, float_format=lambda v: f"{v:,.2f}")
    open("data/stockfut_research.txt", "w").write(txt + "\n")
    print(txt)


if __name__ == "__main__":
    sys.exit(main())
