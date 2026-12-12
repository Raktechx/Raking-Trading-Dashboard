"""Swing exit breakdown 2022 - today for the LIVE rule (limit 2% below close, SL 6 ATR, TP 2 ATR, 10-day time exit).

Fetches the daily bars itself (same as run_swingbars_research.py), then counts how each trade ended:
TP / TPgap (target), SL / SLgap / SL0 (stop), TIME (10-day exit). Research only, no orders, no token printed.
Run on GitHub: Actions -> "Raking the Trader - backtest" -> years = swingexits.
"""
import pandas as pd

import run_swingbars_research as bars
import run_swingdeep_research as deep


def line(t, label):
    n = len(t)
    g = t.groupby("kind").ret.agg(["size", "mean"])
    parts = [f"{k} {int(r['size'])} ({r['size'] / n * 100:.0f}%, avg {r['mean'] * 100:+.1f}%)" for k, r in g.iterrows()]
    return f"{label:6s} n{n:4d} | win {(t.ret > 0).mean() * 100:.0f}% | " + " | ".join(parts)


def main() -> None:
    bars.main()
    p = deep.load()
    m = {"TP": "TARGET", "TPgap": "TARGET", "SL": "STOP", "SLgap": "STOP", "SL0": "STOP", "TIME": "TIME"}
    print("2022 - today, every signal, 2% limit, SL 6 ATR, TP 2 ATR, 10-day exit, cost 0.30%.")
    for nm, nifty in (("OLD rule (Nifty > 50d filter)", True), ("NEW rule (no Nifty filter)", False)):
        t = deep.simulate(p, deep.signals(p, need_nifty=nifty), sl_atr=6.0)
        t["kind"] = t.why.map(m)
        print(nm)
        print(line(t, "ALL"))
        print("  stops:", t[t.kind == "STOP"].why.value_counts().to_dict(), "| avg days:", t.groupby("kind").days.mean().round(1).to_dict(),
              "| time exits positive:", f"{(t[t.kind == 'TIME'].ret > 0).mean() * 100:.0f}%",
              "| total %:", round(t.ret.sum() * 100), "| avg %:", round(t.ret.mean() * 100, 2), "| worst %:", round(t.ret.min() * 100, 1))
    bars.OUT.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
