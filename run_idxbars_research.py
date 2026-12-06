"""Export 5-min bars of Nifty 50, Bank Nifty, Sensex and India VIX, 2022 - today, for offline index research.

Output: data/idxbars_research.csv.gz (ts, name, open, high, low, close) + a short summary text.
Run on GitHub: Actions -> "Raking the Trader - backtest" -> years = idxbars. No orders, no token printed.
"""
from datetime import date, timedelta

import pandas as pd

import run_backtest_2024 as B
from raking import config

START = date(2022, 1, 1)
OUT = config.DATA_DIR / "idxbars_research.csv.gz"
KEYS = {**{n: config.INDICES[n]["spot_key"] for n in ("NIFTY", "BANKNIFTY", "SENSEX")}, "VIX": "NSE_INDEX|India VIX"}


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.25
    B.START = START
    B.CACHE = config.CACHE_DIR / "bt2022"
    end = date.today() - timedelta(days=1)
    parts = []
    for name, key in KEYS.items():
        df = B.load(api, key, f"spot_{name}", end)
        if df.empty:
            print(name, "no data")
            continue
        df = df[df["ts"].dt.date >= START][["ts", "open", "high", "low", "close"]].copy()
        df["name"] = name
        parts.append(df)
        print(f"{name}: {len(df)} bars, {df.ts.min():%Y-%m-%d} to {df.ts.max():%Y-%m-%d}")
    out = pd.concat(parts)
    out["ts"] = out["ts"].dt.strftime("%Y-%m-%d %H:%M")
    out.round(2).to_csv(OUT, index=False, compression="gzip")
    print(f"saved {OUT.name}: {len(out)} rows")


if __name__ == "__main__":
    main()
