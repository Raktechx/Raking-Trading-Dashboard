"""New intraday INDEX setups and exits, judged on the index itself in R (price-only, so no option-model bias).

Data: data/idxbars_research.csv.gz (5-min Nifty / Bank Nifty / Sensex / VIX, 2022-26). One trade per index per day.
Setups: LIVE (opening-range break), PDHL (previous-day high/low break), GAP (gap holds, trade the gap),
        VWAPPB (trend + pullback to VWAP / EMA20 and a close back up), ORB30 (30-min range break), plus filters.
Exits: fix4 / fix3 / fix2 (R target), none (15:15), be (break-even after +1.5R, 4R target), ematrail (after +1R exit when
close crosses EMA20), atrtrail (after +1R, 1.5 ATR trailing stop).
R = result / initial risk on the index. Train 2022-24, test 2025-26. Output: data/idxnew_research.txt (+ csv.gz).
Run: python run_idxnew_research.py   (offline, no Upstox needed)
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

import idx_sim as I

pd.set_option("display.width", 250)


def prep(data):
    days = {}
    for n, (d, g) in data.items():
        d = d.copy()
        tp = (d.high + d.low + d.close) / 3
        d["vwap"] = tp.groupby(d.day).transform(lambda s: s.expanding().mean())
        for day, x in d.groupby("day"):
            days[(n, day)] = x.reset_index(drop=True)
    return days


def mk(n, x, i, side, g, day, tag, extra=None):
    up = side == "CE"
    cl = float(x.close[i])
    sl = float(x.low[i - 1] if up else x.high[i - 1])
    return cl, sl


def gen(data, days):
    rows = []
    for n, (d, g) in data.items():
        dl = sorted(g)
        for k, day in enumerate(dl):
            if day < date(2022, 1, 2) or (n, day) not in days:
                continue
            x = days[(n, day)]
            gd = g[day]
            if len(x) < 40 or not gd.get("datr") or not gd.get("pc"):
                continue
            prev = g[dl[k - 1]] if k else None
            pdh, pdl = (prev["h"], prev["l"]) if prev else (np.nan, np.nan)
            pre = x.hm < "09:30"
            hi, lo = x.high[pre].max(), x.low[pre].min()
            orw = (hi - lo) / gd["datr"]
            gap = (x.open[0] / gd["pc"] - 1) * 100

            def add(tag, i, side, sl):
                up = side == "CE"
                cl = float(x.close[i])
                risk = (cl - sl) if up else (sl - cl)
                a = float(x.atr[i])
                if risk <= 0 or risk > 2.0 * a or risk < 0.6 * a:
                    return False
                rows.append(dict(name=n, day=day, i=i, tag=tag, side=side, entry=cl, sl=sl, risk=risk, hm=x.hm[i],
                                 orw=orw, gap=gap * (1 if up else -1), vix=float(x.vix[i]),
                                 htf=int(np.sign(x.ema60[i] - x.ema150[i])) * (1 if up else -1),
                                 vs20=gd.get("vs20", np.nan) * (1 if up else -1)))
                return True

            for side in ("CE", "PE"):
                up = side == "CE"
                trend = lambda i: (x.ema20[i] > x.ema50[i]) if up else (x.ema20[i] < x.ema50[i])
                # LIVE baseline + ORB30 variant
                for tag, endt, lastt in (("LIVE", "09:30", "10:00"), ("ORB30", "09:45", "10:30")):
                    p = x.hm < endt
                    if p.sum() < 3:
                        continue
                    h2, l2 = x.high[p].max(), x.low[p].min()
                    for i in range(int(p.sum()), len(x)):
                        if x.hm[i] > lastt:
                            break
                        if ((x.close[i] > h2) if up else (x.close[i] < l2)) and trend(i):
                            if add(tag, i, side, float(x.low[i - 1] if up else x.high[i - 1])):
                                break
                            break
                # PDHL break (close beyond previous day extreme), 09:30-11:30
                lvl = pdh if up else pdl
                if lvl == lvl:
                    for i in range(6, len(x)):
                        if x.hm[i] > "11:30":
                            break
                        if ((x.close[i] > lvl) if up else (x.close[i] < lvl)) and trend(i) and \
                           ((x.close[i - 1] <= lvl) if up else (x.close[i - 1] >= lvl)):
                            if add("PDHL", i, side, float(x.low[i - 1] if up else x.high[i - 1])):
                                break
                            break
                # GAP and go: gap >= 0.3% in the trade's direction, 09:30 close still beyond the open, trend agrees
                if gap * (1 if up else -1) >= 0.3:
                    i = int((x.hm < "09:30").sum())
                    if i < len(x) and ((x.close[i - 1] > x.open[0]) if up else (x.close[i - 1] < x.open[0])) and trend(i - 1):
                        sl = float(x.low[:i].min() if up else x.high[:i].max())
                        add("GAP", i, side, sl)
                # VWAP / EMA20 pullback in a trend: after 09:45, price was beyond VWAP, touches EMA20 or VWAP, closes back
                for i in range(9, len(x)):
                    if x.hm[i] > "13:30":
                        break
                    if x.hm[i] < "09:45":
                        continue
                    tr = (x.close[i - 3:i] > x.vwap[i - 3:i]).all() if up else (x.close[i - 3:i] < x.vwap[i - 3:i]).all()
                    touch = (x.low[i] <= max(x.ema20[i], x.vwap[i])) if up else (x.high[i] >= min(x.ema20[i], x.vwap[i]))
                    back = (x.close[i] > x.open[i] and x.close[i] > x.ema20[i]) if up else (x.close[i] < x.open[i] and x.close[i] < x.ema20[i])
                    if trend(i) and tr and touch and back:
                        sl = float(x.low[i] if up else x.high[i])
                        if add("VWAPPB", i, side, sl):
                            break
    s = pd.DataFrame(rows)
    return s.sort_values(["name", "day", "tag", "i"]).groupby(["name", "day", "tag", "side"]).head(1).reset_index(drop=True)


def sim(s, days, exit_="fix4", hms=None):
    out = []
    for t in s.itertuples():
        x = days[(t.name, t.day)]
        up = t.side == "CE"
        sl, entry, risk = t.sl, t.entry, t.risk
        tp = {"fix4": 4, "fix3": 3, "fix2": 2, "be": 4}.get(exit_)
        tgt = (entry + tp * risk if up else entry - tp * risk) if tp else None
        best, R, why, hm = 0.0, None, "TIME", t.hm
        for j in range(t.i + 1, len(x)):
            h, l, c, hm = x.high[j], x.low[j], x.close[j], x.hm[j]
            if (l <= sl) if up else (h >= sl):
                R, why = ((sl - entry) if up else (entry - sl)) / risk, "SL"; break
            if tp and ((h >= tgt) if up else (l <= tgt)):
                R, why = float(tp), "TP"; break
            best = max(best, ((h - entry) if up else (entry - l)) / risk)
            if exit_ == "be" and best >= 1.5:
                sl = max(sl, entry) if up else min(sl, entry)
            if exit_ == "ematrail" and best >= 1.0 and ((c < x.ema20[j]) if up else (c > x.ema20[j])):
                R, why = ((c - entry) if up else (entry - c)) / risk, "TRAIL"; break
            if exit_ == "atrtrail" and best >= 1.0:
                ts = (entry + (best * risk) - 1.5 * x.atr[j]) if up else (entry - (best * risk) + 1.5 * x.atr[j])
                sl = max(sl, ts) if up else min(sl, ts)
            if hm >= "15:15":
                R = ((c - entry) if up else (entry - c)) / risk; break
        if R is None:
            c = x.close.iloc[-1]
            R = ((c - entry) if up else (entry - c)) / risk
        out.append(R)
        if hms is not None:
            hms.append(hm)
    return np.array(out)


def line(label, s, R):
    if not len(R):
        return f"{label:44s} none"
    w, l = R[R > 0].sum(), -R[R <= 0].sum()
    yr = {y: round(float(R[(s.day.map(lambda d: d.year) == y).to_numpy()].mean()), 2) for y in range(2022, 2027)
          if ((s.day.map(lambda d: d.year) == y).sum())}
    tr = R[(s.day < date(2025, 1, 1)).to_numpy()]
    te = R[(s.day >= date(2025, 1, 1)).to_numpy()]
    return (f"{label:44s} n{len(R):5d} win{(R > 0).mean() * 100:3.0f}% avgR{R.mean():+6.2f} PF{w / max(l, 1e-9):5.2f} "
            f"train{(tr.mean() if len(tr) else 0):+5.2f} test{(te.mean() if len(te) else 0):+5.2f} {yr}")


def main() -> None:
    print(__doc__)
    data = I.load()
    days = prep(data)
    s = gen(data, days)
    print("signals by setup:", s.groupby("tag").size().to_dict(), "\n")
    s.to_csv("data/idxnew_research.csv.gz", index=False)
    exits = ["fix4", "fix3", "fix2", "none", "be", "ematrail", "atrtrail"]
    print("1. SETUP x EXIT (all signals, index R; PF on R, no option costs)")
    res = {}
    for tag in ["LIVE", "ORB30", "PDHL", "GAP", "VWAPPB"]:
        st = s[s.tag == tag].reset_index(drop=True)
        for e in exits:
            R = sim(st, days, e)
            res[(tag, e)] = R
            print(line(f"{tag} {e}", st, R))
        print()
    print("2. FILTERS on each setup (exit fix3 and ematrail): wide range >= 0.43, htf agree, VIX < 20 / >= 20, gap with trade")
    for tag in ["LIVE", "PDHL", "GAP", "VWAPPB"]:
        st = s[s.tag == tag].reset_index(drop=True)
        for fname, m in (("all", st.index == st.index), ("wide range", st.orw >= 0.43), ("htf agrees", st.htf > 0),
                         ("htf + wide", (st.htf > 0) & (st.orw >= 0.43)), ("vix < 15", st.vix < 15),
                         ("vix 15-20", (st.vix >= 15) & (st.vix < 20)), ("vix >= 20", st.vix >= 20),
                         ("gap with trade >0.2", st.gap > 0.2), ("vs20 with trade", st.vs20 > 0)):
            sub = st[m].reset_index(drop=True)
            for e in ("fix3", "ematrail"):
                if len(sub) >= 30:
                    print(line(f"{tag} | {fname} | {e}", sub, sim(sub, days, e)))
        print()
    print("3. BY INDEX and CE/PE for the live setup and PDHL (fix3)")
    for tag in ["LIVE", "PDHL"]:
        st = s[s.tag == tag].reset_index(drop=True)
        for col in ("name", "side"):
            for v, sub in st.groupby(col):
                sub = sub.reset_index(drop=True)
                print(line(f"{tag} {col}={v}", sub, sim(sub, days, "fix3")))
    print("\n4. WEEKDAY (live setup fix3)")
    st = s[s.tag == "LIVE"].reset_index(drop=True)
    st["wd"] = st.day.map(lambda d: d.weekday())
    for v, sub in st.groupby("wd"):
        sub = sub.reset_index(drop=True)
        print(line(f"weekday {v}", sub, sim(sub, days, "fix3")))


if __name__ == "__main__":
    main()
