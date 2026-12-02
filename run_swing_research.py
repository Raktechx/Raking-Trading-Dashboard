"""Swing equity research from 1 Jan 2024: long-only delivery trades held 1-7 days.

Daily candles of every F&O stock (Upstox). Entry at the next open; exit by the close of the Nth day after entry.
Setups: BO20 (close above 20-day high, volume > 1.5x), PB (uptrend dip, RSI2 < 10), MOM (strong +2% day on 2x volume).
Grid: setup x stop (1/1.5/2 ATR) x target (2R/3R/none) x max hold (1/2/3/5/7 days) x Nifty filter x universe.
Costs: 0.30% of price per round trip (delivery STT, stamp, fees, slippage), taken off every trade in R.
Picked on 2024-2025, checked on 2026. Output: data/swing_research.xlsx + printed summary. No token is printed.
"""
from __future__ import annotations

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


def prep(d: pd.DataFrame) -> pd.DataFrame:
    d = d.copy()
    c = d["close"]
    d["ema20"], d["ema50"], d["ema200"] = (c.ewm(span=n, adjust=False).mean() for n in (20, 50, 200))
    tr = pd.concat([d["high"] - d["low"], (d["high"] - c.shift()).abs(), (d["low"] - c.shift()).abs()], axis=1).max(axis=1)
    d["atr"] = tr.rolling(14).mean()
    d["hi20"] = d["high"].rolling(20).max().shift()
    d["vavg"] = d["volume"].rolling(20).mean().shift()
    ch = c.diff()
    up, dn = ch.clip(lower=0).rolling(2).mean(), (-ch.clip(upper=0)).rolling(2).mean()
    d["rsi2"] = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    d["BO20"] = (c > d["hi20"]) & (d["volume"] > 1.5 * d["vavg"]) & (c > d["ema50"])
    d["PB"] = (c > d["ema200"]) & (d["ema50"] > d["ema200"]) & (d["rsi2"] < 10)
    d["MOM"] = (c / c.shift() - 1 > 0.02) & (d["volume"] > 2 * d["vavg"]) & (c > d["ema20"]) & (d["close"] > d["open"])
    return d


def trades(d, setup, k_atr, tgt, hold, ok_day) -> list:
    out, i, n = [], 1, len(d)
    o, h, l, c, ts = (d[x].values for x in ("open", "high", "low", "close", "ts"))
    sig, atr = d[setup].values, d["atr"].values
    while i < n - 1:
        if not (sig[i] and atr[i] > 0 and str(ts[i])[:10] >= START and ok_day(ts[i])):
            i += 1
            continue
        e = o[i + 1]
        risk = k_atr * atr[i]
        sl, tp = e - risk, (e + tgt * risk if tgt else np.inf)
        j, px = i + 1, None
        last = min(i + 1 + hold, n - 1)  # hold = nights held after the entry day
        while j <= last:
            if j > i + 1 and o[j] <= sl:
                px = o[j]
            elif l[j] <= sl:
                px = sl
            elif j > i + 1 and o[j] >= tp:
                px = o[j]
            elif h[j] >= tp:
                px = tp
            if px is not None:
                break
            j += 1
        if px is None:
            j, px = last, c[last]
        out.append((str(ts[i + 1])[:10], (px - e) / risk - COST * e / risk, (px / e - 1) * 100 - COST * 100))
        i = j + 1
    return out


def stats(rows) -> dict:
    if not rows:
        return {"Trades": 0}
    r = np.array([x[1] for x in rows])
    pct = np.array([x[2] for x in rows])
    eq = np.cumsum(r)
    loss = -r[r < 0].sum()
    return {"Trades": len(r), "Win %": round((r > 0).mean() * 100, 1), "Avg R": round(r.mean(), 3),
            "Total R": round(r.sum(), 1), "PF": round(r[r > 0].sum() / loss, 2) if loss else 99.0,
            "Max DD R": round((eq - np.maximum.accumulate(eq)).min(), 1), "Avg % net": round(pct.mean(), 2)}


def main() -> None:
    from raking.upstox import Upstox, UpstoxError
    api = Upstox()
    api.min_gap = 0.25
    end = date.today() - timedelta(days=1)
    n = prep(daily(api, config.INDICES["NIFTY"]["spot_key"], end))
    nifty_up = {str(t)[:10]: bool(x) for t, x in zip(n["ts"], n["close"] > n["ema50"])}
    stocks = api.fno_stock_futures(date.today())
    data = {}
    for row in stocks.to_dict("records"):
        try:
            d = daily(api, row["underlying_key"], end)
        except UpstoxError:
            continue
        if len(d) > 250:
            data[row["underlying_symbol"]] = prep(d)
    wl = set(config.STOCKS.get("whitelist") or [])
    print(f"Stocks loaded: {len(data)} (top-50 list: {len(wl & set(data))})")
    res = []
    for uni, setup, k, tgt, hold, filt in product(("top50", "all"), ("BO20", "PB", "MOM"), (1.0, 1.5, 2.0),
                                                   (2.0, 3.0, 0), (1, 2, 3, 5, 7), (True, False)):
        ok = (lambda t: nifty_up.get(str(t)[:10], False)) if filt else (lambda t: True)
        rows = []
        for s, d in data.items():
            if uni == "all" or s in wl:
                rows += trades(d, setup, k, tgt, hold, ok)
        tr = [x for x in rows if x[0] <= TRAIN_END]
        te = [x for x in rows if x[0] > TRAIN_END]
        a, b, t = stats(rows), stats(tr), stats(te)
        res.append({"Universe": uni, "Setup": setup, "Stop ATR": k, "Target R": tgt or "none", "Max days": hold,
                    "Nifty>EMA50": filt, **a, "2024-25 R": b.get("Total R", 0), "2024-25 PF": b.get("PF", 0),
                    "2026 trades": t.get("Trades", 0), "2026 R": t.get("Total R", 0), "2026 PF": t.get("PF", 0),
                    "2026 Avg % net": t.get("Avg % net", 0)})
    df = pd.DataFrame(res)
    df.to_excel(OUT, index=False)
    pd.set_option("display.width", 250)
    cols = ["Universe", "Setup", "Stop ATR", "Target R", "Max days", "Nifty>EMA50", "Trades", "Win %", "Avg R",
            "PF", "Max DD R", "2024-25 R", "2024-25 PF", "2026 trades", "2026 R", "2026 PF", "2026 Avg % net"]
    good = df[(df["2024-25 PF"] >= 1.2) & (df["Trades"] >= 100)]
    print(f"\nCost per trade: {COST * 100:.2f}% of price. R = result / stop distance.")
    print(f"Settings with PF >= 1.2 in 2024-25 (and 100+ trades): {len(good)}; of them positive in 2026: "
          f"{int((good['2026 R'] > 0).sum())}")
    for uni in ("top50", "all"):
        for setup in ("BO20", "PB", "MOM"):
            g = good[(good["Universe"] == uni) & (good["Setup"] == setup)].sort_values("2024-25 R", ascending=False)
            print(f"\n{uni} {setup} - top 5 picked on 2024-25 (then 2026 check):")
            print(g[cols].head(5).to_string(index=False) if len(g) else "  none")
    both = df[(df["2024-25 PF"] >= 1.2) & (df["2026 PF"] >= 1.2) & (df["Trades"] >= 100)]
    print("\nBest positive in BOTH periods (PF >= 1.2 each):")
    print(both.sort_values("Total R", ascending=False)[cols].head(10).to_string(index=False) if len(both) else "  none")


if __name__ == "__main__":
    main()
