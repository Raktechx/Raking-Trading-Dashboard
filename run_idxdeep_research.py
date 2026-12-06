"""Index options buying deep dive (7 Dec 2026), offline on data/idxbars_research.csv.gz.

Rebuilds the live index rule from raw 5-min Nifty / Bank Nifty / Sensex bars and prices the bought option
bar by bar (Black-Scholes, IV from India VIX x 1.0 / 1.2 for Bank Nifty, 0.3% slippage a side, real charges),
so exits, strikes, expiries and entry filters can all be tested. Choose on 2022-24 ("train"), check on 2025-26.
Run: python run_idxdeep_research.py | tee data/idxdeep_research.txt   (needs no token)
"""

from datetime import date
import numpy as np, pandas as pd

import run_all2022_research as A
from run_stockopt_research import bs
from raking import config

LOT = {"NIFTY": 65, "BANKNIFTY": 30, "SENSEX": 20}
STEP = {"NIFTY": 50, "BANKNIFTY": 100, "SENSEX": 100}
IVX = {"NIFTY": 1.0, "BANKNIFTY": 1.2, "SENSEX": 1.0}   # option IV ~ VIX x this


def load():
    b = pd.read_csv(str(config.DATA_DIR / "idxbars_research.csv.gz"))
    b["ts"] = pd.to_datetime(b["ts"])
    b["day"] = b.ts.dt.date
    b["hm"] = b.ts.dt.strftime("%H:%M")
    vix = b[b.name == "VIX"].set_index("ts")["close"]
    out = {}
    for n in LOT:
        d = b[b.name == n].sort_values("ts").reset_index(drop=True)
        d["ema20"] = d.close.ewm(span=20, adjust=False).mean()
        d["ema50"] = d.close.ewm(span=50, adjust=False).mean()
        d["ema60"] = d.close.ewm(span=60, adjust=False).mean()
        d["ema150"] = d.close.ewm(span=150, adjust=False).mean()
        pc = d.close.shift()
        tr = pd.concat([d.high - d.low, (d.high - pc).abs(), (d.low - pc).abs()], axis=1).max(axis=1)
        d["atr"] = tr.ewm(alpha=1 / 14, adjust=False).mean()
        d["vix"] = d.ts.map(vix).ffill().bfill()
        g = d.groupby("day").agg(h=("high", "max"), l=("low", "min"), c=("close", "last"), o=("open", "first"))
        pcd = g.c.shift()
        trd = pd.concat([g.h - g.l, (g.h - pcd).abs(), (g.l - pcd).abs()], axis=1).max(axis=1)
        g["datr"] = trd.rolling(14).mean().shift()
        g["pc"] = pcd
        g["vs20"] = (pcd / g.c.rolling(20).mean().shift() - 1) * 100
        g["r1"] = (pcd / g.c.shift(2) - 1) * 100
        out[n] = (d, g.to_dict("index"))
    return out


def signals(data, last_entry="10:00", window=3, max_atr=2.0, min_atr=0.6, min_pct=0.15, orb_end="09:30"):
    """Live index price rule: first close beyond the 9:15-9:30 range, EMA20/50, SL previous candle."""
    rows = []
    for n, (d, daily) in data.items():
        for day, x in d.groupby("day"):
            if day < date(2022, 1, 1):
                continue
            x = x.reset_index(drop=True)
            pre = x.hm < orb_end
            if pre.sum() < 3:
                continue
            hi, lo = x.high[pre].max(), x.low[pre].min()
            for side in ("CE", "PE"):
                up = side == "CE"
                brk = np.where(~pre & ((x.close > hi) if up else (x.close < lo)))[0]
                if not len(brk):
                    continue
                for i in range(brk[0], min(brk[0] + window, len(x))):
                    if x.hm[i] > last_entry:
                        break
                    cl = x.close[i]
                    if not ((cl > hi) if up else (cl < lo)):
                        continue
                    if not ((x.ema20[i] > x.ema50[i]) if up else (x.ema20[i] < x.ema50[i])):
                        continue
                    sl = x.low[i - 1] if up else x.high[i - 1]
                    risk = (cl - sl) if up else (sl - cl)
                    a = x.atr[i]
                    if risk <= 0 or risk > max_atr * a or risk < min_pct / 100 * cl or risk < min_atr * a:
                        continue
                    dd = daily.get(day, {})
                    rows.append(dict(name=n, day=day, i=i, side=side, entry=cl, sl=sl, risk=risk, hm=x.hm[i],
                                     orw=(hi - lo) / dd["datr"] if dd.get("datr") else np.nan,
                                     vix=x.vix[i], htf=int(np.sign(x.ema60[i] - x.ema150[i])) * (1 if up else -1),
                                     gap=(x.open[0] / dd["pc"] - 1) * 100 * (1 if up else -1) if dd.get("pc") else np.nan,
                                     vs20=dd.get("vs20", np.nan) * (1 if up else -1),
                                     r1=dd.get("r1", np.nan) * (1 if up else -1),
                                     path=x.iloc[i:][["hm", "high", "low", "close", "vix"]].to_numpy()))
                    break
    return pd.DataFrame(rows)


def opt(s, k, d, e, hm, vix, n, up):
    hrs = (15.5 - int(hm[:2]) - int(hm[3:]) / 60) / 6.25
    days = max(np.busday_count(d, e), 0)
    return bs(s, k, (days + hrs) / 252, max(vix / 100 * IVX[n], 0.08), up)


def run(sig, rr=4.0, strike=0, expiry="week", sq="15:15", opt_tp=None, opt_sl=None, time_stop=None,
        trail=None, slip=0.003, iv_in=1.0, iv_out=1.0):
    """strike: 0 ATM, +1 = one strike ITM, -1 = one OTM. expiry: 'week' or 'next' (one more week).
    opt_tp / opt_sl: exit when premium is +x / -x (fractions). time_stop: (bars, min R on index) -> exit
    if after `bars` bars the index has not reached that R. trail: move index SL to entry after +trail R."""
    out = []
    for t in sig.itertuples():
        up = t.side == "CE"
        e = A.idx_expiry(t.name, t.day)
        if expiry == "next":
            e = e + pd.Timedelta(days=7)
            e = e.date() if hasattr(e, "date") else e
        st = STEP[t.name]
        k = round(t.entry / st) * st - (strike * st if up else -strike * st)
        b = opt(t.entry, k, t.day, e, t.hm, t.vix * iv_in, t.name, up) * (1 + slip)
        if b < 1:
            continue
        sl, tg = t.sl, t.entry + rr * t.risk if up else t.entry - rr * t.risk
        ex, why = None, "TIME"
        best = 0.0
        for j, (hm, h, l, c, vx) in enumerate(t.path[1:], 1):
            if (l <= sl) if up else (h >= sl):
                ex, why = opt(sl, k, t.day, e, hm, vx * iv_out, t.name, up), "SL"; break
            if (h >= tg) if up else (l <= tg):
                ex, why = opt(tg, k, t.day, e, hm, vx * iv_out, t.name, up), "TP"; break
            p = opt(c, k, t.day, e, hm, vx * iv_out, t.name, up)
            r_now = ((c - t.entry) if up else (t.entry - c)) / t.risk
            best = max(best, ((h - t.entry) if up else (t.entry - l)) / t.risk)
            if opt_tp and p >= b * (1 + opt_tp):
                ex, why = p, "OTP"; break
            if opt_sl and p <= b * (1 - opt_sl):
                ex, why = p, "OSL"; break
            if time_stop and j == time_stop[0] and r_now < time_stop[1]:
                ex, why = p, "TSTOP"; break
            if trail and best >= trail:
                sl = max(sl, t.entry) if up else min(sl, t.entry)
            if hm >= sq:
                ex, why = p, "TIME"; break
        if ex is None:
            hm, h, l, c, vx = t.path[-1]
            ex = opt(c, k, t.day, e, hm, vx * iv_out, t.name, up)
        x = ex * (1 - slip)
        lot = LOT[t.name]
        out.append(dict(name=t.name, day=t.day, year=t.day.year, side=t.side, hm=t.hm, why=why,
                        rs=(x - b) * lot - A.idx_charges(b, x, lot, t.day), prem=b * lot))
    return pd.DataFrame(out)


def summ(r, label=""):
    if r.empty:
        return f"{label}: none"
    v = r.rs
    yr = r.groupby("year").rs.sum().round(-2).astype(int).to_dict()
    pf = v[v > 0].sum() / max(-v[v <= 0].sum(), 1)
    return (f"{label:42s} n{len(v):4d} win{(v > 0).mean() * 100:3.0f}% avg{v.mean():+6.0f} total{v.sum():+9,.0f} "
            f"PF{pf:4.2f} | {yr}")


def tt(r):
    a, b = r[r.year <= 2024], r[r.year >= 2025]
    return f"train {a.rs.sum():+9,.0f} test {b.rs.sum():+9,.0f}"


def main() -> None:
    data = load()
    s = signals(data)
    print("1. EXITS / STRIKE / EXPIRY on the live entry (all signals, then wide-range days)")
    V = {"base 4R ATM": {}, "2R": dict(rr=2), "3R": dict(rr=3), "no target": dict(rr=10),
         "square-off 12:00": dict(sq="12:00"), "1 ITM": dict(strike=1), "1 OTM": dict(strike=-1),
         "next-week expiry, 1 ITM": dict(expiry="next", strike=1), "option TP +50%": dict(opt_tp=.5),
         "time stop 6 bars <0.5R": dict(time_stop=(6, .5)), "SL to entry at +2R": dict(trail=2.0)}
    for nm, kw in V.items():
        for lab, g in (("ALL", s), ("WIDE", s[s.orw >= 0.43])):
            r = run(g, **kw)
            print(summ(r, f"{lab} {nm}"), "|", tt(r))
    print("\n2. ENTRY FILTERS (4R, ATM, current week)")
    F = {"all": s, "wide OR (live 7 Dec)": s[s.orw >= 0.43], "15-min trend": s[s.htf == 1],
         "flat gap |gap|<=0.2%": s[s.gap.abs() <= 0.2], "wide OR + 15-min trend (LIVE)": s[(s.orw >= 0.43) & (s.htf == 1)],
         "(wide OR or flat gap) + trend": s[((s.orw >= 0.43) | (s.gap.abs() <= 0.2)) & (s.htf == 1)],
         "wide OR + trend + flat gap": s[(s.orw >= 0.43) & (s.htf == 1) & (s.gap.abs() <= 0.2)]}
    for fn, g in F.items():
        r = run(g)
        h = run(g, slip=0.006, iv_in=1.05, iv_out=0.97)
        print(summ(r, fn), "|", tt(r), f"| harsh {h.rs.sum():+,.0f}")
    for orb_end, last in (("09:45", "10:30"), ("10:15", "11:30")):
        r = run(signals(data, last_entry=last, orb_end=orb_end))
        print(summ(r, f"opening range to {orb_end}, entries to {last}"), "|", tt(r))


if __name__ == "__main__":
    main()
