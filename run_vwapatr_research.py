"""Check of the 'VWAP + ATR Volatility Breakout' README strategy (option BUYING only), 2020 - today.
Rules as written: ORB = 09:15-09:30 range, entry 09:30-14:15 on a 5-min close above ORB high + VWAP + EMA20
(CE) or below ORB low + VWAP + EMA20 (PE), stocks need volume > 1.3x 20-bar average, max 2 trades/symbol/day,
SL 1.2 ATR, breakeven lock (+0.1 ATR) after 1.2 ATR, target 3.2 ATR, exit 15:15, SL checked first in a bar.
Priced three ways: README delta proxy (+0.12 bonus, Rs 140), fair Black-Scholes ATM option, harsh option.
Swing: same idea on DAILY bars for cash equity (long only): close > 5-day high + 20-day VWAP + EMA20,
volume > 1.3x, SL 1.2 ATR, BE after 1R, target 3.2 ATR, max hold 5 or 10 days, 0.3% costs.
Upstox 5-min data starts Jan 2022; earlier months are skipped and reported. No orders, no token printed.
"""
from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd

import run_backtest_2024 as B
import run_optbuy_research as OB
import run_stockopt_research as SO
from raking import config

START = date(2020, 1, 1)
OUT = config.DATA_DIR / "vwapatr_research.xlsx"
TXT = config.DATA_DIR / "vwapatr_research.txt"
IDX = {"NIFTY": ("NSE_INDEX|Nifty 50", 65), "BANKNIFTY": ("NSE_INDEX|Nifty Bank", 30)}
LINES = []


def say(*a):
    s = " ".join(str(x) for x in a)
    print(s)
    LINES.append(s)


def weekly_expiry(d, name):
    if name == "BANKNIFTY" and d >= date(2024, 11, 20):
        return SO.expiry_for(d)                      # Bank Nifty weekly options stopped Nov 2024
    wd = 1 if d >= date(2025, 9, 1) else 3           # Nifty weekly: Tuesday from Sep 2025, Thursday before
    return d + timedelta(days=(wd - d.weekday()) % 7)


def opt_pnl(t, lot, rv, expiry):
    d, up = t["day"], t["side"] == "CE"
    s0, s1 = t["entry"], t["exit"]
    h0 = (15.5 - int(t["time"][:2]) - int(t["time"][3:]) / 60) / 6.25
    h1 = (15.5 - int(t["exit_time"][:2]) - int(t["exit_time"][3:]) / 60) / 6.25
    days = max(int(np.busday_count(d, expiry)), 0)
    st = SO.step(s0) if lot > 100 else (100 if s0 > 30000 else 50)
    k = round(s0 / st) * st
    out = {}
    for sc, (m0, m1, slip) in {"fair": (1.0, 1.0, 0.005), "harsh": (1.15, 1.0, 0.015)}.items():
        b = SO.bs(s0, k, (days + h0) / 252, max(rv * m0, 0.1), up)
        x = SO.bs(s1, k, (days + h1) / 252, max(rv * m1, 0.1), up)
        if b < 0.5:
            return None
        buy, sell = b * (1 + slip), x * (1 - slip)
        out[sc] = (sell - buy) * lot - OB.opt_charges(buy, sell, lot, d)
    return out


def intraday(df, name, lot, is_idx, rvd, exp_fn):
    rows = []
    for day, d in df.groupby("day"):
        if day < START or len(d) < 25:
            continue
        if is_idx:
            d = d.assign(vwap=((d.high + d.low + d.close) / 3).expanding().mean())
        hi, lo = d.high.iloc[:3].max(), d.low.iloc[:3].min()
        n, pos = 0, None
        for r in d.iloc[3:].itertuples():
            if pos is None:
                if not ("09:30" <= r.hm <= "14:15") or n >= 2 or not (r.atr > 0):
                    continue
                vol_ok = is_idx or (r.vavg > 0 and r.volume > 1.3 * r.vavg)
                side = "CE" if (r.close > hi and r.close > r.vwap and r.close > r.ema20 and vol_ok) else \
                       "PE" if (r.close < lo and r.close < r.vwap and r.close < r.ema20 and vol_ok) else None
                if side:
                    g = 1 if side == "CE" else -1
                    pos = dict(day=day, sym=name, side=side, time=r.hm, entry=r.close, atr=r.atr, g=g,
                               sl=r.close - g * 1.2 * r.atr, tp=r.close + g * 3.2 * r.atr, be=False)
                    n += 1
                continue
            g, ex, why = pos["g"], None, None
            if r.hm >= "15:15":
                ex, why = r.close, "EOD"
            elif (r.low <= pos["sl"]) if g == 1 else (r.high >= pos["sl"]):
                ex, why = pos["sl"], "BE" if pos["be"] else "SL"
            else:
                if not pos["be"] and ((r.high if g == 1 else -r.low) >= g * pos["entry"] + 1.2 * pos["atr"]):
                    pos["sl"], pos["be"] = pos["entry"] + g * 0.1 * pos["atr"], True
                if (r.high >= pos["tp"]) if g == 1 else (r.low <= pos["tp"]):
                    ex, why = pos["tp"], "TARGET"
            if ex is not None:
                pos.update(exit=ex, exit_time=r.hm, result=why)
                pts = g * (ex - pos["entry"])
                pos["README"] = pts * (0.58 if is_idx else 0.55) + (0.12 * pts if why == "TARGET" else 0)
                pos["README"] = pos["README"] * lot - 140
                o = opt_pnl(pos, lot, rvd.get(day, np.nan), exp_fn(day))
                if o and rvd.get(day, np.nan) == rvd.get(day, np.nan):
                    pos["fair"], pos["harsh"] = o["fair"], o["harsh"]
                    rows.append({k: v for k, v in pos.items() if k not in ("g", "be")})
                pos = None
                if why == "EOD":
                    break
    return rows


def rv_map(df):
    c = df.groupby("day").close.last()
    rv = (np.log(c / c.shift()).rolling(20).std() * math.sqrt(252)).shift()
    return rv.to_dict()


def show(T, label):
    if T.empty:
        say(f"\n== {label}: no trades")
        return
    T = T.assign(year=pd.to_datetime(T.day).dt.year)
    weeks = max((pd.to_datetime(T.day).max() - pd.to_datetime(T.day).min()).days / 7, 1)
    say(f"\n== {label}: {len(T)} trades ({len(T) / weeks:.1f}/week), {T.day.min()} to {T.day.max()}")
    for col in ("README", "fair", "harsh"):
        x = T[col]
        pf = x[x > 0].sum() / max(-x[x < 0].sum(), 1)
        by = T.groupby("year")[col].sum()
        say(f"  {col:6s} win {(x > 0).mean() * 100:4.0f}%  PF {pf:4.2f}  total Rs {x.sum():>11,.0f}  losing years "
            f"{(by < 0).sum()}/{len(by)}  | " + "  ".join(f"{y}:{v / 1000:+.0f}k" for y, v in by.items()))


def swing(api, end):
    from raking.upstox import candles_df, q
    say("\n\n######## SWING EQUITY (daily bars, long only, Rs 1,00,000 per trade, 0.3% costs)")
    rows = []
    for r in api.fno_stock_futures(date.today()).to_dict("records"):
        sym = r["underlying_symbol"]
        if sym not in set(config.STOCKS["whitelist"]):
            continue
        try:
            d = candles_df(api._get(f"/v3/historical-candle/{q(r['underlying_key'])}/days/1/{end:%Y-%m-%d}/2019-06-01"))
        except Exception as e:
            print("skip", sym, type(e).__name__)
            continue
        d = d.sort_values("ts").reset_index(drop=True)
        if len(d) < 80:
            continue
        d["day"] = pd.to_datetime(d.ts).dt.date
        tp = (d.high + d.low + d.close) / 3
        d["vwap20"] = (tp * d.volume).rolling(20).sum() / d.volume.rolling(20).sum()
        d["ema20"] = d.close.ewm(span=20, adjust=False).mean()
        d["hi5"] = d.high.shift().rolling(5).max()
        d["vavg"] = d.volume.shift().rolling(20).mean()
        tr = pd.concat([d.high - d.low, (d.high - d.close.shift()).abs(), (d.low - d.close.shift()).abs()], axis=1).max(axis=1)
        d["atr"] = tr.rolling(14).mean()
        for hold in (5, 10):
            i, nxt = 0, 0
            while i < len(d) - 1:
                x = d.iloc[i]
                if i >= nxt and x.day >= START and x.atr > 0 and x.close > x.hi5 and x.close > x.vwap20 \
                        and x.close > x.ema20 and x.vavg > 0 and x.volume > 1.3 * x.vavg:
                    e, a, sl, be, out = x.close, x.atr, x.close - 1.2 * x.atr, False, None
                    for j in range(i + 1, min(i + 1 + hold, len(d))):
                        y = d.iloc[j]
                        if y.low <= sl:
                            out = (j, sl, "BE" if be else "SL")
                            break
                        if not be and y.high >= e + 1.2 * a:
                            sl, be = e + 0.1 * a, True
                        if y.high >= e + 3.2 * a:
                            out = (j, e + 3.2 * a, "TARGET")
                            break
                    if out is None:
                        j = min(i + hold, len(d) - 1)
                        out = (j, d.close.iloc[j], "TIME")
                    ret = out[1] / e - 1 - 0.003
                    rows.append(dict(hold=hold, sym=sym, day=x.day, exit_day=d.day.iloc[out[0]], result=out[2], ret=ret))
                    nxt = out[0] + 1
                i += 1
    S = pd.DataFrame(rows)
    for hold in (5, 10):
        T = S[S.hold == hold].assign(year=lambda t: pd.to_datetime(t.day).dt.year)
        if T.empty:
            continue
        g = T.ret
        pf = g[g > 0].sum() / max(-g[g < 0].sum(), 1e-9)
        by = T.groupby("year").ret.sum() * 100000
        say(f"\n== Swing max {hold} days: {len(T)} trades, {T.sym.nunique()} stocks, win {(g > 0).mean() * 100:.0f}%, "
            f"avg {g.mean() * 100:+.2f}%/trade, PF {pf:.2f}, total Rs {g.sum() * 100000:,.0f}, losing years "
            f"{(by < 0).sum()}/{len(by)}")
        say("   " + "  ".join(f"{y}:{v / 1000:+.0f}k" for y, v in by.items()))
        say("   exits: " + ", ".join(f"{k} {v}" for k, v in T.result.value_counts().items()))
    return S


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.25
    B.START = START
    B.CACHE = config.CACHE_DIR / "bt2022"
    say(__doc__)
    end = date.today() - timedelta(days=1)
    all_rows = []
    say("######## INDEX OPTIONS (1 lot ATM, weekly expiry)")
    for name, (key, lot) in IDX.items():
        df = B.prep(B.load(api, key, f"spot_{name}", end), has_vol=False)
        say(f"{name}: 5-min data {df.day.min()} to {df.day.max()}")
        T = pd.DataFrame(intraday(df, name, lot, True, rv_map(df), lambda d, n=name: weekly_expiry(d, n)))
        show(T, name)
        all_rows.append(T.assign(group="INDEX"))
    say("\n\n######## STOCK OPTIONS (top-50 F&O stocks, 1 lot ATM, monthly expiry)")
    st = []
    for r in api.fno_stock_futures(date.today()).to_dict("records"):
        sym = r["underlying_symbol"]
        if sym not in set(config.STOCKS["whitelist"]):
            continue
        try:
            df = B.load(api, r["underlying_key"], f"eq_{sym}", end)
        except Exception as e:
            print("skip", sym, type(e).__name__)
            continue
        if len(df) < 100:
            continue
        df = B.prep(df, has_vol=True)
        st += intraday(df, sym, int(r["lot_size"]), False, rv_map(df), SO.expiry_for)
    S = pd.DataFrame(st)
    show(S, "ALL STOCK OPTIONS")
    for sym in ("ICICIBANK", "RELIANCE", "INFY", "SBIN"):
        show(S[S.sym == sym] if len(S) else S, sym)
    all_rows.append(S.assign(group="STOCK"))
    sw = swing(api, end)
    with pd.ExcelWriter(OUT) as w:
        pd.concat(all_rows).to_excel(w, sheet_name="intraday", index=False)
        sw.to_excel(w, sheet_name="swing", index=False)
    TXT.write_text("\n".join(LINES), encoding="utf-8")


if __name__ == "__main__":
    main()
