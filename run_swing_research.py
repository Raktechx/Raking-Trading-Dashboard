"""Equity swing research (delivery, long only, 1-3 week holds) on ALL liquid NSE stocks, from 1 Jan 2024.

Universe: every NSE equity (no ETFs) with price >= 50 and 20-day average turnover >= 10 cr (or 50 cr).
Setups: BO50 (close above 50-day high on 1.5x volume in an uptrend), PB (RSI2 < 10 dip in a strong uptrend),
RS (each week's 10 strongest stocks by 3-month return, above EMA50).
Entry next open. Exit: stop (2/3 ATR), then 3R target, EMA20 trail (close below EMA20) or time exit (5/10/15 days).
Costs 0.30% of price per round trip. Picked on 2024-2025, checked on 2026. Output: data/swing_research.xlsx + summary.
Note: today's stock list is used, so delisted stocks are missing (results may look a little better than reality).
"""
from __future__ import annotations

import gzip
import io
import json
from datetime import date, timedelta
from itertools import product

import numpy as np
import pandas as pd

from raking import config

OUT = config.DATA_DIR / "swing_research.xlsx"
START, TRAIN_END, COST = "2024-01-01", "2025-12-31", 0.003


def daily(api, key: str, end: date) -> pd.DataFrame:
    from raking.upstox import candles_df, q
    d = candles_df(api._get(f"/v3/historical-candle/{q(key)}/days/1/{end:%Y-%m-%d}/2023-01-01"))
    return d.sort_values("ts").reset_index(drop=True)


def equities(api) -> list:
    from raking.upstox import INSTRUMENT_URL
    r = api.s.get(INSTRUMENT_URL.format(ex="NSE"), timeout=120)
    r.raise_for_status()
    rows = json.load(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(r.content)), encoding="utf-8"))
    out = []
    for x in rows:
        sym, name = str(x.get("trading_symbol") or ""), str(x.get("name") or "").upper()
        if x.get("segment") == "NSE_EQ" and x.get("instrument_type") == "EQ" and str(x.get("instrument_key", "")).startswith("NSE_EQ|INE") and "ETF" not in name \
                and "BEES" not in sym and "ETF" not in sym:
            out.append((sym, x["instrument_key"]))
    return out


def prep(d: pd.DataFrame) -> pd.DataFrame:
    d = d.copy()
    c = d["close"]
    d["date"] = d["ts"].astype(str).str[:10]
    for n in (20, 50, 200):
        d[f"ema{n}"] = c.ewm(span=n, adjust=False).mean()
    tr = pd.concat([d["high"] - d["low"], (d["high"] - c.shift()).abs(), (d["low"] - c.shift()).abs()], axis=1).max(axis=1)
    d["atr"] = tr.rolling(14).mean()
    d["vavg"] = d["volume"].rolling(20).mean().shift()
    turn = (c * d["volume"]).rolling(20).mean() / 1e7  # crore
    d["liq10"], d["liq50"] = (turn >= 10) & (c >= 50), (turn >= 50) & (c >= 50)
    ch = c.diff()
    up, dn = ch.clip(lower=0).rolling(2).mean(), (-ch.clip(upper=0)).rolling(2).mean()
    rsi2 = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    d["r63"] = c / c.shift(63) - 1
    trend = (c > d["ema200"]) & (d["ema50"] > d["ema200"])
    d["BO50"] = (c > d["high"].rolling(50).max().shift()) & (d["volume"] > 1.5 * d["vavg"]) & trend
    d["PB"] = trend & (c > d["ema50"]) & (rsi2 < 10) & (d["r63"] > 0)
    return d


def add_rs(data: dict) -> None:
    """RS_<liq>: last trading day of the week, one of the 10 best 3-month returns among liquid stocks above EMA50."""
    for liq in ("liq10", "liq50"):
        r = pd.DataFrame({s: d.set_index("date")["r63"].where(d.set_index("date")[liq] & (d.set_index("date")["close"]
                          > d.set_index("date")["ema50"])) for s, d in data.items()}).sort_index()
        wk = pd.to_datetime(r.index).isocalendar().week.values
        last = np.append(wk[1:] != wk[:-1], True)
        top = r.rank(axis=1, ascending=False, method="first") <= 10
        top[~last] = False
        for s, d in data.items():
            d[f"RS_{liq}"] = top[s].reindex(d["date"]).fillna(False).values


def trades(d, sig, k_atr, ex, hold, ok_day) -> list:
    out, n, nxt = [], len(d), 0
    o, h, l, c, e20, atr, dt = (d[x].values for x in ("open", "high", "low", "close", "ema20", "atr", "date"))
    for i in np.flatnonzero(sig[:-1]):
        if i < nxt or i < 1 or not (atr[i] > 0 and dt[i] >= START and ok_day(dt[i])):
            continue
        e, risk = o[i + 1], k_atr * atr[i]
        sl, tp = e - risk, (e + 3 * risk if ex == "3R" else np.inf)
        j, px, last = i + 1, None, min(i + hold, n - 1)
        while j <= last:
            if j > i + 1 and o[j] <= sl:
                px = o[j]
            elif l[j] <= sl:
                px = sl
            elif j > i + 1 and o[j] >= tp:
                px = o[j]
            elif h[j] >= tp:
                px = tp
            elif ex == "trail20" and c[j] < e20[j]:
                px = c[j]
            if px is not None:
                break
            j += 1
        if px is None:
            j, px = last, c[last]
        out.append((dt[i + 1], (px - e) / risk - COST * e / risk, (px / e - 1) * 100 - COST * 100, j - i))
        nxt = j + 1
    return out


def stats(rows) -> dict:
    if not rows:
        return {"Trades": 0}
    r, pct = np.array([x[1] for x in rows]), np.array([x[2] for x in rows])
    eq, loss = np.cumsum(r), -r[r < 0].sum()
    return {"Trades": len(r), "Win %": round((r > 0).mean() * 100, 1), "Avg R": round(r.mean(), 3),
            "Total R": round(r.sum(), 1), "PF": round(r[r > 0].sum() / loss, 2) if loss else 99.0,
            "Max DD R": round((eq - np.maximum.accumulate(eq)).min(), 1), "Avg % net": round(pct.mean(), 2),
            "Avg days": round(np.mean([x[3] for x in rows]), 1)}


def main() -> None:
    from raking.upstox import Upstox, UpstoxError
    api = Upstox()
    api.min_gap = 0.2
    end = date.today() - timedelta(days=1)
    n = prep(daily(api, config.INDICES["NIFTY"]["spot_key"], end))
    nifty_up = dict(zip(n["date"], n["close"] > n["ema50"]))
    data = {}
    for sym, key in equities(api):
        try:
            d = daily(api, key, end)
        except UpstoxError:
            continue
        if len(d) > 260:
            d = prep(d)
            if d["liq10"].any():
                data[sym] = d
    add_rs(data)
    print(f"Liquid NSE stocks loaded: {len(data)}")
    res = []
    for setup, liq, k, ex, hold, filt in product(("BO50", "PB", "RS"), ("liq10", "liq50"), (2.0, 3.0),
                                                 ("time", "3R", "trail20"), (5, 10, 15), (True, False)):
        ok = (lambda t: bool(nifty_up.get(t, False))) if filt else (lambda t: True)
        rows = []
        for d in data.values():
            sig = d[f"RS_{liq}"].values if setup == "RS" else (d[setup] & d[liq]).values
            rows += trades(d, sig, k, ex, hold, ok)
        a = stats(rows)
        yr = {y: stats([x for x in rows if x[0][:4] == y]) for y in ("2024", "2025", "2026")}
        tr, te = stats([x for x in rows if x[0] <= TRAIN_END]), yr["2026"]
        res.append({"Setup": setup, "Liquidity": liq, "Stop ATR": k, "Exit": ex, "Max days": hold, "Nifty>EMA50": filt,
                    **a, "Trades/month": round(a.get("Trades", 0) / 35, 1),
                    **{f"{y} R": s.get("Total R", 0) for y, s in yr.items()},
                    "2024-25 PF": tr.get("PF", 0), "2026 PF": te.get("PF", 0), "2026 Avg % net": te.get("Avg % net", 0)})
    df = pd.DataFrame(res)
    df.to_excel(OUT, index=False)
    pd.set_option("display.width", 260)
    cols = ["Setup", "Liquidity", "Stop ATR", "Exit", "Max days", "Nifty>EMA50", "Trades", "Trades/month", "Win %",
            "Avg R", "PF", "Max DD R", "Avg % net", "Avg days", "2024 R", "2025 R", "2026 R", "2024-25 PF", "2026 PF"]
    print(f"Cost per trade: {COST * 100:.2f}% of price. R = result / stop distance. Settings tested: {len(df)}")
    print(f"PF > 1 overall: {int((df['PF'] > 1).sum())}; PF >= 1.2 in 2024-25 AND 2026 (100+ trades): "
          f"{int(((df['2024-25 PF'] >= 1.2) & (df['2026 PF'] >= 1.2) & (df['Trades'] >= 100)).sum())}")
    for setup in ("BO50", "PB", "RS"):
        g = df[(df["Setup"] == setup) & (df["Trades"] >= 100)].sort_values("2024-25 PF", ascending=False)
        print(f"\n{setup} - top 5 picked on 2024-25 PF (then 2026 check):")
        print(g[cols].head(5).to_string(index=False) if len(g) else "  none")
    both = df[(df["2024-25 PF"] >= 1.2) & (df["2026 PF"] >= 1.2) & (df["Trades"] >= 100)]
    print("\nBest in BOTH periods (PF >= 1.2 each), by total R:")
    print(both.sort_values("Total R", ascending=False)[cols].head(10).to_string(index=False) if len(both) else "  none")


if __name__ == "__main__":
    main()
