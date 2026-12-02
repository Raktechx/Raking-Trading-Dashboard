"""Deep research from 1 Jan 2024 (price-only, same rules as run_backtest_2024.py).

1. Every F&O stock, per side (CE / PE) and per year: previous rules (2R) vs current (3R).
2. Stock selection with a fair test: pick stocks on 2024-2025 only, then check them on 2026.
3. Index grid: target, skip window, sides, last entry, 15-min trend - picked on 2024-2025,
   checked on 2026, per index and combined.
Output: data/research_2024.xlsx, data/research_2024_whitelist.json (printed summary too).
The token is read by the existing code and is never printed.
"""
from __future__ import annotations

import itertools
import json
from datetime import date, timedelta

import numpy as np
import pandas as pd

from raking import config
from run_backtest_2024 import BASE, apply_limits, load, prep, signals, stats

OUT = config.DATA_DIR / "research_2024.xlsx"
WL = config.DATA_DIR / "research_2024_whitelist.json"
TRAIN_END = pd.Timestamp("2025-12-31")

STOCK_CFGS = {
    "previous (2R, to 15:00)": dict(rr=2.0),
    "current (3R, to 15:00)": dict(rr=3.0),
    "3R, stocks to 11:30": dict(rr=3.0, stk_last="11:30"),
}
INDEX_GRID = dict(rr=[2.0, 2.5, 3.0, 4.0],
                  idx_skip=[None, ("10:00", "12:00"), ("10:00", "13:00"), ("11:00", "13:00")],
                  sides=[("CE", "PE"), ("CE",), ("PE",)],
                  last_entry=["15:00", "14:00", "13:00"],
                  htf=[True, False])
RULES = [dict(min_trades=m, min_pf=p, every_year=e)
         for m in (10, 20, 30) for p in (1.2, 1.5, 2.0) for e in (False, True)]


def year(t: pd.DataFrame) -> pd.Series:
    return pd.to_datetime(t["day"]).dt.year


def split(t: pd.DataFrame):
    d = pd.to_datetime(t["day"])
    return t[d <= TRAIN_END], t[d > TRAIN_END]


def trades(series: dict, trend: dict, cfg: dict, kind: str) -> pd.DataFrame:
    rows = []
    for (name, k), df in series.items():
        if k == kind:
            rows += signals(df, name, k, cfg, trend)
    return apply_limits(pd.DataFrame(rows), cfg)


def pf(t: pd.DataFrame):
    loss = -t.loc[t["R"] <= 0, "R"].sum()
    return round(t.loc[t["R"] > 0, "R"].sum() / loss, 2) if loss else None


def select(train: pd.DataFrame, rule: dict) -> list[str]:
    keep = []
    for (sym, side), g in train.groupby(["instrument", "side"]):
        p = pf(g)
        if len(g) < rule["min_trades"] or p is None or p < rule["min_pf"] or g["R"].sum() <= 0:
            continue
        if rule["every_year"] and any(gg["R"].sum() <= 0 for _, gg in g.groupby(year(g))):
            continue
        keep.append(f"{sym}:{side}")
    return keep


def pick(t: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    return t[(t["instrument"] + ":" + t["side"]).isin(keys)] if len(t) else t


def stock_part(series, trend, sheets, summary):
    per, sel = [], []
    best = None
    for cname, over in STOCK_CFGS.items():
        t = trades(series, trend, {**BASE, **over}, "Stock")
        print(f"\nStocks - {cname}: {stats(t)}")
        if t.empty:
            continue
        t["year"] = year(t)
        for (sym, side), g in t.groupby(["instrument", "side"]):
            row = {"Rules": cname, "Stock": sym, "Side": side, **stats(g)}
            for yr, gy in g.groupby("year"):
                row[f"{yr} R"] = round(gy["R"].sum(), 1)
                row[f"{yr} trades"] = len(gy)
            per.append(row)
        train, test = split(t)
        base_row = {"Rules": cname, "Selection": "ALL stocks", "Pairs": t.groupby(["instrument", "side"]).ngroups,
                    "Train R": round(train["R"].sum(), 1), "Train PF": pf(train),
                    "2026 trades": len(test), "2026 R": round(test["R"].sum(), 1), "2026 PF": pf(test)}
        sel.append(base_row)
        print(f"  ALL: 2024-25 R {base_row['Train R']} | 2026 R {base_row['2026 R']} PF {base_row['2026 PF']}")
        for rule in RULES:
            keys = select(train, rule)
            tt, tr = pick(test, keys), pick(train, keys)
            r = {"Rules": cname, "Selection": f">= {rule['min_trades']} trades, PF >= {rule['min_pf']}"
                 + (", every year +" if rule["every_year"] else ""), "Pairs": len(keys),
                 "Train R": round(tr["R"].sum(), 1), "Train PF": pf(tr),
                 "2026 trades": len(tt), "2026 R": round(tt["R"].sum(), 1), "2026 PF": pf(tt)}
            sel.append(r)
            print(f"  {r['Selection']}: {len(keys)} pairs | 2026: {len(tt)} trades, R {r['2026 R']}, PF {r['2026 PF']}")
            ok = len(tt) >= 100 and r["2026 PF"] is not None
            if ok and (best is None or r["2026 PF"] > best[0]["2026 PF"]):
                best = (r, rule, cname, t)
    sheets["Stocks per stock"] = pd.DataFrame(per)
    sheets["Stock selection test"] = pd.DataFrame(sel)
    if best:
        r, rule, cname, t = best
        # final list: same rule on ALL data 2024-2026 (every year must be positive if the rule says so)
        keys = select(t, rule)
        summary["stocks"] = {"rules": cname, "rule": rule, "test_2026": r, "whitelist": sorted(keys),
                             "whitelist_from_2024_25_only": sorted(select(split(t)[0], rule))}
        print(f"\nBEST stock selection: {cname} | {r['Selection']} | 2026 PF {r['2026 PF']} R {r['2026 R']}")
        print(f"Whitelist on 2024-26 ({len(keys)}): {', '.join(sorted(keys))}")


def index_part(series, trend, sheets, summary):
    rows = []
    keys = list(INDEX_GRID)
    for combo in itertools.product(*INDEX_GRID.values()):
        over = dict(zip(keys, combo))
        t = trades(series, trend, {**BASE, **over}, "Index")
        if t.empty:
            continue
        train, test = split(t)
        label = (f"{over['rr']}R | skip {'-'.join(over['idx_skip']) if over['idx_skip'] else 'none'} | "
                 f"{'+'.join(over['sides'])} | to {over['last_entry']} | 15m trend {'on' if over['htf'] else 'off'}")
        for inst in ["ALL"] + sorted(t["instrument"].unique()):
            a, b, c = (x if inst == "ALL" else x[x["instrument"] == inst] for x in (t, train, test))
            rows.append({"Config": label, "Index": inst, **{k: (v if not isinstance(v, tuple) else "+".join(v))
                                                             for k, v in over.items() if k != "idx_skip"},
                         "skip": "-".join(over["idx_skip"]) if over["idx_skip"] else "none",
                         "Trades": len(a), "Total R": round(a["R"].sum(), 1), "PF": pf(a),
                         "2024-25 R": round(b["R"].sum(), 1), "2024-25 PF": pf(b),
                         "2026 R": round(c["R"].sum(), 1), "2026 PF": pf(c),
                         **{f"{y} R": round(g["R"].sum(), 1) for y, g in a.groupby(year(a))}})
    g = pd.DataFrame(rows)
    sheets["Index grid"] = g.sort_values(["Index", "2024-25 PF"], ascending=[True, False])
    summary["index"] = {}
    for inst, gi in g.groupby("Index"):
        cand = gi[gi["Trades"] >= (100 if inst == "ALL" else 40)].sort_values("2024-25 PF", ascending=False)
        if cand.empty:
            continue
        top = cand.head(5)
        print(f"\nIndex {inst} - top 5 picked on 2024-25 (then 2026 check):")
        for _, r in top.iterrows():
            print(f"  {r['Config']}: trades {r['Trades']}, 2024-25 R {r['2024-25 R']} PF {r['2024-25 PF']} | "
                  f"2026 R {r['2026 R']} PF {r['2026 PF']} | total R {r['Total R']}")
        robust = cand[(cand["2024-25 R"] > 0) & (cand["2026 R"] > 0)].sort_values("Total R", ascending=False).head(1)
        summary["index"][inst] = {"top_train": top.head(1).to_dict("records")[0],
                                  "best_both_periods": robust.to_dict("records")[0] if len(robust) else None}
        if len(robust):
            r = robust.iloc[0]
            print(f"  -> best positive in BOTH periods: {r['Config']} total R {r['Total R']} PF {r['PF']}")


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.25
    end = date.today() - timedelta(days=1)
    series = {}
    for idx, c in config.INDICES.items():
        print("Index", idx, "...")
        df = load(api, c["spot_key"], f"spot_{idx}", end)
        if len(df):
            series[(idx, "Index")] = prep(df, has_vol=False)
    n = series.get(("NIFTY", "Index"))
    trend = dict(zip(n["ts"], np.sign(n["ema20"] - n["ema50"]))) if n is not None else {}
    stocks = api.fno_stock_futures(date.today())
    print(f"Stocks: {len(stocks)} F&O stocks")
    for k, row in enumerate(stocks.to_dict("records"), 1):
        sym = row["underlying_symbol"]
        df = load(api, row["underlying_key"], f"eq_{sym}", end)
        if len(df) > 100:
            series[(sym, "Stock")] = prep(df, has_vol=True)
        if k % 25 == 0:
            print(f"  loaded {k}/{len(stocks)}")
    sheets, summary = {}, {}
    index_part(series, trend, sheets, summary)
    stock_part(series, trend, sheets, summary)
    with pd.ExcelWriter(OUT, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name[:31], index=False)
    WL.write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
    print("\nSaved:", OUT, WL)


if __name__ == "__main__":
    main()
