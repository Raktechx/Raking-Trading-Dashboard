"""Prints the live morning market overview and one raw index quote to check the Upstox quote fields. No orders."""
from raking.upstox import Upstox

import scan_once

q = Upstox().quotes(["NSE_INDEX|Nifty 50"])
print({k: {f: v.get(f) for f in ("last_price", "net_change", "ohlc", "timestamp", "prev_close")} for k, v in q.items()})
print(scan_once.market_overview())
