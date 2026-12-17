"""Nifty daily move anatomy (5-min bars 2022-26): what does an average day look like and which days trend?
Output: data/nifty_daymove_research.txt"""
from __future__ import annotations

import numpy as np
import pandas as pd

import idx_sim as I

pd.set_option("display.width", 220)


def main() -> None:
    print(__doc__)
    d, g = I.load()["NIFTY"]
    rows = []
    for day, x in d.groupby("day"):
        x = x.reset_index(drop=True)
        gd = g.get(day) or {}
        if len(x) < 50 or not gd.get("datr"):
            continue
        o, c = x.open[0], x.close.iloc[-1]
        H, L = x.high.max(), x.low.min()
        p = x.hm < "09:30"
        orh, orl = x.high[p].max(), x.low[p].min()
        h1 = x.hm < "10:15"
        # first close beyond the opening range after 09:30 (up/down), up to 11:00
        side = 0; bi = None
        for i in range(int(p.sum()), len(x)):
            if x.hm[i] > "11:00":
                break
            if x.close[i] > orh: side, bi = 1, i; break
            if x.close[i] < orl: side, bi = -1, i; break
        r = dict(day=day, year=day.year, wd=day.weekday(), rng=H - L, o2c=c - o, trend=abs(c - o) / max(H - L, 1e-9),
                 orw_pts=orh - orl, orw=(orh - orl) / gd["datr"], datr=gd["datr"], gap=(o / gd["pc"] - 1) * 100 if gd.get("pc") else np.nan,
                 hr1=x.high[h1].max() - x.low[h1].min(), after_hr1=(H - L) - (x.high[h1].max() - x.low[h1].min()),
                 vix=float(x.vix[0]), side=side)
        if bi is not None:
            ent = x.close[bi]
            fut_h, fut_l, fut_c = x.high[bi + 1:].max() if bi + 1 < len(x) else ent, x.low[bi + 1:].min() if bi + 1 < len(x) else ent, c
            r.update(bk_time=x.hm[bi], mfe=(fut_h - ent) if side == 1 else (ent - fut_l),
                     mae=(ent - fut_l) if side == 1 else (fut_h - ent), hold=(fut_c - ent) * side,
                     close_beyond=float((c > orh) if side == 1 else (c < orl)))
        rows.append(r)
    D = pd.DataFrame(rows)
    D["expiry_day"] = D.wd == 1
    print(f"{len(D)} trading days. Average day range {D.rng.mean():.0f} pts (median {D.rng.median():.0f}); "
          f"open-to-close |move| avg {D.o2c.abs().mean():.0f} pts; avg 5-min ATR-day (datr) {D.datr.mean():.0f}\n")
    print("1. Day range in points: percentiles", D.rng.quantile([.1, .25, .5, .75, .9]).round(0).to_dict())
    print("   Share of days with range >= 150 / 200 / 300 pts:", [(D.rng >= v).mean().round(2) for v in (150, 200, 300)])
    print("   Trend day (|open-close| >= 60% of range):", f"{(D.trend >= 0.6).mean() * 100:.0f}% of days; avg trend-day move "
          f"{D[D.trend >= 0.6].o2c.abs().mean():.0f} pts, range-day move {D[D.trend < 0.3].o2c.abs().mean():.0f} pts")
    print(f"   First 15 min range avg {D.orw_pts.mean():.0f} pts; first hour {D.hr1.mean():.0f}; rest of day adds {D.after_hr1.mean():.0f} pts\n")
    print("2. By year:")
    print(D.groupby("year").agg(days=("rng", "size"), range_avg=("rng", "mean"), trend_days=("trend", lambda s: (s >= .6).mean() * 100),
                                 vix=("vix", "mean")).round(1))
    print("\n3. By weekday (0=Mon ... 4=Fri; Tuesday = Nifty weekly expiry now):")
    print(D.groupby("wd").agg(days=("rng", "size"), range_avg=("rng", "mean"), trend_days=("trend", lambda s: (s >= .6).mean() * 100)).round(1))
    D["orw_band"] = pd.cut(D.orw, [0, .2, .3, .43, .6, 10])
    print("\n4. Opening-range width (x daily ATR) -> what the day does")
    print(D.groupby("orw_band", observed=True).agg(days=("rng", "size"), day_range=("rng", "mean"), trend_pct=("trend", lambda s: (s >= .6).mean() * 100),
                                                   o2c_abs=("o2c", lambda s: s.abs().mean())).round(1))
    B = D[D.side != 0].copy()
    print(f"\n5. After the first close beyond the 09:30 opening range (up to 11:00): {len(B)} days ({len(B) / len(D) * 100:.0f}% of days)")
    print(B.groupby("orw_band", observed=True).agg(n=("mfe", "size"), close_beyond_pct=("close_beyond", lambda s: s.mean() * 100),
                                                   mfe=("mfe", "median"), mae=("mae", "median"), hold_to_close=("hold", "mean"),
                                                   p_mfe_ge50=("mfe", lambda s: (s >= 50).mean() * 100)).round(1))
    print("\n6. Same, wide range days (>=0.43) by break time and by VIX:")
    W = B[B.orw >= 0.43]
    W["slot"] = np.where(W.bk_time < "09:45", "09:30-09:45", np.where(W.bk_time < "10:15", "09:45-10:15", "10:15-11:00"))
    print(W.groupby("slot").agg(n=("mfe", "size"), close_beyond_pct=("close_beyond", lambda s: s.mean() * 100), mfe=("mfe", "median"),
                                mae=("mae", "median"), hold=("hold", "mean")).round(1))
    W["vixb"] = pd.cut(W.vix, [0, 13, 15, 20, 99])
    print(W.groupby("vixb", observed=True).agg(n=("mfe", "size"), close_beyond_pct=("close_beyond", lambda s: s.mean() * 100), mfe=("mfe", "median"),
                                              mae=("mae", "median"), hold=("hold", "mean")).round(1))
    print("\n7. Gap size vs day (does a big gap trend?)")
    D["gapb"] = pd.cut(D.gap.abs(), [-1, .2, .5, 1, 9])
    print(D.groupby("gapb", observed=True).agg(days=("rng", "size"), range_avg=("rng", "mean"), trend_pct=("trend", lambda s: (s >= .6).mean() * 100)).round(1))


if __name__ == "__main__":
    main()
