"""Index options from HEAVYWEIGHT BREADTH: do the big Nifty / Bank Nifty stocks lead the index? 2022 - today.

Breadth per 5-min bar = weighted move of the top index stocks since 09:15 (wret, %) and the weighted share
of them that are up (wup, 0-1). Weights: approximate current index weights (fixed; a small look-ahead).
  NIFTY     : top 20 stocks (~75% of the index)       BANKNIFTY: top 6 banks (~80%)
1. Diagnostic: at 09:30 / 09:45 / 10:00, how often the index moves the same way as breadth until 15:15.
2. LIVE index signal (opening-range break, 15-min trend, wide range, 4R) + breadth agreement filters.
3. BREADTH-LED entry 09:35-10:30: heavyweights strongly one way (wup / wret) + index EMA20/50 agreeing.
4. CATCH-UP entry 09:45-11:00: heavyweights moved X% more than the index, index trend agreeing.
Exits: index SL / target (2R / 3R / 4R) / 15:15. Priced as an ATM option bought (fair and harsh), after costs.
Train 2022-24, test 2025-26. Output: data/breadth_research.xlsx + summary text. No orders, no token printed.
Run on GitHub: Actions -> "Raking the Trader - backtest" -> years = breadth
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

import run_backtest_2024 as B
import run_idxfeat_research as IF
from raking import config

OUT = config.DATA_DIR / "breadth_research.xlsx"
TRAIN_END = date(2024, 12, 31)
WEIGHTS = {
    "NIFTY": {"HDFCBANK": 13.0, "ICICIBANK": 9.0, "RELIANCE": 8.5, "INFY": 5.0, "BHARTIARTL": 4.5, "LT": 4.0,
              "ITC": 3.5, "TCS": 3.0, "SBIN": 3.0, "AXISBANK": 3.0, "KOTAKBANK": 2.7, "M&M": 2.5,
              "BAJFINANCE": 2.2, "HINDUNILVR": 2.0, "SUNPHARMA": 1.6, "HCLTECH": 1.6, "MARUTI": 1.5,
              "NTPC": 1.4, "TITAN": 1.3, "ETERNAL": 1.3},
    "BANKNIFTY": {"HDFCBANK": 28.0, "ICICIBANK": 25.0, "SBIN": 9.0, "KOTAKBANK": 8.0, "AXISBANK": 8.0,
                  "INDUSINDBK": 3.0},
}
pd.set_option("display.width", 250)


def stock_moves(df: pd.DataFrame) -> pd.Series:
    """(day, hm) -> % move from the day's first open."""
    d = df.copy()
    d["day"], d["hm"] = d["ts"].dt.date, d["ts"].dt.strftime("%H:%M")
    o = d.groupby("day")["open"].transform("first")
    return pd.Series(((d["close"] / o - 1) * 100).to_numpy(), index=pd.MultiIndex.from_arrays([d["day"], d["hm"]]))


def breadth(moves: dict, weights: dict) -> pd.DataFrame:
    m = pd.DataFrame({s: moves[s] for s in weights if s in moves})
    w = pd.Series({s: weights[s] for s in m.columns})
    have = m.notna().mul(w, axis=1).sum(axis=1)
    wret = m.fillna(0).mul(w, axis=1).sum(axis=1) / have
    wup = (m > 0).mul(w, axis=1).sum(axis=1) / have
    return pd.DataFrame({"wret": wret, "wup": wup})


def walk(x, i, up, sl, tg):
    """Index bars after entry bar i: SL / target / 15:15. Returns exit price, time, result."""
    for j in range(i + 1, len(x)):
        if (x.low[j] <= sl) if up else (x.high[j] >= sl):
            return sl, x.hm[j], "SL"
        if (x.high[j] >= tg) if up else (x.low[j] <= tg):
            return tg, x.hm[j], "TP"
        if x.hm[j] >= "15:15":
            return x.close[j], x.hm[j], "TIME"
    return x.close[len(x) - 1], x.hm[len(x) - 1], "TIME"


def summary(T: pd.DataFrame, label: str) -> str:
    if T.empty:
        return f"{label:52s} none"
    tr, te = T[T.day <= TRAIN_END], T[T.day > TRAIN_END]
    w, l_ = T.fair[T.fair > 0].sum(), -T.fair[T.fair <= 0].sum()
    yr = T.groupby("year").fair.sum().round(-2).astype(int).to_dict()
    return (f"{label:52s} n{len(T):4d} win {(T.fair > 0).mean() * 100:3.0f}% PF {w / max(l_, 1):4.2f} "
            f"fair {T.fair.sum():+9,.0f} harsh {T.harsh.sum():+10,.0f} | train {tr.fair.sum():+9,.0f} "
            f"test {te.fair.sum():+9,.0f} | {yr}")


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.25
    B.START = IF.START
    B.CACHE = config.CACHE_DIR / "bt2022"
    print(__doc__)
    end = date.today() - timedelta(days=1)
    keys = {r["underlying_symbol"]: r["underlying_key"] for r in api.fno_stock_futures(date.today()).to_dict("records")}
    moves = {}
    for sym in sorted({s for w in WEIGHTS.values() for s in w}):
        if sym not in keys:
            print("no key", sym)
            continue
        try:
            moves[sym] = stock_moves(B.load(api, keys[sym], f"eq_{sym}", end))
        except Exception as e:
            print("skip", sym, type(e).__name__)
    rows, diag = [], []
    for name, weights in WEIGHTS.items():
        try:
            IF.LOT[name] = int(api._listed(name, ["CE"])["lot_size"].iloc[0])
        except Exception:
            pass
        s = B.prep(B.load(api, config.INDICES[name]["spot_key"], f"spot_{name}", end), has_vol=False)
        ctx = IF.daily_ctx(s).to_dict("index")
        br = breadth(moves, weights)
        brd = dict(zip(br.index, zip(br.wret, br.wup)))
        for day, x in s.groupby("day"):
            if day < IF.START or day not in ctx:
                continue
            x = x.reset_index(drop=True)
            c = ctx[day]
            if len(x) < 60 or not c["atrd"] or c["atrd"] != c["atrd"]:
                continue
            o = x.open[0]
            pre = x.hm < "09:30"
            hi, lo = x.high[pre].max(), x.low[pre].min()
            wide = (hi - lo) / c["atrd"] >= config.STRATEGY.get("min_or_width_atr", 0.43)
            b = [brd.get((day, hm)) for hm in x.hm]
            v = c["rv"] if c["rv"] == c["rv"] else 0.14
            close = x.close[len(x) - 1] if x.hm[len(x) - 1] <= "15:15" else x.close[x.hm <= "15:15"].iloc[-1]
            for hm in ("09:30", "09:45", "10:00"):
                j = np.where(x.hm == hm)[0]
                if len(j) and b[j[0]] is not None:
                    wr, wu = b[j[0]]
                    diag.append({"index": name, "day": day, "hm": hm, "wret": wr, "wup": wu,
                                 "idx_ret": (x.close[j[0]] / o - 1) * 100, "rest": (close / x.close[j[0]] - 1) * 100})

            def add(i, side, sl, setup, **kw):
                up = side == "CE"
                cl = x.close[i]
                risk = (cl - sl) if up else (sl - cl)
                a = x.atr[i]
                if risk <= 0 or risk > 2.5 * a or risk < 0.5 * a or risk < 0.12 / 100 * cl:
                    return
                for rr in (2.0, 3.0, 4.0):
                    tg = cl + rr * risk if up else cl - rr * risk
                    ex, et, res = walk(x, i, up, sl, tg)
                    t = {"side": side, "day": day, "time": x.hm[i], "exit_time": et, "entry": cl, "exit": ex}
                    fair, prem, dte = IF.price(t, name, IF.LOT[name], v, "fair")
                    harsh, _, _ = IF.price(t, name, IF.LOT[name], v, "harsh")
                    bb = b[i]
                    sg = 1 if up else -1
                    rows.append({"index": name, "day": day, "year": day.year, "setup": setup, "side": side,
                                 "time": x.hm[i], "rr": rr, "result": res, "fair": fair, "harsh": harsh, "dte": dte,
                                 "wret": bb[0] * sg if bb is not None else np.nan,
                                 "wup": (bb[1] if up else 1 - bb[1]) if bb is not None else np.nan,
                                 "htf": int(np.sign(x.ema60[i] - x.ema150[i])) * sg, "wide": wide, **kw})

            for side in ("CE", "PE"):
                up = side == "CE"
                sg = 1 if up else -1
                # 2. live index signal: first close beyond the 09:15-09:30 range, EMA20/50, to 10:00, SL prev candle
                brk = np.where(~pre & ((x.close > hi) if up else (x.close < lo)))[0]
                if len(brk):
                    for i in range(brk[0], min(brk[0] + 3, len(x))):
                        if x.hm[i] > "10:00":
                            break
                        if ((x.close[i] > hi) if up else (x.close[i] < lo)) and (x.ema20[i] - x.ema50[i]) * sg > 0:
                            add(i, side, x.low[i - 1] if up else x.high[i - 1], "LIVE")
                            break
                # 3. breadth-led: heavyweights strongly one way, index EMA agreeing, 09:35-10:30
                for th in (0.7, 0.8):
                    for i in range(3, len(x)):
                        if x.hm[i] < "09:35" or x.hm[i] > "10:30" or b[i] is None:
                            continue
                        share = b[i][1] if up else 1 - b[i][1]
                        if share >= th and b[i][0] * sg >= 0.3 and (x.ema20[i] - x.ema50[i]) * sg > 0:
                            sl = x.low[i - 3:i + 1].min() if up else x.high[i - 3:i + 1].max()
                            add(i, side, sl, f"LEAD{int(th * 100)}")
                            break
                # 4. catch-up: heavyweights ahead of the index by X%, index trend agreeing, 09:45-11:00
                for gapx in (0.15, 0.3):
                    for i in range(3, len(x)):
                        if x.hm[i] < "09:45" or x.hm[i] > "11:00" or b[i] is None:
                            continue
                        lead = (b[i][0] - (x.close[i] / o - 1) * 100) * sg
                        if lead >= gapx and b[i][0] * sg > 0 and (x.ema20[i] - x.ema50[i]) * sg > 0:
                            sl = x.low[i - 3:i + 1].min() if up else x.high[i - 3:i + 1].max()
                            add(i, side, sl, f"CATCHUP{gapx:g}")
                            break
        print(f"  {name}: {sum(r['index'] == name for r in rows)} trade rows")
    T = pd.DataFrame(rows)
    D = pd.DataFrame(diag)
    with pd.ExcelWriter(OUT) as xw:
        T.to_excel(xw, sheet_name="trades", index=False)
        D.to_excel(xw, sheet_name="diagnostic", index=False)

    print("\n1. DOES BREADTH LEAD? share of days the index moves the breadth's way from that time to 15:15")
    for (name, hm), g in D.groupby(["index", "hm"]):
        g = g[g.wret.abs() > 0]
        for lab, m in (("all", g.wret.abs() >= 0), ("wup>=0.7 or <=0.3", (g.wup >= 0.7) | (g.wup <= 0.3)),
                       ("|wret|>=0.5%", g.wret.abs() >= 0.5), ("heavy ahead of index by 0.2%+",
                                                              (g.wret - g.idx_ret) * np.sign(g.wret) >= 0.2)):
            h = g[m]
            if len(h):
                same = (np.sign(h.rest) == np.sign(h.wret)).mean() * 100
                mv = (h.rest * np.sign(h.wret)).mean()
                print(f"  {name:9s} {hm} {lab:30s} n{len(h):4d}  same way {same:3.0f}%  avg move {mv:+.2f}%")

    print("\n2-4. STRATEGIES (ATM option, 1 lot, after costs)")
    for (setup, rr), g in T.groupby(["setup", "rr"]):
        print(summary(g, f"{setup} {rr:g}R"))
        if setup == "LIVE" and rr == 4.0:
            base = g[(g.htf > 0) & g.wide]
            print(summary(base, "  LIVE now (15-min trend + wide range)"))
            for lab, m in (("+ breadth agrees (wret>0)", base.wret > 0), ("+ wret >= 0.2%", base.wret >= 0.2),
                           ("+ wup >= 0.6", base.wup >= 0.6), ("+ wup >= 0.7", base.wup >= 0.7),
                           ("+ breadth against (wret<0)", base.wret < 0)):
                print(summary(base[m], f"  {lab}"))
            for lab, m in (("LIVE (trend only) + wup >= 0.7", (g.htf > 0) & (g.wup >= 0.7)),
                           ("LIVE (no filters) + wup >= 0.7", g.wup >= 0.7)):
                print(summary(g[m], f"  {lab}"))
        if setup != "LIVE":
            print(summary(g[g.htf > 0], f"  {setup} {rr:g}R + 15-min trend"))


if __name__ == "__main__":
    main()
