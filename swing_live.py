"""Live prices for swing trades, run by the always-on scan job every 5 minutes in market hours.

Reads the open trades and pending buy orders from data/pullback_signals.json, gets their last traded
price from Upstox and writes data/swing_live.json for the dashboard. No token is printed.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from raking import config

SIG = Path("data/pullback_signals.json")
OUT = Path("data/swing_live.json")


def main() -> None:
    try:
        sw = json.loads(SIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    syms = sorted({t["sym"] for t in sw.get("open", []) + sw.get("pending", [])})
    try:
        old = json.loads(OUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    keys = {s: k for s, k in (old.get("keys") or {}).items() if s in syms}
    if not syms:
        if old.get("prices"):
            OUT.write_text(json.dumps({"updated": old.get("updated"), "prices": {}, "keys": {}}, indent=1),
                           encoding="utf-8")
        return
    from raking.upstox import Upstox
    api = Upstox()
    if any(s not in keys for s in syms):   # instrument list is downloaded only when a new stock appears
        from run_swing_research import equities
        allk = dict(equities(api))
        keys.update({s: allk[s] for s in syms if s in allk})
    qs = api.quotes([keys[s] for s in syms if s in keys])
    prices = {}
    for s in syms:
        q = qs.get(keys.get(s, ""))
        if not q or not q.get("last_price"):
            continue
        o = q.get("ohlc") or {}
        prev = (q["last_price"] - q["net_change"]) if q.get("net_change") is not None else None
        prices[s] = {"ltp": q["last_price"], "open": o.get("open"), "high": o.get("high"), "low": o.get("low"),
                     "chg_pct": round(q["net_change"] / prev * 100, 2) if prev else None}
    now = pd.Timestamp.now(tz=config.TZ)
    OUT.write_text(json.dumps({"updated": f"{now:%Y-%m-%d %H:%M}", "prices": prices, "keys": keys}, indent=1),
                   encoding="utf-8")
    print(f"Swing live prices: {len(prices)} of {len(syms)} stocks.")


if __name__ == "__main__":
    main()
