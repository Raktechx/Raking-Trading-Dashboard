"""Index options with REAL option prices (Upstox Plus expired-option candles) instead of the VIX model.

1. Access check: which expiries Upstox serves for Nifty / Bank Nifty / Sensex.
2. Calibration: real ATM premium vs the model premium at the same moment (how wrong the model was).
3. LIVE index buying signal (opening-range break + 15-min trend + wide range, 4R, 15:15) priced with the
   real ATM option of the nearest expiry: entry at the signal candle close, exit at the exit candle close.
4. Nifty IRON FLY every day: sell ATM call + put at 09:20, buy wings 1.5% / 2% / 3% away, exit 15:15
   (also: expiry day only / skipping expiry day).
Costs: 0.5% slippage per leg per side + brokerage/taxes per leg (run_all2022_research.idx_charges).
Train 2022-24, test 2025-26 (whatever part Upstox serves). Output: data/realopt_research.xlsx + text.
No orders, no token printed. Run on GitHub: Actions -> backtest -> years = realopt
"""
from __future__ import annotations

import pickle
from datetime import date, timedelta

import numpy as np
import pandas as pd

import idx_sim as I
import run_all2022_research as A
from raking import config

OUT = config.DATA_DIR / "realopt_research.xlsx"
CACHE = config.CACHE_DIR / "realopt"
TRAIN_END = date(2024, 12, 31)
SLIP = 0.005
pd.set_option("display.width", 250)


class Legs:
    """Expired option candles, fetched once per contract and cached on disk."""

    def __init__(self, api):
        self.api, self.keys, self.bars, self.miss = api, {}, {}, 0
        CACHE.mkdir(parents=True, exist_ok=True)

    def key(self, idx, expiry, strike, side):
        if (idx, expiry) not in self.keys:
            try:
                self.keys[(idx, expiry)] = self.api.expired_option_keys(idx, expiry)
            except Exception as e:
                print("  no contracts", idx, expiry, type(e).__name__)
                self.keys[(idx, expiry)] = {}
        return self.keys[(idx, expiry)].get((float(strike), side))

    def price(self, idx, expiry, strike, side, day, hm):
        """Close of the 5-min candle at day/hm (last one at or before hm), or None."""
        k = self.key(idx, expiry, strike, side)
        if not k:
            self.miss += 1
            return None
        if k not in self.bars:
            f = CACHE / (k.replace("|", "_").replace(" ", "_") + ".pkl")
            if f.exists():
                self.bars[k] = pickle.loads(f.read_bytes())
            else:
                try:
                    df = self.api.expired_candles(k, expiry - timedelta(days=20), expiry)
                    s = {(t.date(), t.strftime("%H:%M")): c for t, c in zip(df["ts"], df["close"])}
                except Exception as e:
                    print("  candles failed", k, type(e).__name__)
                    s = {}
                self.bars[k] = s
                f.write_bytes(pickle.dumps(s))
        s = self.bars[k]
        for m in range(0, 30, 5):          # allow a few missing candles (no trade in that 5 minutes)
            t = (pd.Timestamp(f"2000-01-01 {hm}") - pd.Timedelta(minutes=m)).strftime("%H:%M")
            if (day, t) in s and s[(day, t)] > 0:
                return float(s[(day, t)])
        self.miss += 1
        return None


def nearest(expiries, d):
    later = [e for e in expiries if e >= d]
    return later[0] if later else None


def line(r: pd.DataFrame, label: str) -> str:
    if r.empty:
        return f"{label:46s} none"
    v = r.rs
    pf = v[v > 0].sum() / max(-v[v <= 0].sum(), 1)
    tr, te = r[r.day <= TRAIN_END].rs.sum(), r[r.day > TRAIN_END].rs.sum()
    yr = r.groupby("year").rs.sum().round(-2).astype(int).to_dict()
    return (f"{label:46s} n{len(v):5d} win {(v > 0).mean() * 100:3.0f}% PF {pf:4.2f} total {v.sum():+10,.0f} "
            f"train {tr:+10,.0f} test {te:+10,.0f} worst {v.min():+8,.0f} | {yr}")


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.12
    print(__doc__)
    exps = {}
    for idx in ("NIFTY", "BANKNIFTY", "SENSEX"):
        try:
            e = [x for x in api.expired_expiries(idx) if x >= date(2022, 1, 1)]
            exps[idx] = e
            print(f"{idx}: {len(e)} expired expiries" + (f", {e[0]} to {e[-1]}" if e else ""))
        except Exception as ex:
            print(f"{idx}: NO ACCESS to expired options ({type(ex).__name__}: {str(ex)[:120]})")
    if not any(exps.values()):
        print("\nUpstox expired-option data is not available on this account (needs Upstox Plus). Stopping.")
        return
    legs = Legs(api)
    data = I.load()

    # ---------- 2 + 3. live buying signal, real vs model
    sig = I.signals(data)
    sig = sig[(sig.htf > 0) & (sig.orw >= 0.43)]
    rows = []
    for t in sig.itertuples():
        if not exps.get(t.name):
            continue
        e = nearest(exps[t.name], t.day)
        if e is None or e < t.day:
            continue
        up = t.side == "CE"
        st = I.STEP[t.name]
        k = round(t.entry / st) * st
        tg = t.entry + 4 * t.risk if up else t.entry - 4 * t.risk
        ex_hm, why = None, "TIME"
        for hm, h, low, c, vx in t.path[1:]:
            if (low <= t.sl) if up else (h >= t.sl):
                ex_hm, why = hm, "SL"
                break
            if (h >= tg) if up else (low <= tg):
                ex_hm, why = hm, "TP"
                break
            if hm >= "15:15":
                ex_hm = hm
                break
        if ex_hm is None:
            ex_hm = t.path[-1][0]
        b = legs.price(t.name, e, k, t.side, t.day, t.hm)
        x = legs.price(t.name, e, k, t.side, t.day, ex_hm)
        if b is None or x is None:
            continue
        model_b = I.opt(t.entry, k, t.day, e, t.hm, t.vix, t.name, up)
        lot = I.LOT[t.name]
        buy, sell = b * (1 + SLIP), x * (1 - SLIP)
        rows.append({"index": t.name, "day": t.day, "year": t.day.year, "side": t.side, "time": t.hm, "exit": ex_hm,
                     "why": why, "dte": int(np.busday_count(t.day, e)), "real_entry": b, "model_entry": model_b,
                     "rs": (sell - buy) * lot - A.idx_charges(buy, sell, lot, t.day)})
    L = pd.DataFrame(rows)
    print(f"\nLIVE signals priced with real options: {len(L)} of {len(sig)} (missing candles: {legs.miss})")
    if not L.empty:
        r = (L.real_entry / L.model_entry)
        print(f"CALIBRATION real / model ATM premium at entry: median {r.median():.2f}, "
              f"25-75% {r.quantile(.25):.2f}-{r.quantile(.75):.2f}  (>1 = real options were dearer than modelled)")
        print("\n3. LIVE INDEX BUYING SIGNAL, REAL OPTION PRICES (ATM, nearest expiry, 1 lot, after costs)")
        print(line(L, "all"))
        for lab, m in (("calls only", L.side == "CE"), ("puts only", L.side == "PE"), ("expiry day", L.dte == 0),
                       ("not expiry day", L.dte > 0)):
            print(line(L[m], "  " + lab))
        for n_, g in L.groupby("index"):
            print(line(g, "  " + n_))

    # ---------- 4. Nifty iron fly
    fly = []
    nd, _ = data["NIFTY"]
    for day, x in nd.groupby("day"):
        if not exps.get("NIFTY"):
            break
        e = nearest(exps["NIFTY"], day)
        if e is None:
            continue
        x = x.reset_index(drop=True)
        i = np.where(x.hm == "09:20")[0]
        j = np.where(x.hm <= "15:15")[0]
        if not len(i) or not len(j):
            continue
        s0, hm1 = x.close[i[0]], x.hm[j[-1]]
        k = round(s0 / 50) * 50
        atm = [legs.price("NIFTY", e, k, s, day, h) for s in ("CE", "PE") for h in ("09:20", hm1)]
        if None in atm:
            continue
        for wing in (1.5, 2.0, 3.0):
            wd = max(round(s0 * wing / 100 / 50) * 50, 50)
            w = [legs.price("NIFTY", e, k + wd, "CE", day, h) for h in ("09:20", hm1)] + \
                [legs.price("NIFTY", e, k - wd, "PE", day, h) for h in ("09:20", hm1)]
            if None in w:
                continue
            ce0, ce1, pe0, pe1 = atm
            wc0, wc1, wp0, wp1 = w
            lot = I.LOT["NIFTY"]
            # short ATM legs: sold at entry (-slip), bought back at exit (+slip); long wings the opposite
            pnl = ((ce0 * (1 - SLIP) - ce1 * (1 + SLIP)) + (pe0 * (1 - SLIP) - pe1 * (1 + SLIP))
                   + (wc1 * (1 - SLIP) - wc0 * (1 + SLIP)) + (wp1 * (1 - SLIP) - wp0 * (1 + SLIP))) * lot
            cost = sum(A.idx_charges(min(a, b_), max(a, b_), lot, day) for a, b_ in ((ce0, ce1), (pe0, pe1), (wc0, wc1), (wp0, wp1)))
            fly.append({"day": day, "year": day.year, "wing": wing, "dte": int(np.busday_count(day, e)),
                        "credit": (ce0 + pe0 - wc0 - wp0) * lot, "max_loss": (wd - (ce0 + pe0 - wc0 - wp0)) * lot,
                        "rs": pnl - cost})
    F = pd.DataFrame(fly)
    print("\n4. NIFTY IRON FLY with REAL prices (sell ATM call+put 09:20, buy wings, exit 15:15, 1 lot, after costs)")
    for wing, g in (F.groupby("wing") if not F.empty else []):
        print(line(g, f"wings {wing}%") + f" | median credit Rs{g.credit.median():,.0f}, max loss Rs{g.max_loss.median():,.0f}")
        print(line(g[g.dte == 0], f"  wings {wing}% expiry day only"))
        print(line(g[g.dte > 0], f"  wings {wing}% skip expiry day"))
    with pd.ExcelWriter(OUT) as xw:
        L.to_excel(xw, sheet_name="live_signal", index=False)
        F.to_excel(xw, sheet_name="iron_fly", index=False)


if __name__ == "__main__":
    main()
