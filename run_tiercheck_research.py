"""Live plumbing check (no trading): option chain -> ITM-2 strike -> instrument key -> quote -> tier, on real Upstox data."""
from __future__ import annotations

from datetime import date

import pandas as pd

import run_stockopt_research as SO
from raking import tier
from raking.strategy import fmt_strike
from raking.upstox import Upstox, skey

api = Upstox()
today = date.today()
exp = pd.Timestamp(SO.expiry_for(today)).date()
print("today", today, "expiry", exp, "dte", tier.dte(str(today), str(exp)))
for sym in ["RELIANCE", "HDFCBANK", "TCS"]:
    for side in ("CE", "PE"):
        try:
            chain = api.option_chain(sym, exp)
            atm = min((r["strike_price"] for r in chain), key=lambda k: abs(k - chain[0]["underlying_spot_price"]))
            itm = tier.itm_strike(chain, atm, side)
            key = api.listed_option_keys(sym, exp).get((skey(itm[0]), side)) if itm else None
            q = (api.quotes([key]).get(key) or {}).get("last_price") if key else None
            print(sym, side, "atm", atm, "itm", itm, fmt_strike(itm[0]) if itm else None, "key", key, "quote", q,
                  "tier", tier.classify(0.9, tier.dte(str(today), str(exp))))
        except Exception as e:
            print(sym, side, "ERROR", repr(e))
