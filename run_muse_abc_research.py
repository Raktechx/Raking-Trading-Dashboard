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
import re
from datetime import date, datetime, timedelta, timezone
import statistics
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BOUNDARY = "2026-12-23T06:04:52Z"
MIN_CELL = 20
CUTOFFS = (60, 65, 70, 75, 80)
GRADES = ("A", "B", "C")
SWING_COST = 0.003
BOUNDARY_DT = datetime(2026, 12, 23, 6, 4, 52, tzinfo=timezone.utc)
IST = timezone(timedelta(hours=5, minutes=30))
BOOTSTRAP_REPS = 10000
BOOTSTRAP_SEED = 20261223


def load_signals(path=None):
    data = json.loads((path or ROOT / "data" / "signals.json").read_text())
    rows = list(data.values()) if isinstance(data, dict) else data
    return rows


def day_block_ci(pairs, seed=BOOTSTRAP_SEED, reps=BOOTSTRAP_REPS):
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
        return {"n": 0, "days": 0, "wins": 0, "losses": 0, "flat": 0,
                "mean": None, "pf": None, "total": 0.0,
                "ci": (None, None), "top3_share": None, "too_small": True}
    pos = sum(v for v in vals if v > 0)
    neg = -sum(v for v in vals if v < 0)
    top3 = sum(sorted(vals, reverse=True)[:3])
    return {
        "n": len(vals), "days": len({d for d, _ in pairs}),
        "wins": sum(v > 0 for v in vals), "losses": sum(v < 0 for v in vals),
        "flat": sum(v == 0 for v in vals),
        "mean": statistics.fmean(vals),
        "pf": (pos / neg) if neg > 0 else None,
        "total": sum(vals), "ci": day_block_ci(pairs),
        "top3_share": (top3 / pos) if pos > 0 else None,
        "too_small": len(vals) < MIN_CELL,
    }


def fmt(s, unit="R", eligible=None):
    elig = "" if eligible is None else f"eligible={eligible} "
    if s["n"] == 0:
        return elig + "closed n=0 W/L=0/0 too small"
    ci = s["ci"]
    ci_txt = "CI n/a" if ci[0] is None else f"day-block95% [{ci[0]:+.3f},{ci[1]:+.3f}]"
    pf = "n/a" if s["pf"] is None else f"{s['pf']:.2f}"
    top3 = "n/a" if s["top3_share"] is None else f"{s['top3_share']:.0%}"
    flag = " TOO SMALL" if s["too_small"] else ""
    return (f"{elig}closed n={s['n']} W/L={s['wins']}/{s['losses']} flat={s['flat']} "
            f"days={s['days']} mean={s['mean']:+.3f}{unit} "
            f"PF={pf} total={s['total']:+.2f}{unit} {ci_txt} top3={top3}{flag}")


def stock_closed(rows):
    return [r for r in rows if r.get("group") == "STOCK"
            and r.get("alt_result") in ("SL", "TP", "TIME")
            and r.get("alt_r") is not None]


def parse_created_at(value):
    """Timezone-aware parse; naive ledger timestamps are IST. Invalid -> None."""
    if not isinstance(value, str) or not value.strip():
        return None
    txt = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(txt)
    except ValueError:
        return None
    return dt.replace(tzinfo=IST) if dt.tzinfo is None else dt


def prospective_count(rows):
    need = ("id", "created_at", "group", "index", "day", "signal_time",
            "strike", "side", "opt_entry", "alt_result", "alt_exit_premium",
            "alt_exit_time", "alt_risk_premium", "expiry", "lot_size")
    count = 0
    for r in rows:
        created = parse_created_at(r.get("created_at"))
        if (r.get("group") == "STOCK" and created is not None
                and created >= BOUNDARY_DT
                and all(r.get(k) is not None for k in need)):
            count += 1
    return count


def current_grade(score):
    """Current raking/quality.py bands: A>=80, B>=65, C>=40, D<40."""
    if score is None:
        return None
    return "A" if score >= 80 else "B" if score >= 65 else "C" if score >= 40 else "D"


def block_labels(row):
    """Multi-label categories from semicolon-separated block_reason text."""
    labels = []
    for part in str(row.get("block_reason") or "").split(";"):
        label = re.split(r"[:()]", part.strip())[0].strip().lower()
        if label and label not in labels:
            labels.append(label)
    return labels

def report(rows, swing):
    out = []
    out.append("Muse A/B/C descriptive research - card #92 (paper only, edge NOT proven)")
    out.append("Protocols: 7982729976 + 7982906289 + 7988754011; train 16Nov-10Dec, test 11Dec+")
    out.append(f"Bootstrap provenance: day-block percentile 95% CI, {BOOTSTRAP_REPS} resamples, "
               f"seed {BOOTSTRAP_SEED}, whole trading days resampled with replacement.")
    stock = [r for r in rows if r.get("group") == "STOCK"]
    closed = stock_closed(rows)
    out.append(f"\nA STOCK OPTIONS (historical gross/modelled alt_r only; no net claim)")
    out.append(f"STOCK rows={len(stock)} closed Method-B={len(closed)} "
               f"open/other={len(stock)-len(closed)} prospective qualified n={prospective_count(rows)} "
               f"(boundary {BOUNDARY}; net reporting waits for >=20 closed/cell + 20 trading days)")
    no_rules = sum(r.get("rules_version") is None for r in stock)
    stored_a_70s = sum(r.get("grade") == "A" and 70 <= (r.get("score") or 0) < 80
                       for r in stock)
    out.append(f"Historical grade caveat: {no_rules}/{len(stock)} STOCK rows lack rules_version; "
               f"{stored_a_70s} stored-A rows score 70-79 vs current A>=80. "
               "Stored grade is historical, not current-rule grade.")
    pairs = [(r["day"], r["alt_r"]) for r in closed]
    out.append("ALL closed: " + fmt(stats(pairs)))
    for label, sel in (("train<=2026-12-10", lambda r: r["day"] <= "2026-12-10"),
                       ("test>=2026-12-11", lambda r: r["day"] >= "2026-12-11"),
                       ("not-blocked (no sent_tg field; delivery unconfirmed)", lambda r: not r.get("blocked")),
                       ("blocked", lambda r: bool(r.get("blocked")))):
        out.append(f"{label}: " + fmt(stats([(r["day"], r["alt_r"]) for r in closed if sel(r)])))
    out.append("Full grid stored-grade x score cutoff (all cells, no selection):")
    for grade in GRADES:
        for cut in CUTOFFS:
            elig = [r for r in stock if r.get("grade") == grade
                    and (r.get("score") or 0) >= cut]
            sel = [(r["day"], r["alt_r"]) for r in closed
                   if r.get("grade") == grade and (r.get("score") or 0) >= cut]
            out.append(f"  grade {grade} score>={cut}: " + fmt(stats(sel), eligible=len(elig)))
    out.append("Marginals:")
    for grade in GRADES:
        elig = [r for r in stock if r.get("grade") == grade]
        sel = [(r["day"], r["alt_r"]) for r in closed if r.get("grade") == grade]
        out.append(f"  grade {grade}: " + fmt(stats(sel), eligible=len(elig)))
    for cut in CUTOFFS:
        elig = [r for r in stock if (r.get("score") or 0) >= cut]
        sel = [(r["day"], r["alt_r"]) for r in closed if (r.get("score") or 0) >= cut]
        out.append(f"  score>={cut}: " + fmt(stats(sel), eligible=len(elig)))

    out.append("Current-score-derived grade sensitivity (A>=80 B>=65 C>=40 D<40; all cells):")
    for grade in ("A", "B", "C", "D"):
        for cut in CUTOFFS:
            elig = [r for r in stock if current_grade(r.get("score")) == grade
                    and (r.get("score") or 0) >= cut]
            sel = [(r["day"], r["alt_r"]) for r in closed
                   if current_grade(r.get("score")) == grade and (r.get("score") or 0) >= cut]
            out.append(f"  current grade {grade} score>={cut}: "
                       + fmt(stats(sel), eligible=len(elig)))
    out.append("Multi-label block-reason analysis (a row can appear in multiple labels; "
               "eligible=blocked STOCK rows with label):")
    labels = sorted({label for r in stock if r.get("blocked") for label in block_labels(r)})
    for label in labels:
        elig = [r for r in stock if r.get("blocked") and label in block_labels(r)]
        sel = [(r["day"], r["alt_r"]) for r in closed
               if r.get("blocked") and label in block_labels(r)]
        out.append(f"  {label}: " + fmt(stats(sel), eligible=len(elig)))
    out.append("Weekly descriptive rows (ISO week of signal day; NOT a walk-forward validation - "
               "no sequential refit/forward-only evaluation performed, genuine walk-forward unavailable here):")
    weeks = sorted({date.fromisoformat(r["day"]).isocalendar()[:2] for r in closed})
    for year, week in weeks:
        elig = [r for r in stock
                if date.fromisoformat(r["day"]).isocalendar()[:2] == (year, week)]
        sel = [(r["day"], r["alt_r"]) for r in closed
               if date.fromisoformat(r["day"]).isocalendar()[:2] == (year, week)]
        out.append(f"  {year}-W{week:02d}: " + fmt(stats(sel), eligible=len(elig)))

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
    def swing_pairs(sel):
        return [(r.get("exit_date") or r.get("signal"), r["ret"] - SWING_COST)
                for r in sel if r.get("ret") is not None]
    turnover_fields = ("turnover", "turnover_cr", "avg_turnover_cr")
    turnover_known = [r for r in closed_s
                      if any(r.get(k) is not None for k in turnover_fields)]
    strong_rows = [r for r in closed_s if (r.get("rsi2") or 99) < 2]
    shadow_rows = [r for r in closed_s if 2 <= (r.get("rsi2") or 99) < 5]
    verified_strong = [r for r in strong_rows if r in turnover_known and
                       max(r.get(k) or 0 for k in turnover_fields) >= 10]
    out.append("Cohort definitions kept separate: (1) equity-share cohort, "
               "(2) ATM-call overlay cohort; share returns are never substituted for overlay P&L.")
    out.append(f"Turnover eligibility audit: ledger turnover field present on "
               f"{len(turnover_known)}/{len(closed_s)} closed rows; frozen turnover>=10cr "
               f"therefore unverifiable from this ledger alone. RSI2<2 closed={len(strong_rows)}, "
               f"fully verified Strong+turnover closed={len(verified_strong)} "
               "(unknown, not zero, where turnover is absent).")
    out.append("Equity-share cohort, all closed net modelled (ret-0.30%): "
               + fmt(stats(swing_pairs(closed_s)), unit="", eligible=len(closed_s)))
    out.append("Equity-share Strong RSI2<2 subset (turnover unverified): "
               + fmt(stats(swing_pairs(strong_rows)), unit="", eligible=len(strong_rows)))
    out.append("Equity-share shadow RSI2 2-<5 subset (record-only): "
               + fmt(stats(swing_pairs(shadow_rows)), unit="", eligible=len(shadow_rows)))
    overlay = [r for r in closed_s if r.get("opt")]
    out.append(f"ATM-call overlay cohort: eligible closed records={len(overlay)}; "
               "overlay P&L unavailable (no entry/exit premium fields), not estimated from shares.")
    out.append(f"exit reasons={dict(Counter(r.get('why') for r in closed_s))}")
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
