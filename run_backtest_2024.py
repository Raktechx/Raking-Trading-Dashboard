"""Price-only backtest from 1 Jan 2024 (free Upstox data) -> data/backtest_2024_report.xlsx

Indexes (Nifty 50, Bank Nifty, Sensex): 5-min SPOT candles (index has no volume, so
the VWAP and volume checks are skipped). Stocks (all current F&O stocks): 5-min
EQUITY candles (VWAP + volume checks included). Option OI rules and the 80+ grade
cannot be tested without Upstox Plus, so this measures the price part of the strategy.

  python run_backtest_2024.py            # full run (first time ~30-60 min, then cached)
  python run_backtest_2024.py selftest   # offline check on random data
The token is read from .env by the existing code and is never printed.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from raking import config

START = date(2024, 1, 1)
OUT = config.DATA_DIR / "backtest_2024_report.xlsx"
CACHE = config.CACHE_DIR / "bt2024"
COST_R = 0.10

BASE = dict(rr=2.0, last_entry="15:00", exit_at="15:15", max_atr=2.0, window=3,
            stock_sl=(0.35, 0.8), nifty_filter=True, vwap=True, vol=True, idx_day_max=50,
            stk_day_max=50, htf=True, min_atr=0.6, min_pct=0.15, max_break=3.0, sides=("CE", "PE"))
VARIANTS = {
    "Current rules": {},
    "Target 1.5R": dict(rr=1.5),
    "Target 3R": dict(rr=3.0),
    "No entry after 13:00": dict(last_entry="13:00"),
    "No entry after 11:30": dict(last_entry="11:30"),
    "CE (calls) only": dict(sides=("CE",)),
    "No volume check": dict(vol=False),
    "Wider stock SL 0.35-1.2%": dict(stock_sl=(0.35, 1.2)),
    "No 15-min trend filter": dict(htf=False),
    "Max 2 trades a day (old rule)": dict(idx_day_max=2, stk_day_max=2),
    "Index skip 10-12": dict(idx_skip=("10:00", "12:00")),
    "No FinNifty": dict(drop=("FINNIFTY",)),
    "COMBINED: 3R + idx skip 10-12 + no FinNifty": dict(rr=3.0, idx_skip=("10:00", "12:00"), drop=("FINNIFTY",)),
    "COMBINED + PE only": dict(rr=3.0, idx_skip=("10:00", "12:00"), drop=("FINNIFTY",), sides=("PE",)),
    "COMBINED + stocks before 11:30": dict(rr=3.0, idx_skip=("10:00", "12:00"), drop=("FINNIFTY",), stk_last="11:30"),
    "COMBINED indexes only": dict(rr=3.0, idx_skip=("10:00", "12:00"), drop=("FINNIFTY",), no_stocks=True),
}


# ------------------------------------------------------------------ data
def month_ranges(start: date, end: date):
    cur = start
    while cur <= end:
        nxt = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
        yield cur, min(end, nxt - timedelta(days=1))
        cur = nxt


def load(api, key: str, name: str, end: date) -> pd.DataFrame:
    from raking.upstox import candles_df, q, UpstoxError  # noqa
    CACHE.mkdir(parents=True, exist_ok=True)
    parts = []
    for s, e in month_ranges(START - timedelta(days=10), end):
        p = CACHE / f"{name}_{s:%Y%m}.csv"
        if p.exists() and e < date.today() - timedelta(days=1):
            df = pd.read_csv(p)
        else:
            try:
                df = candles_df(api._get(f"/v3/historical-candle/{q(key)}/minutes/5/{e:%Y-%m-%d}/{s:%Y-%m-%d}"))
            except UpstoxError as err:
                print(f"  {name} {s:%Y-%m}: skipped ({str(err)[:60]})")
                continue
            df.to_csv(p, index=False)
        if len(df):
            parts.append(df)
    if not parts:
        return pd.DataFrame()
    df = pd.concat(parts)
    df["ts"] = pd.to_datetime(df["ts"], utc=True).dt.tz_convert(config.TZ)
    return df.sort_values("ts").drop_duplicates("ts").reset_index(drop=True)


# ------------------------------------------------------------------ indicators
def prep(df: pd.DataFrame, has_vol: bool) -> pd.DataFrame:
    df = df.copy()
    df["day"] = df["ts"].dt.date
    df["hm"] = df["ts"].dt.strftime("%H:%M")
    df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
    df["ema50"] = df["close"].ewm(span=50, adjust=False).mean()
    df["ema60"] = df["close"].ewm(span=60, adjust=False).mean()
    df["ema150"] = df["close"].ewm(span=150, adjust=False).mean()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - df["close"].shift()).abs(),
                    (df["low"] - df["close"].shift()).abs()], axis=1).max(axis=1)
    df["atr"] = tr.rolling(14).mean()
    if has_vol:
        tp = (df["high"] + df["low"] + df["close"]) / 3
        g = df.groupby("day")
        df["vwap"] = (tp * df["volume"]).groupby(df["day"]).cumsum() / g["volume"].cumsum().replace(0, np.nan)
        df["vavg"] = df["volume"].shift().rolling(20).mean()
    return df


def signals(df: pd.DataFrame, name: str, kind: str, cfg: dict, trend: dict | None) -> list[dict]:
    """One candidate trade per break direction per day (strategy rules, price part)."""
    out = []
    has_vol = "vwap" in df
    cols = ["hm", "open", "high", "low", "close", "ema20", "ema50", "ema60", "ema150", "atr", "ts"] + (["vwap", "volume", "vavg"] if has_vol else [])
    for day, d in df.groupby("day"):
        a = {c: d[c].to_numpy() for c in cols}
        n = len(d)
        pre = a["hm"] < "09:30"
        if pre.sum() < 3:
            continue
        hi, lo = a["high"][pre].max(), a["low"][pre].min()
        post = ~pre
        for side in cfg["sides"]:
            up = side == "CE"
            brk = np.where(post & ((a["close"] > hi) if up else (a["close"] < lo)))[0]
            if not len(brk):
                continue
            fb = brk[0]
            for i in range(fb, min(fb + cfg["window"], n)):
                if a["hm"][i] > cfg["last_entry"]:
                    break
                if kind == "Index" and cfg.get("idx_skip") and cfg["idx_skip"][0] <= a["hm"][i] < cfg["idx_skip"][1]:
                    continue
                if kind == "Stock" and cfg.get("stk_last") and a["hm"][i] > cfg["stk_last"]:
                    break
                cl = a["close"][i]
                if not ((cl > hi) if up else (cl < lo)):
                    continue
                if not ((a["ema20"][i] > a["ema50"][i]) if up else (a["ema20"][i] < a["ema50"][i])):
                    continue
                if cfg["htf"] and not ((a["ema60"][i] > a["ema150"][i]) if up else (a["ema60"][i] < a["ema150"][i])):
                    continue
                if kind == "Stock" and abs(cl / (hi if up else lo) - 1) * 100 > cfg["max_break"]:
                    continue
                if has_vol and cfg["vwap"] and not ((cl > a["vwap"][i]) if up else (cl < a["vwap"][i])):
                    continue
                if has_vol and cfg["vol"] and not (a["volume"][i] > np.nan_to_num(a["vavg"][i])):
                    continue
                if kind == "Stock" and cfg["nifty_filter"] and trend is not None:
                    t = trend.get(a["ts"][i])
                    if t is None or (t > 0) != up:
                        continue
                entry = cl
                sl = a["low"][i - 1] if up else a["high"][i - 1]
                risk = (entry - sl) if up else (sl - entry)
                atr = a["atr"][i]
                if risk <= 0 or (atr == atr and risk > cfg["max_atr"] * atr):
                    continue
                if kind == "Index" and (risk < cfg["min_pct"] / 100 * entry or (atr == atr and risk < cfg["min_atr"] * atr)):
                    continue
                if kind == "Stock" and not (cfg["stock_sl"][0] <= risk / entry * 100 <= cfg["stock_sl"][1]):
                    continue
                tg = entry + cfg["rr"] * risk if up else entry - cfg["rr"] * risk
                res, ex, et = "TIME", a["close"][-1], a["hm"][-1]
                for j in range(i + 1, n):
                    if (a["low"][j] <= sl) if up else (a["high"][j] >= sl):
                        res, ex, et = "SL", sl, a["hm"][j]; break
                    if (a["high"][j] >= tg) if up else (a["low"][j] <= tg):
                        res, ex, et = "TP", tg, a["hm"][j]; break
                    if a["hm"][j] >= cfg["exit_at"]:
                        res, ex, et = "TIME", a["close"][j], a["hm"][j]; break
                r_mult = ((ex - entry) if up else (entry - ex)) / risk - COST_R
                out.append({"day": day, "time": a["hm"][i], "instrument": name, "type": kind, "side": side,
                            "entry": round(float(entry), 2), "sl": round(float(sl), 2), "target": round(float(tg), 2),
                            "exit": round(float(ex), 2), "exit_time": et, "result": res, "R": round(float(r_mult), 3),
                            "sl_pct": round(float(risk / entry * 100), 3)})
                break
    return out


def apply_limits(t: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    if t.empty:
        return t
    t = t.sort_values(["day", "time"])
    keep = []
    for (day, kind), g in t.groupby(["day", "type"]):
        cap = cfg["idx_day_max"] if kind == "Index" else cfg["stk_day_max"]
        keep.append(g.head(cap))
    return pd.concat(keep).reset_index(drop=True)


def stats(t: pd.DataFrame) -> dict:
    if t.empty:
        return {"Trades": 0}
    r = t["R"]
    eq = r.cumsum()
    loss = -r[r <= 0].sum()
    return {"Trades": len(r), "Win %": round((r > 0).mean() * 100, 1), "Total R": round(r.sum(), 1),
            "Avg R": round(r.mean(), 3), "Profit factor": round(r[r > 0].sum() / loss, 2) if loss else None,
            "Max drawdown R": round(float((eq - eq.cummax()).min()), 1)}


def table(t: pd.DataFrame, by) -> pd.DataFrame:
    rows = [{**({by: k} if isinstance(by, str) else dict(zip(by, k))), **stats(g)} for k, g in t.groupby(by)]
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ main
def run(series: dict, trend: dict) -> tuple[dict, dict]:
    results, tables = {}, {}
    for vname, over in VARIANTS.items():
        cfg = {**BASE, **over}
        rows = []
        for (name, kind), df in series.items():
            if name in cfg.get("drop", ()) or (kind == "Stock" and cfg.get("no_stocks")):
                continue
            rows += signals(df, name, kind, cfg, trend)
        t = apply_limits(pd.DataFrame(rows), cfg)
        results[vname] = t
        print(f"  {vname}: {stats(t)}")
        if len(t):
            y = pd.to_datetime(t["day"]).dt.year
            for (yr, kind), g in t.groupby([y, t["type"]]):
                print(f"      {yr} {kind}: {stats(g)}")
    return results, tables


def save(results: dict, path: Path) -> None:
    base = results["Current rules"]
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        pd.DataFrame([{"Variant": k, **stats(v)} for k, v in results.items()]).to_excel(xw, sheet_name="Variants", index=False)
        vy = []
        for k, v in results.items():
            if len(v):
                yy = pd.to_datetime(v["day"]).dt.year
                vy += [{"Variant": k, "Year": yr, "Type": kd, **stats(g)} for (yr, kd), g in v.groupby([yy, v["type"]])]
        pd.DataFrame(vy).to_excel(xw, sheet_name="Variants by year", index=False)
        if base.empty:
            return
        b = base.copy()
        b["year"] = pd.to_datetime(b["day"]).dt.year
        b["month"] = pd.to_datetime(b["day"]).dt.strftime("%Y-%m")
        b["hour"] = b["time"].str[:2] + ":00"
        pd.DataFrame([{"Group": "All", **stats(b)}] + [{"Group": k, **stats(g)} for k, g in b.groupby("type")]
                     ).to_excel(xw, sheet_name="Summary", index=False)
        table(b, ["type", "year"]).to_excel(xw, sheet_name="By year", index=False)
        table(b, "instrument").sort_values("Total R").to_excel(xw, sheet_name="By instrument", index=False)
        table(b, ["type", "side"]).to_excel(xw, sheet_name="By side", index=False)
        table(b, ["type", "hour"]).to_excel(xw, sheet_name="By hour", index=False)
        table(b, "month").to_excel(xw, sheet_name="By month", index=False)
        b.drop(columns=["year", "month", "hour"]).to_excel(xw, sheet_name="Trades", index=False)


def selftest() -> None:
    rng = np.random.default_rng(1)
    series, trend = {}, {}
    for name, kind in (("NIFTY", "Index"), ("ABC", "Stock")):
        frames = []
        for d in pd.bdate_range("2024-01-01", periods=40):
            ts = pd.date_range(f"{d:%Y-%m-%d} 09:15", periods=75, freq="5min", tz=config.TZ)
            c = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, 75)))
            frames.append(pd.DataFrame({"ts": ts, "open": c, "high": c * 1.002, "low": c * 0.998,
                                        "close": c, "volume": rng.integers(1, 100, 75), "oi": 0}))
        df = pd.concat(frames)
        series[(name, kind)] = prep(df, kind == "Stock")
    n = series[("NIFTY", "Index")]
    trend.update(dict(zip(n["ts"], np.sign(n["ema20"] - n["ema50"]))))
    results, _ = run(series, trend)
    out = config.DATA_DIR / "selftest_bt2024.xlsx"
    save(results, out)
    print("selftest OK ->", out)


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        return selftest()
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
    print(f"Stocks: {len(stocks)} F&O stocks (downloads are cached, safe to stop and re-run)")
    for k, row in enumerate(stocks.to_dict("records"), 1):
        sym = row["underlying_symbol"]
        print(f"  [{k}/{len(stocks)}] {sym}")
        df = load(api, row["underlying_key"], f"eq_{sym}", end)
        if len(df) > 100:
            series[(sym, "Stock")] = prep(df, has_vol=True)
    print("Running backtest variants...")
    results, _ = run(series, trend)
    save(results, OUT)
    print("\nReport saved:", OUT)


if __name__ == "__main__":
    main()
