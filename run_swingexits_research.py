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
    t = deep.simulate(p, deep.signals(p), sl_atr=6.0)
    t["kind"] = t.why.map({"TP": "TARGET", "TPgap": "TARGET", "SL": "STOP", "SLgap": "STOP", "SL0": "STOP", "TIME": "TIME"})
    print("Live rule 2022 - today, every signal, cost 0.30%. Stop incl. gap-downs; time = 10th-day close.")
    print(line(t, "ALL"))
    for y, g in t.groupby("year"):
        print(line(g, str(y)))
    print("Stop detail:", t[t.kind == "STOP"].why.value_counts().to_dict(),
          "| avg days held by exit:", t.groupby("kind").days.mean().round(1).to_dict())
    print("Time exits that ended positive:", f"{(t[t.kind == 'TIME'].ret > 0).mean() * 100:.0f}%")
    bars.OUT.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
