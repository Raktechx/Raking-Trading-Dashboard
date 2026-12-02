"""Factor portfolio research on liquid NSE stocks (delivery, long only, monthly rebalance), Jan 2022 onward.

Factors (price data only): MOM12_1 (12-month return skipping the last month), RAM (NSE-style: 6m and 12m return
divided by 1y volatility, z-scored, equal weight), HI52 (nearness to 52-week high), LOWVOL (lowest 1y volatility),
MOM_HI (RAM + HI52 ranks), MOM_LV (RAM + LOWVOL ranks).
Universe at each month end: price >= 50, 20-day turnover >= 10 cr; all / top 500 / top 200 by 60-day turnover.
Hold the top N (10/20/30) equally, bought at the next open. Buffer: keep a holding while its rank <= 2N.
Regime: optional - go to cash when Nifty 50 closes below its 200-day average at the rebalance.
Costs 0.15% per side on names traded. Picked on 2022-2024, checked on 2025-2026. Monthly-step drawdowns.
Today's stock list is used (no delisted stocks), so results look somewhat better than reality.
Output: data/factor_research.xlsx + summary.
"""
from __future__ import annotations

from datetime import date, timedelta
from itertools import product

import numpy as np
import pandas as pd

from raking import config

OUT = config.DATA_DIR / "factor_research.xlsx"
FROM, START, TRAIN_END, SIDE_COST = "2021-01-01", "2022-01-01", "2024-12-31", 0.0015


def daily(api, key: str, end: date) -> pd.DataFrame:
    from raking.upstox import candles_df, q
    d = candles_df(api._get(f"/v3/historical-candle/{q(key)}/days/1/{end:%Y-%m-%d}/{FROM}"))
    d["date"] = d["ts"].astype(str).str[:10]
    return d.drop_duplicates("date").set_index("date")


def zs(x: pd.Series) -> pd.Series:
    return ((x - x.mean()) / (x.std() or 1)).clip(-3, 3)


def main() -> None:
    from raking.upstox import Upstox, UpstoxError
    from run_swing_research import equities
    api = Upstox()
    api.min_gap = 0.2
    end = date.today() - timedelta(days=1)
    nf = daily(api, config.INDICES["NIFTY"]["spot_key"], end)["close"]
    o, c, v = {}, {}, {}
    for sym, key in equities(api):
        try:
            d = daily(api, key, end)
        except UpstoxError:
            continue
        if len(d) > 300 and ((d["close"] * d["volume"]).rolling(20).mean() >= 1e8).any():
            o[sym], c[sym], v[sym] = d["open"], d["close"], d["volume"]
    O, C, V = (pd.DataFrame(x).sort_index().reindex(nf.index) for x in (o, c, v))
    print(f"Liquid NSE stocks loaded: {C.shape[1]}")
    r = C.pct_change(fill_method=None)
    vol = r.rolling(252, min_periods=200).std() * np.sqrt(252)
    turn20, turn60 = (C * V).rolling(20).mean() / 1e7, (C * V).rolling(60).mean() / 1e7
    ret126, ret252 = C / C.shift(126) - 1, C / C.shift(252) - 1
    mom12_1 = C.shift(21) / C.shift(252) - 1
    hi52 = C / C.rolling(252, min_periods=200).max()
    nf200 = nf.rolling(200).mean()
    days = list(C.index)
    pos = {d: i for i, d in enumerate(days)}
    mends = [d for k, d in enumerate(days[:-1]) if d >= START and days[k + 1][:7] != d[:7]]

    def scores(d: str, uni: str) -> dict:
        ok = (C.loc[d] >= 50) & (turn20.loc[d] >= 10) & ret252.loc[d].notna() & vol.loc[d].notna()
        idx = ok[ok].index
        if uni != "all":
            idx = turn60.loc[d, idx].sort_values(ascending=False).index[:int(uni[1:])]
        ram = zs(zs(ret126.loc[d, idx] / vol.loc[d, idx]) + zs(ret252.loc[d, idx] / vol.loc[d, idx]))
        f = {"MOM12_1": mom12_1.loc[d, idx], "RAM": ram, "HI52": hi52.loc[d, idx], "LOWVOL": -vol.loc[d, idx]}
        f["MOM_HI"] = ram.rank() + f["HI52"].rank()
        f["MOM_LV"] = ram.rank() + f["LOWVOL"].rank()
        f["EQUAL"] = pd.Series(0.0, index=idx)
        return {k: s.dropna().sort_values(ascending=False) for k, s in f.items()}

    def px_exit(s: str, k: int) -> float:
        x = O[s].iloc[k] if k < len(days) else np.nan
        return x if x == x else C[s].iloc[:k].dropna().iloc[-1]

    cache = {(d, u): scores(d, u) for d in mends for u in ("all", "U500", "U200")}
    nret = {}
    for a, b in zip(mends, mends[1:] + [days[-1]]):
        ia, ib = pos[a] + 1, min(pos[b] + 1, len(days) - 1)
        nret[a] = nf.iloc[ib] / nf.iloc[ia] - 1 if ia < len(days) else 0.0
    res, best_curves = [], {}
    for fac, uni, n, buf, reg in product(("MOM12_1", "RAM", "HI52", "LOWVOL", "MOM_HI", "MOM_LV", "EQUAL"),
                                         ("all", "U500", "U200"), (10, 20, 30), (False, True), (False, True)):
        if fac == "EQUAL" and (n, buf) != (10, False):
            continue
        hold, rets, trades = [], [], 0
        for a, b in zip(mends, mends[1:] + [days[-1]]):
            ia, ib = pos[a] + 1, pos[b] + 1
            if ia >= len(days):
                break
            sc = cache[(a, uni)][fac]
            if reg and nf.loc[a] < nf200.loc[a]:
                new = []
            elif fac == "EQUAL":
                new = list(sc.index)
            else:
                rank = {s: i for i, s in enumerate(sc.index)}
                keep = [s for s in hold if rank.get(s, 10 ** 9) < (2 * n if buf else n)]
                new = keep + [s for s in sc.index if s not in keep][:n - len(keep)]
            m = max(len(new), len(hold), 1)
            changed = len(set(new) ^ set(hold))
            trades += changed
            cost = SIDE_COST * changed / m
            rr = [px_exit(s, ib) / O[s].iloc[ia] - 1 for s in new if O[s].iloc[ia] == O[s].iloc[ia]]
            rets.append((a, (np.mean(rr) if rr else 0.0) - cost))
            hold = new
        s = pd.Series(dict(rets))
        eq = (1 + s).cumprod()
        yrs = len(s) / 12

        def cagr(x):
            return round(((1 + x).prod() ** (12 / len(x)) - 1) * 100, 1) if len(x) else 0.0
        row = {"Factor": fac, "Universe": uni, "Stocks": n, "Buffer": buf, "Nifty<200DMA cash": reg,
               "CAGR %": cagr(s), "Vol %": round(s.std() * np.sqrt(12) * 100, 1),
               "Max DD %": round(((eq / eq.cummax()) - 1).min() * 100, 1),
               "Sharpe": round(s.mean() / s.std() * np.sqrt(12), 2) if s.std() else 0,
               "Win months %": round((s > 0).mean() * 100), "Trades/yr": round(trades / yrs),
               "2022-24 CAGR %": cagr(s[s.index <= TRAIN_END]), "2025-26 CAGR %": cagr(s[s.index > TRAIN_END])}
        for y in ("2022", "2023", "2024", "2025", "2026"):
            row[f"{y} %"] = round(((1 + s[s.index.str[:4] == y]).prod() - 1) * 100, 1)
        res.append(row)
        best_curves[(fac, uni, n, buf, reg)] = eq
    nser = pd.Series(nret)
    bench = {"CAGR %": round(((1 + nser).prod() ** (12 / len(nser)) - 1) * 100, 1),
             "2022-24": round(((1 + nser[nser.index <= TRAIN_END]).prod() ** (12 / (nser.index <= TRAIN_END).sum()) - 1) * 100, 1),
             "2025-26": round(((1 + nser[nser.index > TRAIN_END]).prod() ** (12 / (nser.index > TRAIN_END).sum()) - 1) * 100, 1),
             "Max DD %": round((((1 + nser).cumprod() / (1 + nser).cumprod().cummax()) - 1).min() * 100, 1)}
    df = pd.DataFrame(res)
    df.to_excel(OUT, index=False)
    pd.set_option("display.width", 260)
    pd.set_option("display.max_columns", 30)
    print(f"Months tested: {len(mends)} ({mends[0]} to {days[-1]}). Cost {SIDE_COST * 100:.2f}% per side.")
    print(f"Nifty 50 (same months): CAGR {bench['CAGR %']}%, 2022-24 {bench['2022-24']}%, "
          f"2025-26 {bench['2025-26']}%, max DD {bench['Max DD %']}%")
    print("\nEqual weight of every liquid stock (no factor):")
    print(df[df["Factor"] == "EQUAL"].to_string(index=False))
    for fac in ("MOM12_1", "RAM", "HI52", "LOWVOL", "MOM_HI", "MOM_LV"):
        g = df[df["Factor"] == fac].sort_values("2022-24 CAGR %", ascending=False)
        print(f"\n{fac} - top 3 picked on 2022-24 (then 2025-26 check):")
        print(g.head(3).to_string(index=False))
    eqw = df[df["Factor"] == "EQUAL"].set_index(["Universe", "Nifty<200DMA cash"])
    both = df[(df["Factor"] != "EQUAL") & (df["2022-24 CAGR %"] > bench["2022-24"] + 3)
              & (df["2025-26 CAGR %"] > bench["2025-26"] + 3)]
    both = both[[r["2025-26 CAGR %"] > eqw.loc[(r["Universe"], r["Nifty<200DMA cash"]), "2025-26 CAGR %"]
                 for _, r in both.iterrows()]]
    print(f"\nBeat Nifty by 3%+ a year in BOTH periods and beat equal weight in 2025-26: {len(both)}")
    print(both.sort_values("Sharpe", ascending=False).head(10).to_string(index=False) if len(both) else "  none")


if __name__ == "__main__":
    main()
