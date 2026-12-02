"""Short-term equity research (long only, delivery, 1 day - 2 weeks), data from 1 Jan 2024 only.

Tests documented short-term effects as real portfolios (fixed number of slots, equal money per slot,
daily mark-to-market, costs on every buy and sell):
  REV   - short-term reversal: buy the stocks that fell most in 3/5 days (optionally only in long uptrends)
  RSI2  - deep pullback in an uptrend (RSI(2) very low, close above 200-day average), Connors exit
  IBS   - close near the day's low in an uptrend, sell on first close above the prior day's high
  VOL   - volume shock (earnings-style jump on 3x/5x volume, strong close) and drift for 5/10 days
  ETF   - same pullback rules and turn-of-month on index ETFs (NIFTYBEES, BANKBEES, JUNIORBEES, MID150BEES)
Pick on Jan 2024 - Jun 2025 (train), check on Jul 2025 - today (test). Stocks: 0.30% cost per round trip,
ETFs 0.10%. "Close" entries assume buying at about 3:20 pm at the closing price.
Note: today's stock list is used (delisted stocks missing). Output: data/short_research.xlsx/.txt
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

FROM, START, SPLIT = "2023-01-01", "2024-01-01", "2025-07-01"
COST_STK, COST_ETF = 0.003, 0.001
ETFS = ("NIFTYBEES", "BANKBEES", "JUNIORBEES", "MID150BEES")
OUT = config.DATA_DIR / "short_research.xlsx"


def daily(api, key: str, end: date) -> pd.DataFrame:
    from raking.upstox import candles_df, q
    d = candles_df(api._get(f"/v3/historical-candle/{q(key)}/days/1/{end:%Y-%m-%d}/{FROM}"))
    d["date"] = d["ts"].astype(str).str[:10]
    return d.drop_duplicates("date").set_index("date")


def etf_keys(api) -> dict:
    from raking.upstox import INSTRUMENT_URL
    r = api.s.get(INSTRUMENT_URL.format(ex="NSE"), timeout=120)
    r.raise_for_status()
    rows = json.load(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(r.content)), encoding="utf-8"))
    return {x["trading_symbol"]: x["instrument_key"] for x in rows
            if x.get("segment") == "NSE_EQ" and x.get("trading_symbol") in ETFS}


def rsi2(C: pd.DataFrame) -> pd.DataFrame:
    ch = C.diff()
    up = ch.clip(lower=0).ewm(alpha=0.5, adjust=False).mean()
    dn = (-ch.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


class Panel:
    def __init__(self, frames: dict, index: pd.Index):
        f = lambda k: pd.DataFrame({s: d[k] for s, d in frames.items()}).reindex(index).astype(float)
        self.O, self.H, self.L, self.C, self.V = (f(k) for k in ("open", "high", "low", "close", "volume"))
        for X in (self.O, self.H, self.L, self.C):
            X[X <= 0] = np.nan
        self.Cf = self.C.ffill()
        C = self.C
        self.sma5, self.sma50, self.sma200 = (C.rolling(n, min_periods=n).mean() for n in (5, 50, 200))
        turn = (C * self.V).rolling(20).mean() / 1e7
        self.liq25 = (turn >= 25) & (C >= 50)
        self.liq10 = (turn >= 10) & (C >= 50)
        self.top200 = (turn.where(C >= 50).rank(axis=1, ascending=False) <= 200)
        self.rsi = rsi2(C)
        rng = (self.H - self.L).replace(0, np.nan)
        self.ibs = (C - self.L) / rng
        self.vmult = self.V / self.V.rolling(50).mean().shift(1)
        self.ret = {n: C / C.shift(n) - 1 for n in (1, 3, 5)}
        self.dates = list(index)
        self.a = {k: getattr(self, k).values for k in ("O", "H", "L", "C", "Cf", "sma5")}


def exits(p: Panel, j: int, e: int, rule: str, hold: int, at_open: bool) -> tuple[int, float]:
    """Exit index and price (close of exit day). Close entries check from e+1, open entries from e."""
    n, C, H, s5 = len(p.dates), p.a["C"][:, j], p.a["H"][:, j], p.a["sma5"][:, j]
    first = e if at_open else e + 1
    last = min((e + hold - 1) if at_open else (e + hold), n - 1)
    for k in range(first, last + 1):
        c = C[k]
        if np.isnan(c):
            continue
        if rule == "sma5" and c > s5[k]:
            return k, c
        if rule == "phigh" and k >= 1 and c > H[k - 1]:
            return k, c
    k = max(last, first) if last >= first else first
    k = min(k, n - 1)
    return k, p.a["Cf"][k, j]


def candidates(p: Panel, sig: pd.DataFrame, prio: pd.DataFrame, rule: str, hold: int, at_open: bool,
               top: int = 20) -> list:
    """(entry_idx, priority, col, entry_px, exit_idx, exit_px) for the best `top` signals per day."""
    out, n = [], len(p.dates)
    t0 = p.dates.index(next(d for d in p.dates if d >= START))
    S, P = sig.values, prio.values
    for i in range(t0, n - (1 if at_open else 0)):
        js = np.flatnonzero(S[i])
        if not len(js):
            continue
        js = js[np.argsort(P[i, js])][:top]
        for j in js:
            e = i + 1 if at_open else i
            px = p.a["O"][e, j] if at_open else p.a["C"][i, j]
            if not px or np.isnan(px):
                continue
            k, xp = exits(p, j, e, rule, hold, at_open)
            if np.isnan(xp):
                continue
            out.append((e, float(P[i, j]), int(j), float(px), k, float(xp)))
    return out


def simulate(p: Panel, cands: list, slots: int, cost: float, at_open: bool) -> tuple[np.ndarray, list]:
    n, Cf = len(p.dates), p.a["Cf"]
    by = {}
    for c in sorted(cands, key=lambda x: (x[0], x[1])):
        by.setdefault(c[0], []).append(c)
    t0 = p.dates.index(next(d for d in p.dates if d >= START))
    cash, pos, eq, rets = 1.0, [], np.full(n, np.nan), []
    half = cost / 2

    def do_exits(t):
        nonlocal cash, pos
        keep = []
        for q in pos:
            if q["x"] == t:
                cash += q["sh"] * q["xp"] * (1 - half)
                rets.append(q["xp"] * (1 - half) * (1 - half) / q["px"] - 1)
            else:
                keep.append(q)
        pos = keep

    def do_entries(t):
        nonlocal cash
        if t not in by:
            return
        held = {q["j"] for q in pos}
        val = cash + sum(q["sh"] * Cf[t, q["j"]] for q in pos)
        for e, _, j, px, x, xp in by[t]:
            if len(pos) >= slots:
                break
            if j in held:
                continue
            alloc = min(val / slots, cash)
            if alloc <= 1e-9:
                break
            cash -= alloc
            pos.append({"j": j, "sh": alloc * (1 - half) / px, "px": px, "x": x, "xp": xp})
            held.add(j)

    for t in range(t0, n):
        if at_open:
            do_entries(t)
            do_exits(t)
        else:
            do_exits(t)
            do_entries(t)
        eq[t] = cash + sum(q["sh"] * Cf[t, q["j"]] for q in pos)
    return eq, rets


def window_stats(eq: np.ndarray, dates: list, a: str, b: str | None) -> dict:
    s = pd.Series(eq, index=dates).dropna()
    s = s[(s.index >= a) & ((s.index < b) if b else True)]
    if len(s) < 20:
        return {"CAGR": np.nan, "DD": np.nan, "Sharpe": np.nan}
    r = s.pct_change().dropna()
    yrs = len(s) / 248
    return {"CAGR": round(((s.iloc[-1] / s.iloc[0]) ** (1 / yrs) - 1) * 100, 1),
            "DD": round(((s / s.cummax()) - 1).min() * 100, 1),
            "Sharpe": round(r.mean() / (r.std() or 1) * np.sqrt(248), 2)}


def run(p, name, params, sig, prio, rule, hold, slots, cost, at_open):
    eq, rets = simulate(p, candidates(p, sig, prio, rule, hold, at_open), slots, cost, at_open)
    tr, te, al = (window_stats(eq, p.dates, a, b) for a, b in ((START, SPLIT), (SPLIT, None), (START, None)))
    r = np.array(rets) if rets else np.array([0.0])
    return {"Family": name, **params, "Slots": slots, "Entry": "next open" if at_open else "close",
            "Trades": len(rets), "Win %": round((r > 0).mean() * 100, 1), "Avg net %": round(r.mean() * 100, 2),
            "CAGR %": al["CAGR"], "Max DD %": al["DD"], "Sharpe": al["Sharpe"],
            "Train CAGR %": tr["CAGR"], "Train DD %": tr["DD"], "Train Sharpe": tr["Sharpe"],
            "Test CAGR %": te["CAGR"], "Test DD %": te["DD"], "Test Sharpe": te["Sharpe"]}


def stock_tests(p: Panel, nifty_up: pd.Series) -> list:
    res = []
    up200 = p.C > p.sma200
    R = lambda **k: k
    for L, trend, uni, (rule, hold), slots, reg in product((3, 5), (True, False), ("liq25", "top200"),
                                                         (("time", 5), ("sma5", 10)), (5, 10), (True, False)):
        sig = getattr(p, uni) & (p.ret[L] < -0.05)
        sig &= up200 if trend else True
        if reg:
            sig = sig & nifty_up.values[:, None]
        res.append(run(p, "REV", R(Rule=f"{L}d drop>5%" + (" in uptrend" if trend else ""), Universe=uni,
                                   Exit=f"{rule}/{hold}d", Regime=reg), sig.fillna(False), p.ret[L],
                       rule, hold, slots, COST_STK, False))
    for thr, uni, (rule, hold), slots, reg in product((5, 10), ("liq25", "top200"), (("sma5", 10), ("time", 5)),
                                                      (5, 10), (True, False)):
        sig = getattr(p, uni) & up200 & (p.rsi < thr)
        if reg:
            sig = sig & nifty_up.values[:, None]
        res.append(run(p, "RSI2", R(Rule=f"RSI2<{thr} above SMA200", Universe=uni, Exit=f"{rule}/{hold}d",
                                    Regime=reg), sig.fillna(False), p.rsi, rule, hold, slots, COST_STK, False))
    for thr, uni, (rule, hold), slots, reg in product((0.1, 0.2), ("liq25", "top200"), (("phigh", 5), ("time", 3)),
                                                      (5, 10), (True, False)):
        sig = getattr(p, uni) & up200 & (p.ibs < thr) & (p.ret[1] < -0.01)
        if reg:
            sig = sig & nifty_up.values[:, None]
        res.append(run(p, "IBS", R(Rule=f"IBS<{thr}, down day, above SMA200", Universe=uni,
                                   Exit=f"{rule}/{hold}d", Regime=reg), sig.fillna(False), p.ibs,
                       rule, hold, slots, COST_STK, False))
    for vm, rmin, hold, slots, reg in product((3, 5), (0.04, 0.08), (5, 10), (5, 10), (True, False)):
        sig = p.liq10 & (p.vmult > vm) & (p.ret[1] > rmin) & (p.ibs > 0.7) & (p.C > p.sma50)
        if reg:
            sig = sig & nifty_up.values[:, None]
        res.append(run(p, "VOL", R(Rule=f"vol>{vm}x, day>+{int(rmin * 100)}%, strong close", Universe="liq10",
                                   Exit=f"time/{hold}d", Regime=reg), sig.fillna(False), -p.vmult,
                       "time", hold, slots, COST_STK, True))
    return res


def etf_tests(e: Panel) -> list:
    res, cols = [], list(e.C.columns)
    up200 = e.C > e.sma200
    for thr, filt, rule in product((5, 10, 20), (True, False), ("sma5", "phigh")):
        sig = (e.rsi < thr) & (up200 if filt else True)
        res.append(run(e, "ETF", {"Rule": f"RSI2<{thr}" + (" above SMA200" if filt else ""), "Universe": "+".join(cols),
                                  "Exit": f"{rule}/10d", "Regime": False}, sig.fillna(False), e.rsi,
                       rule, 10, len(cols), COST_ETF, False))
    # turn of month: buy close k days before month end, sell close of day d of the new month
    month = pd.Series([d[:7] for d in e.dates], index=e.dates)
    pos_from_end = month.groupby(month).cumcount(ascending=False)  # 0 = last day of month
    for k, d in product((1, 2, 3, 4), (1, 3, 5)):
        sig = pd.DataFrame(np.repeat((pos_from_end.values == k - 1)[:, None], len(cols), 1),
                           index=e.C.index, columns=cols)
        res.append(run(e, "ETF-TOM", {"Rule": f"buy {k} day(s) before month end", "Universe": "+".join(cols),
                                      "Exit": f"time/{k - 1 + d}d (day {d} of new month)", "Regime": False},
                       sig & e.C.notna(), -e.ret[1], "time", k - 1 + d, len(cols), COST_ETF, False))
    return res


def main() -> None:
    from raking.upstox import Upstox, UpstoxError
    from run_swing_research import equities
    api = Upstox()
    api.min_gap = 0.2
    end = date.today() - timedelta(days=1)
    nf = daily(api, config.INDICES["NIFTY"]["spot_key"], end)["close"]
    idx = nf.index
    frames = {}
    for sym, key in equities(api):
        try:
            d = daily(api, key, end)
        except UpstoxError:
            continue
        if len(d) > 220 and (d["close"] * d["volume"]).tail(260).mean() >= 5e7:
            frames[sym] = d
    efr = {}
    for sym, key in etf_keys(api).items():
        try:
            efr[sym] = daily(api, key, end)
        except UpstoxError:
            pass
    print(f"Stocks loaded: {len(frames)}, ETFs: {sorted(efr)}")
    p = Panel(frames, idx)
    nifty_up = (nf > nf.rolling(50).mean()).reindex(idx).fillna(False)
    res = stock_tests(p, nifty_up)
    if efr:
        res += etf_tests(Panel(efr, idx))
    df = pd.DataFrame(res)
    bench = {}
    for name, a, b in (("all", START, None), ("train", START, SPLIT), ("test", SPLIT, None)):
        bench[name] = window_stats(nf.values, list(idx), a, b)
    df.to_excel(OUT, index=False)
    pd.set_option("display.width", 300)
    pd.set_option("display.max_colwidth", 45)
    print(f"Period {START} to {idx[-1]}. Train {START} - {SPLIT}, test {SPLIT} - {idx[-1]}. "
          f"Cost: stocks {COST_STK * 100:.2f}%, ETFs {COST_ETF * 100:.2f}% per round trip. Settings: {len(df)}")
    print(f"Nifty 50 buy & hold: all CAGR {bench['all']['CAGR']}% DD {bench['all']['DD']}% | "
          f"train {bench['train']['CAGR']}% | test {bench['test']['CAGR']}% (DD {bench['test']['DD']}%)")
    cols = ["Family", "Rule", "Universe", "Exit", "Regime", "Slots", "Trades", "Win %", "Avg net %", "CAGR %",
            "Max DD %", "Sharpe", "Train CAGR %", "Train Sharpe", "Test CAGR %", "Test DD %", "Test Sharpe"]
    for fam in df["Family"].unique():
        g = df[(df["Family"] == fam) & (df["Trades"] >= 30)].sort_values("Train Sharpe", ascending=False)
        print(f"\n{fam} - top 5 picked on TRAIN Sharpe (then test check):")
        print(g[cols].head(5).to_string(index=False) if len(g) else "  none")
    ok = df[(df["Trades"] >= 40) & (df["Train CAGR %"] >= bench["train"]["CAGR"] + 5)
            & (df["Test CAGR %"] >= bench["test"]["CAGR"] + 5) & (df["Max DD %"] >= -20)]
    print(f"\nROBUST: beat Nifty by 5%+ a year in BOTH train and test, max DD better than -20%: {len(ok)}")
    print(ok.sort_values("Sharpe", ascending=False)[cols].head(15).to_string(index=False) if len(ok) else "  none")
    # robustness of the best stock settings: next-open entry and 1.5x costs
    best = ok[ok["Family"].isin(["REV", "RSI2", "IBS"])].sort_values("Sharpe", ascending=False).head(3)
    if len(best):
        print("\nStress test of the best 3 (same rules, next-day open entry / costs x1.5):")
        for _, b in best.iterrows():
            print(f"  {b['Family']} | {b['Rule']} | {b['Universe']} | {b['Exit']} | regime {b['Regime']} | "
                  f"slots {b['Slots']}: base CAGR {b['CAGR %']}%, Sharpe {b['Sharpe']}")
            sig, prio, rule, hold = rebuild(p, nifty_up, b)
            for lab, cost, ao in (("next open", COST_STK, True), ("cost x1.5", COST_STK * 1.5, False)):
                r = run(p, b["Family"], {}, sig, prio, rule, hold, int(b["Slots"]), cost, ao)
                print(f"     {lab}: CAGR {r['CAGR %']}%, DD {r['Max DD %']}%, Sharpe {r['Sharpe']}, "
                      f"test CAGR {r['Test CAGR %']}%")


def rebuild(p: Panel, nifty_up: pd.Series, b) -> tuple:
    up200 = p.C > p.sma200
    uni = getattr(p, b["Universe"])
    rule, hold = b["Exit"].split("/")
    hold = int(hold.rstrip("d"))
    rl = b["Rule"]
    if b["Family"] == "REV":
        L = int(rl[0])
        sig, prio = uni & (p.ret[L] < -0.05) & (up200 if "uptrend" in rl else True), p.ret[L]
    elif b["Family"] == "RSI2":
        sig, prio = uni & up200 & (p.rsi < int(rl.split("<")[1].split()[0])), p.rsi
    else:
        sig, prio = uni & up200 & (p.ibs < float(rl.split("<")[1].split(",")[0])) & (p.ret[1] < -0.01), p.ibs
    if b["Regime"]:
        sig = sig & nifty_up.values[:, None]
    return sig.fillna(False), prio, rule, hold


if __name__ == "__main__":
    main()
