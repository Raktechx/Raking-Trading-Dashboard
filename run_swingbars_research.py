"""Export daily bars of liquid NSE shares + Nifty 50, 2021 - today, for offline swing research.

Liquid = average daily turnover >= Rs 5 cr over the stock's history and > 220 days of data.
Output: data/swingbars_research.csv.gz (date, sym, open, high, low, close, volume) + summary text.
Run on GitHub: Actions -> "Raking the Trader - backtest" -> years = swingbars. No orders, no token printed.
"""
from datetime import date, timedelta

import pandas as pd

from raking import config

FROM = "2021-01-01"
OUT = config.DATA_DIR / "swingbars_research.csv.gz"


def daily(api, key: str, end: date) -> pd.DataFrame:
    from raking.upstox import candles_df, q
    d = candles_df(api._get(f"/v3/historical-candle/{q(key)}/days/1/{end:%Y-%m-%d}/{FROM}"))
    d["date"] = d["ts"].astype(str).str[:10]
    return d.drop_duplicates("date")[["date", "open", "high", "low", "close", "volume"]]


def main() -> None:
    from raking.upstox import Upstox, UpstoxError
    from run_swing_research import equities
    api = Upstox()
    api.min_gap = 0.2
    end = date.today() - timedelta(days=1)
    parts = []
    n = daily(api, config.INDICES["NIFTY"]["spot_key"], end)
    n["sym"] = "NIFTY50"
    parts.append(n)
    ok = 0
    for sym, key in equities(api):
        try:
            d = daily(api, key, end)
        except UpstoxError:
            continue
        if len(d) > 220 and (d["close"] * d["volume"]).mean() >= 5e7:
            d["sym"] = sym
            parts.append(d)
            ok += 1
    out = pd.concat(parts)
    out[["open", "high", "low", "close"]] = out[["open", "high", "low", "close"]].round(2)
    out.to_csv(OUT, index=False, compression="gzip")
    print(f"{ok} stocks + Nifty, {len(out)} rows, {out.date.min()} to {out.date.max()} -> {OUT.name}")


if __name__ == "__main__":
    main()
