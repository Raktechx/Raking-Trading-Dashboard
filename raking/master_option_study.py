"""Retrospective recorded-signal study. Offline only; no live promotion."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .costs import lot_size, opt_charges

TRAIN_START = "2026-11-16"
TRAIN_END = "2026-12-10"
TEST_START = "2026-12-11"
MIN_N = 20
BOOTSTRAPS = 1000
SLIPPAGE = (0.0, 0.005, 0.01)
CLOSED = {"TP", "SL", "TIME"}


def number(value: Any) -> float | None:
    """Reject non-finite and non-numeric records rather than imputing."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return float(value) if math.isfinite(value) else None
    except OverflowError:
        return None


def close_stamp(row: dict) -> datetime | None:
    """Intraday result timestamps, not the separate next-day h2 outcome."""
    try:
        start = datetime.strptime(row["day"] + " " + row["signal_time"], "%Y-%m-%d %H:%M")
        end = datetime.strptime(row["day"] + " " + row["exit_time"], "%Y-%m-%d %H:%M")
        return end if end >= start else None
    except (KeyError, TypeError, ValueError):
        return None


def visibility(row: dict) -> str:
    """Unblocked is not confirmed Telegram delivery or a real fill."""
    flag = row.get("blocked")
    if flag is True:
        return "blocked-counterfactual"
    if flag is None or flag is False:
        return "unblocked-recorded"
    return "unknown"


def trade(row: dict, slip: float) -> tuple[dict | None, str]:
    """Apply a one-lot round trip at recorded premiums with modeled adverse fills."""
    if row.get("result") not in CLOSED:
        return None, "not_closed"
    if type(slip) not in (float, int) or slip not in SLIPPAGE:
        return None, "unsupported_slippage"
    closed = close_stamp(row)
    if closed is None:
        return None, "invalid_close_timestamp"
    if row.get("side") not in {"CE", "PE"}:
        return None, "unknown_side"
    if not isinstance(row.get("index"), str) or not row["index"]:
        return None, "unknown_symbol"
    entry, exit_, stop, lot = (number(row.get(k)) for k in ("opt_entry", "opt_exit", "opt_sl", "lot_size"))
    if entry is None or exit_ is None or lot is None or entry <= 0 or exit_ < 0 or lot <= 0 or not lot.is_integer():
        return None, "missing_or_invalid_premium_lot"
    if stop is None or stop < 0 or stop >= entry:
        return None, "missing_or_invalid_option_risk"
    try:
        day, expiry = date.fromisoformat(row["day"]), date.fromisoformat(row["expiry"])
        if expiry < day:
            return None, "expired_contract"
        known = lot_size(row["index"], expiry)
        if row.get("group") == "INDEX" and known is None:
            return None, "unknown_index_lot"
        if known is not None and known != lot:
            return None, "lot_mismatch"
        paid, received = entry * (1 + slip), exit_ * (1 - slip)
        gross = (exit_ - entry) * lot
        gross_slipped = (received - paid) * lot
        costs = opt_charges(paid, received, lot, day, symbol=row["index"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None, "invalid_cost_input"
    risk = (entry - stop) * lot
    net = gross_slipped - costs
    if not all(map(math.isfinite, (risk, net, gross, gross_slipped, costs))) or risk <= 0:
        return None, "invalid_calculation"
    return {"day": row["day"], "closed": closed, "gross": gross, "gross_slipped": gross_slipped,
            "fees": costs, "net": net, "gross_r": gross / risk, "net_r": net / risk}, ""


def day_block_ci(trades: list[dict]) -> tuple[float | None, float | None]:
    """Cluster bootstrap mean net R/trade by signal day, 95% percentile interval."""
    days: dict[str, list[float]] = defaultdict(list)
    for row in trades:
        days[row["day"]].append(row["net_r"])
    if len(trades) < MIN_N or len(days) < 2:
        return None, None
    groups = [(math.fsum(x), len(x)) for _, x in sorted(days.items())]
    rng = random.Random(20261224)
    samples = []
    for _ in range(BOOTSTRAPS):
        selected = rng.choices(groups, k=len(groups))
        samples.append(math.fsum(s[0] for s in selected) / sum(s[1] for s in selected))
    samples.sort()
    return samples[int(0.025 * BOOTSTRAPS)], samples[int(0.975 * BOOTSTRAPS) - 1]


def drawdown(trades: list[dict]) -> float | None:
    """Net INR drawdown from ordered closes; aggregate same-minute ties."""
    if not trades or any(t["closed"] is None for t in trades):
        return None
    closes: dict[datetime, list[float]] = defaultdict(list)
    for row in trades:
        closes[row["closed"]].append(row["net"])
    equity = peak = worst = 0.0
    for _, values in sorted(closes.items()):
        equity += math.fsum(values)
        peak = max(peak, equity)
        worst = max(worst, peak - equity)
    return worst


def metrics(rows: list[dict], slip: float) -> dict:
    """Aggregate priced paper outcomes with coverage and evidence limits."""
    measured, missing = [], Counter()
    for row in rows:
        item, reason = trade(row, slip)
        if item is None:
            missing[reason] += 1
        else:
            measured.append(item)
    n = len(measured)
    net = [t["net"] for t in measured]
    wins = math.fsum(v for v in net if v > 0)
    losses = -math.fsum(v for v in net if v < 0)
    lo, hi = day_block_ci(measured)
    days = len({r["day"] for r in measured})
    closed_count = sum(r.get("result") in CLOSED for r in rows)
    return {"records": len(rows), "closed": closed_count,
            "priced_closed": n, "days": days,
            "missing": ";".join(f"{k}:{v}" for k, v in sorted(missing.items())),
            "delivery_confirmed": sum(r.get("tg_state") == "sent" and r.get("sent_tg") is True for r in rows),
            "delivery_unknown": sum(r.get("tg_state") is None for r in rows),
            "gross_inr": math.fsum(t["gross"] for t in measured) if n else None,
            "slipped_gross_inr": math.fsum(t["gross_slipped"] for t in measured) if n else None,
            "charges_inr": math.fsum(t["fees"] for t in measured) if n else None,
            "net_inr": math.fsum(net) if n else None,
            "gross_r_mean": statistics.mean(t["gross_r"] for t in measured) if n else None,
            "net_r_mean": statistics.mean(t["net_r"] for t in measured) if n else None,
            "profit_factor": wins / losses if losses else None,
            "win_rate_pct": 100 * sum(v > 0 for v in net) / n if n else None,
            "drawdown_inr": drawdown(measured) if n == closed_count else None,
            "ci_low": lo, "ci_high": hi,
            "evidence": "incomplete-priced-coverage" if n != closed_count else (
                "descriptive-insufficient" if n < MIN_N or days < 2 else (
                    "positive-lower-bound-exploratory" if lo is not None and lo > 0 else "not-positive-proven"))}


def filters() -> list[tuple[str, Any]]:
    """Prespecified one-factor comparisons, not model selection on held-out data."""
    choices = [("all", lambda r: True)]
    for cutoff in (60, 65, 70, 75, 80):
        choices.append((f"score>={cutoff}", lambda r, c=cutoff: number(r.get("score")) is not None and r["score"] >= c))
    for grade in ("A", "B", "C", "D"):
        choices.append((f"grade={grade}", lambda r, g=grade: r.get("grade") == g))
    choices += [
        ("score_missing", lambda r: number(r.get("score")) is None),
        ("grade_missing", lambda r: r.get("grade") not in {"A", "B", "C", "D"}),
        ("nifty_trend_with", lambda r: r.get("nifty_trend") == "with"),
        ("nifty_trend_against", lambda r: r.get("nifty_trend") == "against"),
        ("nifty_trend_missing", lambda r: r.get("nifty_trend") not in {"with", "against"}),
        ("VIX<13", lambda r: number(r.get("vix_at")) is not None and r["vix_at"] < 13),
        ("VIX>=13", lambda r: number(r.get("vix_at")) is not None and r["vix_at"] >= 13),
        ("VIX_missing", lambda r: number(r.get("vix_at")) is None),
        ("entry<=10:00", lambda r: valid_time(r.get("signal_time")) and r["signal_time"] <= "10:00"),
        ("entry>10:00", lambda r: valid_time(r.get("signal_time")) and r["signal_time"] > "10:00"),
        ("entry_time_missing", lambda r: not valid_time(r.get("signal_time"))),
        ("volume_x>=1.5", lambda r: number(r.get("volume_x")) is not None and r["volume_x"] >= 1.5),
        ("volume_x<1.5", lambda r: number(r.get("volume_x")) is not None and r["volume_x"] < 1.5),
        ("volume_missing", lambda r: number(r.get("volume_x")) is None),
        ("ATM_OI>=5", lambda r: number(r.get("atm_oi_pct")) is not None and r["atm_oi_pct"] >= 5),
        ("ATM_OI<5", lambda r: number(r.get("atm_oi_pct")) is not None and r["atm_oi_pct"] < 5),
        ("ATM_OI_missing", lambda r: number(r.get("atm_oi_pct")) is None),
    ]
    return choices


def valid_time(value: Any) -> bool:
    """Check the recorded intraday time formatting without guessing."""
    try:
        return datetime.strptime(value, "%H:%M").strftime("%H:%M") == value
    except (TypeError, ValueError):
        return False


def cells(records: list[dict]) -> list[dict]:
    """Keep separate train/test, recorded visibility and instrument groups."""
    rows = []
    for split in ("train", "heldout"):
        subset = [r for r in records if (
            TRAIN_START <= r["day"] <= TRAIN_END if split == "train" else r["day"] >= TEST_START)]
        for cohort in ("unblocked-recorded", "blocked-counterfactual", "unknown"):
            cohort_rows = [r for r in subset if visibility(r) == cohort]
            for group in ("STOCK", "INDEX", "NIFTY", "BANKNIFTY", "SENSEX"):
                scoped = [r for r in cohort_rows if (
                    r.get("group") == group if group in {"STOCK", "INDEX"}
                    else r.get("group") == "INDEX" and r.get("index") == group)]
                for label, predicate in filters():
                    picked = [r for r in scoped if predicate(r)]
                    # Keep explicit all/empty cohorts; omit filters with no source rows.
                    if label != "all" and not picked:
                        continue
                    for slip in SLIPPAGE:
                        rows.append({"split": split, "visibility": cohort, "group": group, "filter": label,
                                     "slippage_per_side_pct": slip * 100, **metrics(picked, slip)})
    return rows



def weekly_holdout(records: list[dict]) -> list[dict]:
    """Disjoint successive holdout weeks with the training window frozen."""
    days = [date.fromisoformat(r["day"]) for r in records if r["day"] >= TEST_START]
    if not days:
        return []
    first, last = date.fromisoformat(TEST_START), max(days)
    monday = first - timedelta(days=first.weekday())
    output: list[dict] = []
    while monday <= last:
        start = max(monday, first)
        end = min(monday + timedelta(days=6), last)
        week = [r for r in records if start.isoformat() <= r["day"] <= end.isoformat()]
        for group in ("STOCK", "INDEX"):
            for cohort in ("unblocked-recorded", "blocked-counterfactual", "unknown"):
                rows = [r for r in week if r.get("group") == group and visibility(r) == cohort]
                output.append({"week_start": start.isoformat(), "week_end": end.isoformat(),
                               "group": group, "visibility": cohort, **metrics(rows, .005)})
        monday += timedelta(days=7)
    return output


def write_reports(signals_path: Path, output_dir: Path) -> None:
    """Generate the CSV grid and deterministic evidence report from one saved JSON."""
    raw = signals_path.read_bytes()
    source = json.loads(raw)
    if not isinstance(source, dict) or not all(isinstance(row, dict) for row in source.values()):
        raise ValueError("expected signal record dictionary")
    records = sorted(source.values(), key=lambda r: (r["day"], r.get("signal_time", ""), r.get("id", "")))
    if not all(date.fromisoformat(r["day"]).isoformat() == r["day"] for r in records):
        raise ValueError("invalid signal date")
    latest = records[-1]["day"] if records else "none"
    output_dir.mkdir(parents=True, exist_ok=True)
    grid = cells(records)
    with (output_dir / "master-options.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(grid[0]), lineterminator="\n")
        writer.writeheader()
        for row in grid:
            writer.writerow({k: f"{v:.8f}" if isinstance(v, float) else v for k, v in row.items()})
    report = [
        "# Master option study — recorded paper signals only", "",
        f"Latest recorded signal day: {latest}. Source SHA-256: `{hashlib.sha256(raw).hexdigest()}`.",
        f"Source records: {len(records)}. Train {TRAIN_START}–{TRAIN_END}; held-out from {TEST_START} through latest source day.",
        "", "## Model and validity", "",
        "- One recorded lot, long CE/PE only; historical premiums are recorded approximations, not confirmed fills. "
        "Index lots cross-checked by expiry against cost module; stock lot uses recorded contract lot (no independent historical registry).",
        "- Gross = (recorded exit − entry) × lot. Adverse slippage on both sides: buy × (1+s), exit × (1−s); fees from "
        "raking/costs.py on those prices/signal day, conservative ₹80 round-trip brokerage. Net R divides net INR by original "
        "(option entry − option stop) × lot, not underlying R. Missing/invalid prices, lots, risk or dates excluded and counted; no imputation.",
        "- Day-block bootstrap (1,000 deterministic resamples of signal days) gives percentile 95% interval of mean net option R/trade. "
        "Cells need ≥20 priced closed records and ≥2 distinct days; smaller cells are descriptive only. Multiple comparisons are exploratory, "
        "not adjusted significance; no selection or promotion on held-out results.",
        "- Drawdown is realized net INR on ordered same-day recorded close times, aggregating same-minute ties. Intraday semantics from "
        "`strategy.simulate` (same-day filter) and `live.fast_exits` (today signals); no overnight h2 or alt outcomes included. "
        "Invalid close timestamps exclude unverifiable dated costs. Incomplete closed-price coverage withholds drawdown and any positive-evidence status. No equity capital assumption or mark-to-market curve.",
        "- Blocked counterfactual and unblocked recorded outcomes are never pooled. Missing block flag means unblocked under legacy store semantics, "
        "not confirmed delivery. Actual sent status counted separately, unknown not assumed sent. Mixed/unknown rules versions remain in observations; "
        "no causal claim.",
        "", "## Baseline cohorts (0.5% slippage per side)", "",
        "| Split | Visibility | Group | Records | Priced closed | Net INR | Mean net R | CI | Evidence |",
        "|---|---|---|---:|---:|---:|---:|---|---|",
    ]
    def fmt(v: Any) -> str:
        return "unavailable" if v is None else f"{v:,.2f}"
    for r in grid:
        if r["filter"] == "all" and r["visibility"] != "unknown" and r["group"] in {"STOCK", "INDEX"} and r["slippage_per_side_pct"] == 0.5:
            ci = "unavailable" if r["ci_low"] is None else f"{r['ci_low']:.3f}–{r['ci_high']:.3f}"
            report.append(f"| {r['split']} | {r['visibility']} | {r['group']} | {r['records']} | {r['priced_closed']} | "
                          f"{fmt(r['net_inr'])} | {fmt(r['net_r_mean'])} | {ci} | {r['evidence']} |")
    report += ["", "## Stock A/B and index-specific recorded outcomes (0.5% per side)", "",
               "| Split | Visibility | Group | Filter | Priced closed | Net INR | Mean net R | CI |",
               "|---|---|---|---|---:|---:|---:|---|"]
    for r in grid:
        if r["visibility"] == "unknown" or r["slippage_per_side_pct"] != 0.5:
            continue
        if not ((r["group"] == "STOCK" and r["filter"] in {"grade=A", "grade=B"})
                or (r["group"] in {"NIFTY", "BANKNIFTY", "SENSEX"} and r["filter"] == "all")):
            continue
        if not r["records"]:
            continue
        ci = "insufficient" if r["ci_low"] is None else f"{r['ci_low']:.3f}–{r['ci_high']:.3f}"
        report.append(f"| {r['split']} | {r['visibility']} | {r['group']} | {r['filter']} | {r['priced_closed']} | "
                      f"{fmt(r['net_inr'])} | {fmt(r['net_r_mean'])} | {ci} |")
    report += ["", "Interpretation: compare A/B only within the same visibility and split. Missing grade rows mean no recorded sample; "
               "a profitable point estimate with overlapping or missing intervals does not establish an edge. "
               "No unblocked stock observations in a held-out interval means no validation of a stock trade policy, not zero profit."]
    report += ["", "## Successive out-of-sample weeks (0.5% per side)", "",
               "Training remains frozen; no re-selection on held-out weeks. The last week may be partial; "
               "empty recorded cohorts do not prove the scanner ran or no qualifying signals existed.", "",
               "| Source-date window | Cohort | Group | Records | Priced closed | Net INR | Evidence |",
               "|---|---|---|---:|---:|---:|---|"]
    for r in weekly_holdout(records):
        report.append(f"| {r['week_start']} to {r['week_end']} | {r['visibility']} | {r['group']} | "
                      f"{r['records']} | {r['priced_closed']} | {fmt(r['net_inr'])} | {r['evidence']} |")
    report += ["", "## Coverage and research limits", "",
               "| Source field | Present | Missing |", "|---|---:|---:|"]
    for k in ("score", "grade", "rules_version", "setup", "nifty_trend", "vix_at", "volume_x", "atm_oi_pct",
              "or_width_atr", "signal_time", "exit_time", "expiry", "opt_entry", "opt_exit", "lot_size",
              "opt_sl", "tg_state", "tier", "rel_strength", "spread", "strategy_id"):
        count = sum(r.get(k) is not None for r in records)
        report.append(f"| {k} | {count} | {len(records) - count} |")
    report.extend(["", "## Studies and next evidence", "",
                   "- CSV includes prespecified score cutoffs 60/65/70/75/80, grades, VIX 13 boundary, recorded Nifty trend, entry before/after 10:00, "
                   "volume and OI proxies, and unknown buckets by group/cohort/split. Entry features only; no exit-derived filtering. "
                   "The CSV is not a backtest of relaxed filters; overlapping cells are descriptive cohorts of existing records.",
                   "- Grade-specific stock B/A outcomes are in the separate recorded cohorts and split; no promotion based on these observations. "
                   "VIX/market trend and liquidity coverage limits in the table apply. Spread and actual fills are absent; OI change and volume multiplier "
                   "are proxies, not executable liquidity.",
                   "- NIFTY/BANKNIFTY/SENSEX have separate CSV cells. Missing full scan/candle attempts means quiet-day/no-signal denominators cannot be "
                   "reconstructed from signals.json. Absent records do not mean scanner ran or no candidate qualified. "
                   "Opening-range/VWAP/EMA/expiry/ATM variants require frozen candle + option-chain histories and exact contract timestamps; "
                   "not simulated here. Proposed future shadow specs: baseline vs one change at a time in OR width, EMA/VWAP confirmation, "
                   "expiry-day eligibility and premium sanity, log all candidate failures and fills by variant; no alerts; "
                   "≥10 trading days shadow plus untouched forward evaluation before any owner/lead review.",
                   "- No real execution, no live strategy change, no recommendation to loosen filters. Re-run with "
                   "`python -m raking.master_option_study --signals data/signals.json --output-dir docs/research`.", ""])
    (output_dir / "master-options.md").write_text("\n".join(report), encoding="utf-8")


def main() -> None:
    """Generate deterministic option study Markdown and CSV from local records."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--signals", type=Path, default=Path("data/signals.json"))
    parser.add_argument("--output-dir", type=Path, default=Path("docs/research"))
    args = parser.parse_args()
    write_reports(args.signals, args.output_dir)


if __name__ == "__main__":
    main()
