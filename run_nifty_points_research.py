"""Nifty 50 intraday: how easily do 20-50 point moves come after a momentum candle? (index points, 5-min bars 2022-26)
Entry = close of a momentum candle (body >= 60% of range, closes beyond the prior 6-bar extreme, price on the right side of
VWAP and 20-EMA over 50-EMA); first 2 signals per day. Outcome: target T points before stop S points, else 15:15 close.
Points include 2 pts of slippage/spread. Output: data/nifty_points_research.txt."""
from __future__ import annotations

import numpy as np
import pandas as pd

import idx_sim as I

TARGETS, STOPS = (20, 30, 40, 50), (15, 20, 25, 30, 40)


def main() -> None:
    print(__doc__)
    d, g = I.load()["NIFTY"]
    d = d.copy()
    tp = (d.high + d.low + d.close) / 3
    d["vwap"] = tp.groupby(d.day).transform(lambda s: s.expanding().mean())
    sigs = []
    for day, x in d.groupby("day"):
        x = x.reset_index(drop=True)
        n = len(x)
        o, h, l, c = (x[k].to_numpy() for k in ("open", "high", "low", "close"))
        rng = np.maximum(h - l, 1e-9)
        body = np.abs(c - o) / rng
        e20, e50, vw = x.ema20.to_numpy(), x.ema50.to_numpy(), x.vwap.to_numpy()
        cnt = 0
        for i in range(7, n - 3):
            hm = x.hm[i]
            if hm < "09:25" or hm > "14:30":
                continue
            up = c[i] > h[i - 6:i].max() and c[i] > o[i] and c[i] > vw[i] and e20[i] > e50[i] and body[i] >= 0.6
            dn = c[i] < l[i - 6:i].min() and c[i] < o[i] and c[i] < vw[i] and e20[i] < e50[i] and body[i] >= 0.6
            if not (up or dn):
                continue
            side = 1 if up else -1
            sigs.append((day, i, side, c[i], x.hm[i], h[i + 1:], l[i + 1:], c[i + 1:], x.hm[i + 1:].to_numpy(),
                         float(x.vix[i]), bool(hm <= "10:30")))
            cnt += 1
            if cnt >= 2:
                break
    print(f"Nifty days {d.day.nunique()}, momentum signals {len(sigs)} ({len(sigs) / d.day.nunique():.2f} per day)\n")
    print("Target pts x Stop pts -> win%, avg points per trade, PF (points, after 2 pts cost). Train 2022-24 | test 2025-26")
    for T in TARGETS:
        for S in STOPS:
            res = []
            for day, i, side, ent, hm, H, L, C, HM, vix, early in sigs:
                r = None
                for j in range(len(H)):
                    hit_s = (L[j] <= ent - S) if side == 1 else (H[j] >= ent + S)
                    hit_t = (H[j] >= ent + T) if side == 1 else (L[j] <= ent - T)
                    if hit_s:
                        r = -S; break
                    if hit_t:
                        r = T; break
                    if HM[j] >= "15:15":
                        r = (C[j] - ent) * side; break
                if r is None:
                    r = (C[-1] - ent) * side
                res.append((day.year, r - 2))
            R = np.array([r for _, r in res]); Y = np.array([y for y, _ in res])
            w, lo = R[R > 0].sum(), -R[R <= 0].sum()
            print(f"T{T:3d} S{S:3d}  n{len(R):5d} win{(R > 0).mean() * 100:3.0f}% avg{R.mean():+6.2f} PF{w / max(lo, 1e-9):5.2f} "
                  f"train{R[Y < 2025].mean():+6.2f} test{R[Y >= 2025].mean():+6.2f}  breakeven win {S / (S + T) * 100:.0f}%")
    print("\nHow far does Nifty move after the signal (max favourable / adverse excursion, points), by half-hour of entry:")
    rows = []
    for day, i, side, ent, hm, H, L, C, HM, vix, early in sigs:
        fav = (H.max() - ent) if side == 1 else (ent - L.min())
        adv = (ent - L.min()) if side == 1 else (H.max() - ent)
        rows.append((hm[:2] + (":00" if hm[3:] < "30" else ":30"), fav, adv))
    df = pd.DataFrame(rows, columns=["slot", "fav", "adv"])
    print(df.groupby("slot").agg(n=("fav", "size"), fav_median=("fav", "median"), adv_median=("adv", "median"),
                                 p_fav_ge30=("fav", lambda s: (s >= 30).mean() * 100)).round(1))


if __name__ == "__main__":
    main()
