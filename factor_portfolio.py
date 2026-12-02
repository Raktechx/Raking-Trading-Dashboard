"""Monthly Momentum + Low-Volatility equity portfolio (paper / alerts only - no orders are placed).

Backtest Jan 2022 - Dec 2026 (run_factor_research.py, MOM_LV, all liquid NSE company shares, 10 stocks, buffer, no filter):
CAGR 21.4% vs Nifty 8.2%, max drawdown -14.3% vs -14.3% (month-end steps), positive in every calendar year,
best setting on 2022-24 and still ahead of Nifty in 2025-26 (6.6% vs 5.2% a year).
Rules, run once a month before the open:
- Universe: NSE equities with price >= 50 and 20-day average turnover >= 10 cr.
- Score: rank of NSE-style risk-adjusted momentum (6m + 12m return / 1y volatility) + rank of low 1y volatility.
- Hold the top 10 equally. Keep a holding while its rank stays inside the top 20 (fewer trades).
- Optional (CASH_FILTER): hold cash while Nifty 50 is below its 200-day average (lower drawdown, lower return).
Saves data/factor_portfolio.json and sends the buy/sell list to Telegram. No token is printed.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

import numpy as np
import pandas as pd

from raking import config, notify

N, PATH, CASH_FILTER, VERSION = 10, config.DATA_DIR / "factor_portfolio.json", False, 2


def zs(x: pd.Series) -> pd.Series:
    return ((x - x.mean()) / (x.std() or 1)).clip(-3, 3)


def ranking(C: pd.DataFrame, V: pd.DataFrame) -> pd.Series:
    """MOM_LV score at the last row, best first."""
    vol = (C.pct_change(fill_method=None).rolling(252, min_periods=200).std() * np.sqrt(252)).iloc[-1]
    turn20 = ((C * V).rolling(20).mean() / 1e7).iloc[-1]
    last = C.iloc[-1]
    r126, r252 = last / C.iloc[-127] - 1, last / C.iloc[-253] - 1
    ok = (last >= 50) & (turn20 >= 10) & r252.notna() & vol.notna() & (vol > 0)
    idx = ok[ok].index
    ram = zs(zs(r126[idx] / vol[idx]) + zs(r252[idx] / vol[idx]))
    return (ram.rank() + (-vol[idx]).rank()).sort_values(ascending=False)


def main() -> None:
    from raking.upstox import Upstox, UpstoxError
    from run_swing_research import equities
    import run_factor_research as fr
    api = Upstox()
    api.min_gap = 0.2
    end = date.today() - timedelta(days=1)
    fr.FROM = f"{end - timedelta(days=420):%Y-%m-%d}"
    nf = fr.daily(api, config.INDICES["NIFTY"]["spot_key"], end)["close"]
    c, v = {}, {}
    for sym, key in equities(api):
        try:
            d = fr.daily(api, key, end)
        except UpstoxError:
            continue
        if len(d) > 260:
            c[sym], v[sym] = d["close"], d["volume"]
    C, V = (pd.DataFrame(x).sort_index().reindex(nf.index) for x in (c, v))
    asof = nf.index[-1]
    try:
        saved = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    if saved.get("version") != VERSION:  # rules changed: start a fresh paper portfolio
        saved = {"version": VERSION, "holdings": [], "history": []}
    hold = saved.get("holdings", [])
    risk_off = CASH_FILTER and bool(nf.iloc[-1] < nf.rolling(200).mean().iloc[-1])
    if risk_off:
        new = []
    else:
        sc = ranking(C, V)
        rank = {s: i for i, s in enumerate(sc.index)}
        keep = [s for s in hold if rank.get(s, 10 ** 9) < 2 * N]
        new = keep + [s for s in sc.index if s not in keep][:N - len(keep)]
    buys, sells = [s for s in new if s not in hold], [s for s in hold if s not in new]
    px = {s: round(float(C[s].dropna().iloc[-1]), 2) for s in set(new) | set(sells) if s in C}
    saved.update({"asof": asof, "risk_off": risk_off, "holdings": new, "prices": px})
    saved.setdefault("history", []).append({"asof": asof, "buy": buys, "sell": sells, "risk_off": risk_off})
    saved["history"] = saved["history"][-36:]
    PATH.write_text(json.dumps(saved, indent=1), encoding="utf-8")
    head = f"<b>Monthly Momentum + Low-Vol portfolio</b> (paper, data to {asof})"
    if risk_off:
        body = "Nifty is below its 200-day average: <b>hold cash</b>.\nSell all: " + (", ".join(sells) or "nothing held")
    else:
        body = (f"Hold {len(new)} stocks, equal weight (capital / {N} each), buy at the next open.\n"
                f"<b>BUY ({len(buys)})</b>: " + (", ".join(f"{s} ~{px.get(s)}" for s in buys) or "none") +
                f"\n<b>SELL ({len(sells)})</b>: " + (", ".join(sells) or "none") +
                f"\n<b>KEEP ({len(new) - len(buys)})</b>: " + (", ".join(s for s in new if s not in buys) or "none"))
    msg = f"{head}\n{body}\nDelivery only, no leverage. Backtest 2022-26: CAGR ~21% vs Nifty ~8%, worst dip ~-14%; not advice."
    print(msg.replace("<b>", "").replace("</b>", ""))
    notify.send(msg)


if __name__ == "__main__":
    main()
