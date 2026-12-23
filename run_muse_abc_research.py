"""Muse A/B/C descriptive research (card #92, role split 23 Dec 2026).

Descriptive only, paper only. Frozen protocols: #92 comments 7982729976,
7982906289, 7988754011; Claude defaults 7982670103 / 7988606353.
A stock: historical Method-B alt_r is GROSS/modelled (no entry/exit premium
path), so no net claim. Prospective Method-B cohort boundary
2026-12-23T06:04:52Z; reported only as a count until >=20 closed per cell.
B index: descriptive-only, #50 frozen tests unchanged, no chop candidate.
C swing: frozen Strong RSI(2)<2 / turnover>=10cr; ledger history descriptive,
equity cost model 0.30% round trip; ATM-call P&L unavailable (no premiums).
Cells with <20 closed are marked too small. No live/Telegram change.
"""
from __future__ import annotations

import json
import random
import statistics
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BOUNDARY = "2026-12-23T06:04:52Z"
MIN_CELL = 20
CUTOFFS = (60, 65, 70, 75, 80)
GRADES = ("A", "B", "C")
SWING_COST = 0.003


def load_signals(path=None):
    data = json.loads((path or ROOT / "data" / "signals.json").read_text())
    rows = list(data.values()) if isinstance(data, dict) else data
    return rows


def day_block_ci(pairs, seed=42, reps=2000):
    """95% CI for mean value, resampling whole days. pairs=[(day,value)]."""
    by_day = defaultdict(list)
    for day, value in pairs:
        by_day[day].append(value)
    days = sorted(by_day)
    if len(days) < 2:
        return (None, None)
    rng = random.Random(seed)
    means = []
    for _ in range(reps):
        vals = []
        for _ in days:
            vals.extend(by_day[rng.choice(days)])
        means.append(statistics.fmean(vals))
    means.sort()
    return (means[int(0.025 * reps)], means[int(0.975 * reps) - 1])


def stats(pairs):
    """pairs=[(day,value)] -> descriptive dict; PF on value units."""
    vals = [v for _, v in pairs]
    if not vals:
        return {"n": 0, "days": 0, "mean": None, "pf": None, "total": 0.0,
                "ci": (None, None), "top3_share": None, "too_small": True}
    pos = sum(v for v in vals if v > 0)
    neg = -sum(v for v in vals if v < 0)
    top3 = sum(sorted(vals, reverse=True)[:3])
    return {
        "n": len(vals), "days": len({d for d, _ in pairs}),
        "mean": statistics.fmean(vals),
        "pf": (pos / neg) if neg > 0 else None,
        "total": sum(vals), "ci": day_block_ci(pairs),
        "top3_share": (top3 / pos) if pos > 0 else None,
        "too_small": len(vals) < MIN_CELL,
    }


def fmt(s, unit="R"):
    if s["n"] == 0:
        return "n=0 too small"
    ci = s["ci"]
    ci_txt = "CI n/a" if ci[0] is None else f"day-block95% [{ci[0]:+.3f},{ci[1]:+.3f}]"
    pf = "n/a" if s["pf"] is None else f"{s['pf']:.2f}"
    top3 = "n/a" if s["top3_share"] is None else f"{s['top3_share']:.0%}"
    flag = " TOO SMALL" if s["too_small"] else ""
    return (f"n={s['n']} days={s['days']} mean={s['mean']:+.3f}{unit} "
            f"PF={pf} total={s['total']:+.2f}{unit} {ci_txt} top3={top3}{flag}")


def stock_closed(rows):
    return [r for r in rows if r.get("group") == "STOCK"
            and r.get("alt_result") in ("SL", "TP", "TIME")
            and r.get("alt_r") is not None]


def prospective_count(rows):
    need = ("id", "created_at", "group", "index", "day", "signal_time",
            "strike", "side", "opt_entry", "alt_result", "alt_exit_premium",
            "alt_exit_time", "alt_risk_premium", "expiry", "lot_size")
    return sum(1 for r in rows if r.get("group") == "STOCK"
               and str(r.get("created_at", "")) >= "2026-12-23 11:34:52"
               and all(r.get(k) is not None for k in need))


def report(rows, swing):
    out = []
    out.append("Muse A/B/C descriptive research - card #92 (paper only, edge NOT proven)")
    out.append("Protocols: 7982729976 + 7982906289 + 7988754011; train 16Nov-10Dec, test 11Dec+")
    stock = [r for r in rows if r.get("group") == "STOCK"]
    closed = stock_closed(rows)
    out.append(f"\nA STOCK OPTIONS (historical gross/modelled alt_r only; no net claim)")
    out.append(f"STOCK rows={len(stock)} closed Method-B={len(closed)} "
               f"open/other={len(stock)-len(closed)} prospective qualified n={prospective_count(rows)} "
               f"(boundary {BOUNDARY}; net reporting waits for >=20 closed/cell + 20 trading days)")
    pairs = [(r["day"], r["alt_r"]) for r in closed]
    out.append("ALL closed: " + fmt(stats(pairs)))
    for label, sel in (("train<=2026-12-10", lambda r: r["day"] <= "2026-12-10"),
                       ("test>=2026-12-11", lambda r: r["day"] >= "2026-12-11"),
                       ("sent", lambda r: not r.get("blocked")),
                       ("blocked", lambda r: bool(r.get("blocked")))):
        out.append(f"{label}: " + fmt(stats([(r["day"], r["alt_r"]) for r in closed if sel(r)])))
    out.append("Full grid stored-grade x score cutoff (all cells, no selection):")
    for grade in GRADES:
        for cut in CUTOFFS:
            sel = [(r["day"], r["alt_r"]) for r in closed
                   if r.get("grade") == grade and (r.get("score") or 0) >= cut]
            out.append(f"  grade {grade} score>={cut}: " + fmt(stats(sel)))
    out.append("Marginals:")
    for grade in GRADES:
        sel = [(r["day"], r["alt_r"]) for r in closed if r.get("grade") == grade]
        out.append(f"  grade {grade}: " + fmt(stats(sel)))
    for cut in CUTOFFS:
        sel = [(r["day"], r["alt_r"]) for r in closed if (r.get("score") or 0) >= cut]
        out.append(f"  score>={cut}: " + fmt(stats(sel)))

    idx = [r for r in rows if r.get("group") == "INDEX"]
    out.append(f"\nB INDEX OPTIONS (descriptive-only; #50 frozen tests unchanged; no chop candidate)")
    out.append(f"INDEX rows={len(idx)} by index={dict(Counter(r.get('index') for r in idx))} "
               f"results={dict(Counter(r.get('result') for r in idx))}")
    ipairs = [(r["day"], r["r"]) for r in idx if r.get("r") is not None]
    out.append("INDEX closed r (gross ledger r, too small for any claim): " + fmt(stats(ipairs)))
    out.append("Blocked on: WP2 day/scan denominator, option-candle coverage, point-in-time VIX/strata.")

    out.append(f"\nC SWING (frozen Strong RSI2<2, turnover>=10cr; history descriptive, holdout from 2026-12-24)")
    closed_s = swing.get("closed", [])
    out.append(f"ledger closed={len(closed_s)} open={len(swing.get('open', []))} "
               f"pending={len(swing.get('pending', []))} events={len(swing.get('log', []))}")
    spairs = [(r.get("exit_date") or r.get("signal"), r["ret"] - SWING_COST)
              for r in closed_s if r.get("ret") is not None]
    out.append("Equity closed net modelled (ret-0.30%): " + fmt(stats(spairs), unit=""))
    strong = [(r.get("exit_date") or r.get("signal"), r["ret"] - SWING_COST)
              for r in closed_s if r.get("ret") is not None and (r.get("rsi2") or 99) < 2]
    out.append("Equity Strong RSI2<2 subset: " + fmt(stats(strong), unit=""))
    out.append(f"exit reasons={dict(Counter(r.get('why') for r in closed_s))} "
               f"ATM-call overlay records={sum(1 for r in closed_s if r.get('opt'))} "
               "overlay P&L unavailable (no entry/exit premium fields)")
    out.append("WP5 gate 100+ closed / 30+ weeks not met. No edge claim, no live change.")
    return "\n".join(out) + "\n"


def main():
    rows = load_signals()
    swing = json.loads((ROOT / "data" / "pullback_signals.json").read_text())
    text = report(rows, swing)
    (ROOT / "data" / "muse_abc_research.txt").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
