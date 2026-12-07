"""Stock options: would MORE stocks help? Every F&O stock, live rules + all current filters, 2022 - today.

Stocks are ranked by median daily turnover in 2022-24 only (the test years stay unseen), then grouped
1-50 (today's list) / 51-100 / 101-150 / 151+. For each group: trades, win %, option P&L per lot
(ATM, fair and harsh pricing, after costs), train 2022-24 vs test 2025-26, plus a per-stock table.
Live rule: 3R, entries to 10:00, SL 0.9-1.5%, 1.5%+ stronger than Nifty, prev day <= 2.7%,
vs 50-day <= 10%, 20-day vol <= 55%, Nifty not broken its range against the trade.
Output: data/wideuni_research.xlsx + summary text. No orders, no token printed.
Run on GitHub: Actions -> "Raking the Trader - backtest" -> years = wideuni
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

import run_backtest_2024 as B
import run_sigfeat_research as SF
from raking import config

OUT = config.DATA_DIR / "wideuni_research.xlsx"
TRAIN_END = date(2024, 12, 31)
pd.set_option("display.width", 250)


def live(T: pd.DataFrame) -> pd.DataFrame:
    C = config.STOCKS
    return T[(T.rr == C["strategy"]["reward_risk"]) & (T.time <= C["last_entry"])
             & (T.sl_pct >= C["min_risk_pct"]) & (T.sl_pct <= C["max_risk_pct"])
             & (T.rs_nifty >= C["min_rel_strength"])
             & ~(T.prev_day > C["max_prev_day_pct"]) & ~(T.vs50 > C["max_vs50_pct"])
             & ~(T.rv20 > C["max_rv20"]) & (T.nifty_or != -1)]


def line(g: pd.DataFrame, weeks: float) -> str:
    if g.empty:
        return "no trades"
    tr, te = g[g.day <= TRAIN_END], g[g.day > TRAIN_END]
    win, loss = g.ATM_base[g.ATM_base > 0].sum(), -g.ATM_base[g.ATM_base <= 0].sum()
    return (f"{len(g):5d} trades ({len(g) / weeks:4.2f}/wk) win {(g.ATM_base > 0).mean() * 100:3.0f}% "
            f"PF {win / max(loss, 1):4.2f} | fair Rs {g.ATM_base.sum():+10,.0f} harsh {g.ATM_harsh.sum():+10,.0f} | "
            f"train {tr.ATM_base.sum():+9,.0f} ({len(tr)}) test {te.ATM_base.sum():+9,.0f} ({len(te)}) "
            f"test harsh {te.ATM_harsh.sum():+9,.0f}")


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.25
    B.START = SF.START
    B.CACHE = config.CACHE_DIR / "bt2022"
    print(__doc__)
    end = date.today() - timedelta(days=1)
    n = B.prep(B.load(api, config.INDICES["NIFTY"]["spot_key"], "spot_NIFTY", end), has_vol=False)
    nctx = SF.nifty_ctx(n)
    rows, liq = [], {}
    stocks = api.fno_stock_futures(date.today()).to_dict("records")
    for k, r in enumerate(stocks, 1):
        sym = r["underlying_symbol"]
        try:
            df = B.load(api, r["underlying_key"], f"eq_{sym}", end)
        except Exception as e:
            print("skip", sym, type(e).__name__)
            continue
        if len(df) < 100:
            continue
        tr = df[df["ts"].dt.date <= TRAIN_END]
        liq[sym] = float((tr["close"] * tr["volume"]).groupby(tr["ts"].dt.date).sum().median()) if len(tr) else 0.0
        try:
            rows += SF.stock_rows(B.prep(df, has_vol=True), sym, int(r["lot_size"]), nctx)
        except Exception as e:
            print("skip", sym, type(e).__name__)
        if k % 25 == 0:
            print(f"  {k}/{len(stocks)} stocks")
    rank = {s: i + 1 for i, s in enumerate(sorted(liq, key=liq.get, reverse=True))}
    T = pd.DataFrame(rows)
    T["rank"] = T.sym.map(rank)
    T["band"] = pd.cut(T["rank"], [0, 50, 100, 150, 10_000], labels=["1-50", "51-100", "101-150", "151+"])
    L = live(T)
    L.to_excel(OUT, index=False)
    weeks = max((L.day.max() - L.day.min()).days / 7, 1)
    print(f"\n{len(rank)} stocks, {len(T)} raw rows, {len(L)} live-rule trades, {L.day.min()} to {L.day.max()}")
    print("\nBy liquidity band (ATM option, 1 lot, after costs):")
    for b in ["1-50", "51-100", "101-150", "151+"]:
        print(f"  {b:8s} {line(L[L.band == b], weeks)}")
    wl = set(config.STOCKS["whitelist"])
    print(f"  {'current':8s} {line(L[L.sym.isin(wl)], weeks)}")
    for top in (100, 150):
        print(f"  top{top:<5d} {line(L[L['rank'] <= top], weeks)}")
    print("\nPer stock, ranks 51-150 (sorted by rank):")
    for sym, g in sorted(L[(L['rank'] > 50) & (L['rank'] <= 150)].groupby("sym"), key=lambda x: rank[x[0]]):
        print(f"  #{rank[sym]:<4d}{sym:12s} {line(g, weeks)}")
    print("\nNot in today's list but in the top 50 by 2022-24 turnover:",
          ", ".join(s for s in rank if rank[s] <= 50 and s not in wl) or "none")


if __name__ == "__main__":
    main()
