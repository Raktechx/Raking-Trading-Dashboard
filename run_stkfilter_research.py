"""Stock option filters re-checked with REAL option prices (Upstox Plus expired options).

Every opening-range breakout on the 50-stock list (EMA20/50, VWAP, volume, SL previous candle, entries to
10:00, 3R, exit 15:15), priced with the real ATM option (nearest listed strike, monthly expiry at least 3
trading days away, as live). Then each live filter is switched off on its own to see what it is worth:
SL 0.9-1.5%, 1.5%+ stronger than Nifty, prev day <= 2.7%, vs 50-day <= 10%, 20-day vol <= 55%,
Nifty range not against. Costs: 0.5% slippage per side + charges. Output: data/stkfilter_research.txt.
Run on GitHub: Actions -> backtest -> years = stkfilter
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

import run_backtest_2024 as B
import run_sigfeat_research as SF
import run_stockopt_research as SO
from raking import config
from raking.research import passes_optional_upper_bound
from raking.upstox import skey
from run_realopt_research import SLIP, line

pd.set_option("display.width", 250)


class StockLegs:
    def __init__(self, api):
        self.api, self.exps, self.keys, self.bars, self.miss = api, {}, {}, {}, 0

    def expiries(self, ukey):
        if ukey not in self.exps:
            try:
                p = self.api._get("/v2/expired-instruments/expiries", {"instrument_key": ukey})
                self.exps[ukey] = sorted(pd.to_datetime(x).date() for x in (p.get("data") or []))
            except Exception as e:
                print("  no expiries", ukey, type(e).__name__)
                self.exps[ukey] = []
        return self.exps[ukey]

    def contracts(self, ukey, e):
        if (ukey, e) not in self.keys:
            out = {}
            try:
                p = self.api._get("/v2/expired-instruments/option/contract",
                                  {"instrument_key": ukey, "expiry_date": f"{e:%Y-%m-%d}"})
                for r in p.get("data") or []:
                    if r.get("instrument_type") in ("CE", "PE"):
                        out[(skey(r.get("strike_price", 0)), r["instrument_type"])] = r.get("instrument_key")
            except Exception as ex:
                print("  no contracts", ukey, e, type(ex).__name__)
            self.keys[(ukey, e)] = out
        return self.keys[(ukey, e)]

    def price(self, key, e, day, hm):
        if key not in self.bars:
            try:
                df = self.api.expired_candles(key, e - timedelta(days=40), e)
                self.bars[key] = {(t.date(), t.strftime("%H:%M")): c for t, c in zip(df["ts"], df["close"])}
            except Exception as ex:
                print("  candles failed", key, type(ex).__name__)
                self.bars[key] = {}
        s = self.bars[key]
        for m in range(0, 30, 5):
            t = (pd.Timestamp(f"2000-01-01 {hm}") - pd.Timedelta(minutes=m)).strftime("%H:%M")
            if s.get((day, t), 0) > 0:
                return float(s[(day, t)])
        self.miss += 1
        return None


def main() -> None:
    from raking.upstox import Upstox
    api = Upstox()
    api.min_gap = 0.12
    B.START = SF.START
    B.CACHE = config.CACHE_DIR / "bt2022"
    print(__doc__)
    end = date.today() - timedelta(days=1)
    n = B.prep(B.load(api, config.INDICES["NIFTY"]["spot_key"], "spot_NIFTY", end), has_vol=False)
    nctx = SF.nifty_ctx(n)
    legs = StockLegs(api)
    wl = set(config.STOCKS["whitelist"])
    rows = []
    for r in api.fno_stock_futures(date.today()).to_dict("records"):
        sym, ukey = r["underlying_symbol"], r["underlying_key"]
        if sym not in wl:
            continue
        exps = legs.expiries(ukey)
        if not exps:
            continue
        try:
            df = B.prep(B.load(api, ukey, f"eq_{sym}", end), has_vol=True)
        except Exception as e:
            print("skip", sym, type(e).__name__)
            continue
        feat = pd.DataFrame(SF.stock_rows(df, sym, int(r["lot_size"]), nctx))
        if feat.empty:
            continue
        feat = feat[(feat.rr == 3.0) & (feat.time <= "10:00") & (feat.day >= exps[0])]
        fmap = {(f.day, f.side, f.time): f for f in feat.itertuples()}
        cfg = {**B.BASE, "rr": 3.0, "htf": False, "last_entry": "11:30", "nifty_filter": False, "stock_sl": (0.3, 1.5)}
        for t in B.signals(df, sym, "Stock", cfg, None):
            f = fmap.get((t["day"], t["side"], t["time"]))
            if f is None:
                continue
            later = [e for e in exps if e >= t["day"] and np.busday_count(t["day"], e) >= 3]
            e = min(later) if later else None
            if e is None:
                continue
            ks = {k: v for k, v in legs.contracts(ukey, e).items() if k[1] == t["side"]}
            if not ks:
                continue
            strike = min(ks, key=lambda k: abs(k[0] - t["entry"]))
            key = ks[strike]
            b, x = legs.price(key, e, t["day"], t["time"]), legs.price(key, e, t["day"], t["exit_time"])
            if b is None or x is None:
                continue
            lot = int(r["lot_size"])
            buy, sell = b * (1 + SLIP), x * (1 - SLIP)
            rows.append({"sym": sym, "day": t["day"], "year": t["day"].year, "side": t["side"], "sl_pct": f.sl_pct,
                         "rs_nifty": f.rs_nifty, "prev_day": f.prev_day, "vs50": f.vs50, "rv20": f.rv20,
                         "nifty_or": f.nifty_or, "rs": (sell - buy) * lot - SO.opt_charges(buy, sell, lot, t["day"])})
        print(f"  {sym}: {sum(x['sym'] == sym for x in rows)} trades")
    T = pd.DataFrame(rows)
    C = config.STOCKS
    print(f"\n{len(T)} stock signals priced with real options, {T.day.min()} to {T.day.max()} (missing: {legs.miss})\n")
    f = {"SL 0.9-1.5%": (T.sl_pct >= C["min_risk_pct"]) & (T.sl_pct <= C["max_risk_pct"]),
         "stronger than Nifty 1.5%+": T.rs_nifty >= C["min_rel_strength"],
         "prev day <= 2.7%": ~(T.prev_day > C["max_prev_day_pct"]),
         "vs 50-day <= 10%": ~(T.vs50 > C["max_vs50_pct"]),
         "Nifty range not against": T.nifty_or != -1}
    if C["max_rv20"] is not None:
        vol_label = "20-day vol <= {:.0%}".format(C["max_rv20"])
        f[vol_label] = T.rv20.map(lambda value: passes_optional_upper_bound(value, C["max_rv20"]))
    allf = pd.Series(True, index=T.index)
    for m in f.values():
        allf &= m
    print(line(T, "ALL breakouts (no filters)"))
    print(line(T[allf], "LIVE: all filters"))
    for name in f:
        rest = pd.Series(True, index=T.index)
        for k, m in f.items():
            if k != name:
                rest &= m
        print(line(T[rest], f"  without '{name}'"))
        print(line(T[rest & ~f[name]], "    only the trades it blocks"))
    no_sl = (f["stronger than Nifty 1.5%+"] & f["prev day <= 2.7%"]
             & f["vs 50-day <= 10%"] & f["Nifty range not against"])
    if C["max_rv20"] is not None:
        no_sl &= f[vol_label]
    print(line(T[no_sl & (T.sl_pct >= 0.5) & (T.sl_pct <= 1.5)], "  SL 0.5-1.5% instead of 0.9-1.5%"))
    stronger_filters = f["SL 0.9-1.5%"] & f["prev day <= 2.7%"] & f["vs 50-day <= 10%"] & f["Nifty range not against"]
    if C["max_rv20"] is not None:
        stronger_filters &= f[vol_label]
    print(line(T[(T.rs_nifty >= 0.5) & stronger_filters], "  stronger than Nifty 0.5%+ instead of 1.5%+"))


if __name__ == "__main__":
    main()