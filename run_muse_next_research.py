"""Muse next research tasks (Claude lead tasks 23 Dec 2026, card #92).

Paper/research only, no live/strategy/Telegram change.
1) Swing C: pre-registration #92 comment 7988754011, amendment 7989389678;
   descriptive run merged PR #99. This adds the required 0/0.5/1% per-side
   slippage sensitivity (fills.py) on top of the 0.30% baseline, per
   ChatGPT follow-up 7989404845. Holdout starts 2026-12-24.
2) Stock A tracker: appends (idempotently, one line per date) prospective
   Method-B closed counts per stored-grade x score-cutoff cell, so the
   >=20-closed-per-cell gate is visible. Counts only, no net claim.
3) Index B: descriptive zero-signal days from data/signals.json, #50 frozen
   tests unchanged. Feature audit is explicit: VWAP/EMA/opening-range
   features are NOT stored for zero-signal days, so no chop rule is fitted.
"""
from __future__ import annotations

import json
import random
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from raking.fills import worsen_entry, worsen_exit

ROOT = Path(__file__).resolve().parent
BOUNDARY_DT = datetime(2026, 12, 23, 6, 4, 52, tzinfo=timezone.utc)
IST = timezone(timedelta(hours=5, minutes=30))
GRADES = ("A", "B", "C")
CUTOFFS = (60, 65, 70, 75, 80)
MIN_CELL = 20
SWING_COST = 0.003
SLIPPAGES = (0.0, 0.5, 1.0)
NEED = ("id", "created_at", "group", "index", "day", "signal_time", "strike",
        "side", "opt_entry", "alt_result", "alt_exit_premium",
        "alt_exit_time", "alt_risk_premium", "expiry", "lot_size")


def load_rows(path=None):
    data = json.loads((path or ROOT / "data" / "signals.json").read_text())
    return list(data.values()) if isinstance(data, dict) else data


def parse_created_at(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.replace(tzinfo=IST) if dt.tzinfo is None else dt


def prospective_closed(rows):
    out = []
    for r in rows:
        created = parse_created_at(r.get("created_at"))
        if (r.get("group") == "STOCK" and created is not None
                and created >= BOUNDARY_DT
                and r.get("alt_result") in ("SL", "TP", "TIME")
                and all(r.get(k) is not None for k in NEED)):
            out.append(r)
    return out


def cell_counts(rows):
    closed = prospective_closed(rows)
    cells = {}
    for g in GRADES:
        for c in CUTOFFS:
            cells[f"{g}>={c}"] = sum(
                1 for r in closed if r.get("grade") == g
                and (r.get("score") or 0) >= c)
    return cells


def tracker_line(rows, on=None):
    on = on or date.today().isoformat()
    cells = cell_counts(rows)
    ready = [k for k, v in cells.items() if v >= MIN_CELL]
    body = " ".join(f"{k}={v}" for k, v in cells.items())
    return (f"{on} prospective_closed_total={len(prospective_closed(rows))} "
            f"cells_at_{MIN_CELL}={len(ready)}/{len(cells)} {body}")


def append_tracker(rows, path=None, on=None):
    """One line per date; re-running same date replaces that line."""
    path = path or ROOT / "data" / "methodb_tracker.txt"
    on = on or date.today().isoformat()
    lines = []
    if path.exists():
        lines = [ln for ln in path.read_text().splitlines()
                 if ln and not ln.startswith(on + " ")]
    lines.append(tracker_line(rows, on))
    path.write_text("\n".join(sorted(lines)) + "\n")
    return lines[-1]


def index_zero_signal(rows):
    days = sorted({r["day"] for r in rows if r.get("day")})
    idx = [r for r in rows if r.get("group") == "INDEX"]
    by_day = Counter(r["day"] for r in idx)
    zero_days = [d for d in days if by_day.get(d, 0) == 0]
    per_index = {}
    for name in ("NIFTY", "BANKNIFTY", "SENSEX"):
        present = {r["day"] for r in idx if r.get("index") == name}
        per_index[name] = {"signal_days": len(present),
                           "zero_days": len(days) - len(present),
                           "rows": sum(1 for r in idx if r.get("index") == name)}
    # Feature availability on INDEX rows (zero days have no index row at all).
    feats = {}
    for f in ("vwap", "entry", "orb_high", "orb_low", "or_width_atr",
              "nifty_or", "nifty_trend", "vix_at"):
        feats[f] = sum(1 for r in idx if r.get(f) is not None)
    ema_fields = sorted({k for r in rows for k in r if "ema" in k.lower()})
    return {"days": days, "zero_days": zero_days, "per_index": per_index,
            "index_rows": len(idx), "feature_present_on_index_rows": feats,
            "ema_fields_anywhere": ema_fields}


def swing_sensitivity(swing):
    """Equity cohort net returns: 0.30% baseline + fills.py slippage/side.

    Sensitivity is additional to (never replaces) the 0.30% round-trip
    baseline; costs.py has no equity-share function and is not used here.
    ATM overlay stays unavailable without actual entry/exit premiums.
    """
    closed = [r for r in swing.get("closed", [])
              if r.get("entry") and r.get("exit") and r.get("ret") is not None]
    def rsi2(r):
        v = r.get("rsi2")
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    cohorts = {
        "all": closed,
        # RSI2-only proxy: turnover is absent on closed rows, so this is
        # NOT the verified frozen Strong cohort (RSI2<2 AND turnover>=10cr).
        "rsi2_lt2_turnover_unverified": [
            r for r in closed if rsi2(r) is not None and rsi2(r) < 2],
        "shadow_rsi2_2_to_lt5": [
            r for r in closed if rsi2(r) is not None and 2 <= rsi2(r) < 5],
    }
    out = {}
    for name, sel in cohorts.items():
        out[name] = {}
        for slip in SLIPPAGES:
            vals = [worsen_exit(r["exit"], slip) / worsen_entry(r["entry"], slip)
                    - 1 - SWING_COST for r in sel]
            pos = sum(v for v in vals if v > 0)
            neg = -sum(v for v in vals if v < 0)
            # Day-block 95% CI of mean, resampling distinct entry days
            # (fallback signal day); frozen 10000/seed20261223. Unavailable
            # with <2 distinct days.
            by_day = {}
            for r, v in zip(sel, vals):
                by_day.setdefault(r.get("entry_date") or r.get("signal"), []).append(v)
            days = sorted(d for d in by_day if d)
            ci = None
            if len(days) >= 2:
                rng = random.Random(20261223)
                means = []
                for _ in range(10000):
                    sample = [v for _ in days
                              for v in by_day[rng.choice(days)]]
                    means.append(sum(sample) / len(sample))
                means.sort()
                ci = (means[int(0.025 * len(means))],
                      means[min(len(means) - 1, int(0.975 * len(means)))])
            out[name][slip] = {
                "n": len(vals), "wins": sum(v > 0 for v in vals),
                "losses": sum(v < 0 for v in vals),
                "mean": sum(vals) / len(vals) if vals else None,
                "total": sum(vals),
                "pf": pos / neg if neg else None,
                "distinct_days": len(days), "day_block_ci95": ci,
                "turnover_known": sum(
                    1 for r in sel if r.get("turnover") is not None),
            }
    out["overlay_records"] = sum(1 for r in closed if r.get("opt"))
    return out


def report(rows, swing=None):
    z = index_zero_signal(rows)
    cells = cell_counts(rows)
    lines = [
        "Muse next research tasks - card #92 (paper only, edge NOT proven)",
        "Swing C: pre-registration #92 7988754011 + amendment 7989389678; "
        "descriptive run merged PR #99; holdout from 2026-12-24, WP5 gate "
        "100+ closed/30+ weeks not met. No live change.",
        "",
        "SWING C SLIPPAGE SENSITIVITY (equity cohort; 0.30% baseline kept, "
        "fills.py worsen_entry/worsen_exit per side on top; n<20 too small; "
        "entry/exit prices used, so 0% differs slightly from #99 rounded ret; "
        "rsi2_lt2_turnover_unverified is an RSI2-only proxy, NOT verified "
        "frozen Strong (turnover absent on closed rows); day-block CI95 "
        "10000 resamples seed20261223 by entry day)",
    ]
    if swing is not None:
        sens = swing_sensitivity(swing)
        for name in ("all", "rsi2_lt2_turnover_unverified",
                         "shadow_rsi2_2_to_lt5"):
            for slip in SLIPPAGES:
                v = sens[name][slip]
                mean = "n/a" if v["mean"] is None else f"{v['mean']:+.4f}"
                pf = "n/a" if v["pf"] is None else f"{v['pf']:.2f}"
                ci = ("unavailable (<2 distinct days)"
                      if v["day_block_ci95"] is None else
                      f"[{v['day_block_ci95'][0]:+.4f},"
                      f"{v['day_block_ci95'][1]:+.4f}]")
                lines.append(
                    f"{name} slip={slip}%/side: n={v['n']} "
                    f"distinct_entry_days={v['distinct_days']} "
                    f"turnover_known={v['turnover_known']}/{v['n']} "
                    f"W/L={v['wins']}/{v['losses']} mean_net={mean} "
                    f"day_block_CI95={ci} "
                    f"total_net={v['total']:+.4f} PF={pf} TOO SMALL")
        lines.append(
            f"ATM-call overlay: records={sens['overlay_records']}; net P&L "
            "unavailable (no actual entry/exit premiums; costs.py/fills.py "
            "only if premiums exist), never substituted from shares.")
    lines += [
        "",
        "STOCK A METHOD-B TRACKER (counts only; net waits >=20 closed/cell)",
        tracker_line(rows),
        "cells: " + ", ".join(f"{k}={v}" for k, v in cells.items()),
        "",
        "INDEX B ZERO-SIGNAL DAYS (descriptive only; #50 frozen tests unchanged)",
        f"signal-ledger days={len(z['days'])} ({z['days'][0]}..{z['days'][-1]}) "
        f"index_rows={z['index_rows']} zero-index-signal days="
        f"{len(z['zero_days'])}/{len(z['days'])}",
        "zero days: " + ", ".join(z["zero_days"]),
    ]
    for name, s in z["per_index"].items():
        lines.append(f"{name}: rows={s['rows']} signal_days={s['signal_days']} "
                     f"zero_days={s['zero_days']}/{len(z['days'])}")
    lines += [
        "Feature audit (present on INDEX signal rows only; zero-signal days "
        "have no index row, so their VWAP distance / EMA tangle / opening-"
        "range width are unavailable in this ledger): "
        + ", ".join(f"{k}={v}/{z['index_rows']}"
                    for k, v in z["feature_present_on_index_rows"].items())
        + f"; EMA fields anywhere={z['ema_fields_anywhere'] or 'none'}",
        "Denominator caveat: ledger days are days with >=1 recorded signal; "
        "true trading/scan days (incl. 2026-12-23, no rows) need the WP2 "
        "day/scan denominator, still blocked. No chop candidate fitted, "
        "no rule change proposed.",
    ]
    return "\n".join(lines) + "\n"


def main():
    rows = load_rows()
    swing = json.loads((ROOT / "data" / "pullback_signals.json").read_text())
    append_tracker(rows)
    out = ROOT / "data" / "muse_next_research.txt"
    out.write_text(report(rows, swing))
    print(out.read_text())


if __name__ == "__main__":
    main()
