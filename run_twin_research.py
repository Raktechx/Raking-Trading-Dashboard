"""Experiment 1: honest-fills + counterfactual twin research (issue #36).

Research only. No live change, no orders.

Pre-registered hypotheses (frozen before running, 21 Dec 2026):
H1: Stored paper P&L overstates achievable P&L because fills assume screen
    prices; paired slippage scenarios will reduce PF monotonically.
H2: Correcting STT to 0.15% from Apr 2026 reduces net P&L vs the 0.10%
    rate still in raking/analysis.py COSTS.
H3: A delayed/worse entry (proxy: entry premium worsened by 1/2/5%, exit
    unchanged) materially reduces avg R. This is a PROXY, not a true
    next-bar fill: stored signals have no next-bar option candle. True
    next-bar and ATM-vs-ITM twins need option candles via backtest.yml
    (Upstox, Actions only) and are NOT fabricated here.

Metrics per variant: n, win%, avg R (premium R: net P&L / ((opt_entry-opt_sl)*lot)
where premium risk exists, else excluded from R), PF (rupees), max drawdown (rupees, day
order), day-block bootstrap 95% CI for mean net P&L (resample days).
Variants tried: listed in output. Data: data/signals.json closed trades.
Run: python run_twin_research.py  (or Actions backtest years=twin)
"""
from __future__ import annotations

import json
import random
from collections import defaultdict
from pathlib import Path

CLOSED = ("TP", "SL", "TIME")
SLIPPAGES = (0.0, 0.3, 0.5, 1.0, 2.0)      # % each side
ENTRY_WORSEN = (0.0, 1.0, 2.0, 5.0)       # % worse entry premium (proxy)
STT_STEP_DAY = "2026-04-01"


def stt_pct(day: str, corrected: bool) -> float:
    return 0.15 if (corrected and day >= STT_STEP_DAY) else 0.10


def net_pnl(s: dict, slippage_pct: float, entry_worsen_pct: float,
            corrected_stt: bool) -> float:
    lot = float(s["lot_size"])
    entry = float(s["opt_entry"]) * (1 + entry_worsen_pct / 100)
    exit_ = float(s["opt_exit"])
    gross = (exit_ - entry) * lot
    buy, sell = entry * lot, exit_ * lot
    brk = 40.0
    exch = (buy + sell) * 0.0355 / 100
    cost = (brk + exch + (brk + exch) * 0.18
            + sell * stt_pct(str(s["day"]), corrected_stt) / 100
            + buy * 0.003 / 100
            + (buy + sell) * slippage_pct / 100)
    return gross - cost


def metrics(rows: list[dict], pnls: list[float]) -> dict:
    n = len(pnls)
    wins = [p for p in pnls if p > 0]
    losses = -sum(p for p in pnls if p <= 0)
    eq = peak = dd = 0.0
    for p in pnls:
        eq += p
        peak = max(peak, eq)
        dd = min(dd, eq - peak)
    rs = [p / ((float(r["opt_entry"]) - float(r["opt_sl"]))
               * float(r["lot_size"]))
          for r, p in zip(rows, pnls)
          if r.get("opt_entry") and r.get("opt_sl")
          and float(r["opt_entry"]) > float(r["opt_sl"])]
    return {"n": n, "win": 100 * len(wins) / n if n else 0,
            "avg_r": sum(rs) / len(rs) if rs else float("nan"),
            "pf": (None if n == 0 else sum(wins) / losses if losses else float("inf")),
            "total": sum(pnls), "dd": dd}


def fmt_pf(pf) -> str:
    return "n/a" if pf is None else f"{pf:.2f}"


def day_block_ci(rows: list[dict], pnls: list[float], seed: int = 7,
                 reps: int = 2000) -> tuple[float, float]:
    by_day: dict[str, list[float]] = defaultdict(list)
    for r, p in zip(rows, pnls):
        by_day[str(r["day"])].append(p)
    days = list(by_day.values())
    if len(days) < 2:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    means = []
    for _ in range(reps):
        sample = [p for _ in days for p in rng.choice(days)]
        means.append(sum(sample) / len(sample))
    means.sort()
    return means[int(0.025 * reps)], means[int(0.975 * reps)]


def main() -> None:
    saved = json.loads(Path("data/signals.json").read_text(encoding="utf-8"))
    rows = [r for r in saved.values() if r.get("result") in CLOSED
            and r.get("opt_entry") and r.get("opt_exit") and r.get("lot_size")]
    rows.sort(key=lambda r: (str(r["day"]), str(r.get("signal_time") or "")))
    sent = [r for r in rows if not r.get("blocked")]
    print("Experiment 1: honest fills + counterfactual twins (research only)")
    print(f"Closed stored trades: {len(rows)} (sent {len(sent)}, "
          f"blocked {len(rows) - len(sent)}), days "
          f"{len({r['day'] for r in rows})}")
    print("Variants tried: 5 slippage x STT corrected, 4 entry-worsen proxy, "
          "1 uncorrected-STT baseline = 10. No other variants.")
    print("\n-- Sent trades, paired slippage (STT corrected) --")
    for slip in SLIPPAGES:
        pnls = [net_pnl(r, slip, 0.0, True) for r in sent]
        m = metrics(sent, pnls)
        lo, hi = day_block_ci(sent, pnls)
        print(f"slip {slip:.1f}%/side n={m['n']} win={m['win']:.0f}% "
              f"avgR={m['avg_r']:+.3f} PF={fmt_pf(m['pf'])} "
              f"total=Rs{m['total']:,.0f} maxDD=Rs{m['dd']:,.0f} "
              f"mean/day-block95%=[{lo:,.0f},{hi:,.0f}]")
    base = [net_pnl(r, 1.0, 0.0, False) for r in sent]
    corr = [net_pnl(r, 1.0, 0.0, True) for r in sent]
    print(f"\nSTT correction at 1% slippage: total Rs{sum(base):,.0f} -> "
          f"Rs{sum(corr):,.0f} (delta Rs{sum(corr) - sum(base):,.0f})")
    print("\n-- Sent trades, entry-worsen proxy (1% slippage, STT corrected) --")
    print("PROXY ONLY: exit unchanged; true next-bar needs option candles.")
    for w in ENTRY_WORSEN:
        pnls = [net_pnl(r, 1.0, w, True) for r in sent]
        m = metrics(sent, pnls)
        print(f"entry +{w:.0f}% n={m['n']} win={m['win']:.0f}% "
              f"avgR={m['avg_r']:+.3f} PF={fmt_pf(m['pf'])} total=Rs{m['total']:,.0f}")
    print(f"\nSent cohort: n_days={len({r['day'] for r in sent})}")
    top3 = sorted(corr, reverse=True)[:3]
    print(f"At 1% slippage: top-3 trades Rs{sum(top3):,.0f} "
          f"({100 * sum(top3) / sum(corr):.0f}% of total); "
          f"ex-top-3 total Rs{sum(corr) - sum(top3):,.0f}")
    for label, subset in (("index", [r for r in sent if r.get("index") in
                                     ("NIFTY", "BANKNIFTY", "SENSEX")]),
                          ("stock", [r for r in sent if r.get("index") not in
                                     ("NIFTY", "BANKNIFTY", "SENSEX")])):
        pnls = [net_pnl(r, 1.0, 0.0, True) for r in subset]
        m = metrics(subset, pnls)
        print(f"{label} split (1% slip): n={m['n']} win={m['win']:.0f}% "
              f"avgR={m['avg_r']:+.3f} PF={fmt_pf(m['pf'])} "
              f"total=Rs{m['total']:,.0f}")
    print("\nData gaps (not fabricated): no next-bar option candle, no bid/ask,")
    print("no ITM strike prices in stored signals. True next-bar / ATM-vs-ITM /")
    print("debit-spread twins require a backtest.yml run with Upstox option")
    print("candles (years=twin once that fetch is added) or forward shadow logging")
    print("of twin outcomes at signal time. Small sample: sent cohort is thin;")
    print("CIs above are the honest uncertainty, not a proof of edge.")


if __name__ == "__main__":
    main()
