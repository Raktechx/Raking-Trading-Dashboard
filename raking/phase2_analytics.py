"""Offline analytics explorer. All performance is modeled paper, net of costs."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
import math
from typing import Any, Mapping

from . import shadow
from .master_option_study import day_block_ci
from .paper_scorecards import MIN_CLOSED, build_scorecards, _close_timestamp
from .staging_snapshot import validate_staging_snapshot

DIMENSIONS = ("strategy", "grade", "symbol", "weekday", "hour", "expiry_distance", "regime")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
CHARTS = ("equity_curve", "rolling_expectancy", "net_r_distribution", "cost_drag")


def _date(value: Any) -> date | None:
    try:
        result = date.fromisoformat(value)
        return result if result.isoformat() == value else None
    except (TypeError, ValueError):
        return None


def _dimension(row: Mapping[str, Any], signal: Mapping[str, Any], dimension: str) -> str | None:
    if dimension == "strategy":
        return row["strategy_id"]
    if dimension == "grade":
        return row["grade"] if row["grade"] in ("A", "B", "C", "D") else None
    if dimension == "symbol":
        return row["symbol"]
    day = _date(row["day"])
    if dimension == "weekday":
        return WEEKDAYS[day.weekday()] if day else None
    if dimension == "hour":
        stamp = row["signal_time"]
        if stamp is None:
            return None
        # Hour bucket is the signal's recorded IST time, not exit/build time.
        return f"{stamp[:2]}:00–{stamp[:2]}:59"
    if dimension == "expiry_distance":
        expiry = _date(signal["option_expiry"])
        if expiry is None or day is None or expiry < day:
            return None
        distance = (expiry - day).days
        return str(distance)  # exact calendar days, no trading-day inference
    # This snapshot contains no recorded per-trade regime field. A current
    # trend tick cannot be backfilled into an old signal; leave unknown.
    return None


def _partition(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return row["group"], row["cohort"], row["model"]


def _rolling(closed: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Trailing >=20 closes in complete timestamp buckets, avoiding fake tie order."""
    by_stamp: dict[datetime, list[Mapping[str, Any]]] = defaultdict(list)
    for row in closed:
        stamp = _close_timestamp(row)
        if stamp is None:
            return []
        by_stamp[stamp].append(row)
    history: list[list[Mapping[str, Any]]] = []
    result = []
    for stamp, bucket in sorted(by_stamp.items()):
        history.append(bucket)
        recent = []
        for group in reversed(history):
            recent.extend(group)
            if len(recent) >= MIN_CLOSED:
                break
        if len(recent) >= MIN_CLOSED:
            result.append({"closed_at": stamp.isoformat(), "n": len(recent),
                           "expectancy_inr": math.fsum(r["net_pnl"] for r in recent) / len(recent),
                           "expectancy_r": math.fsum(r["net_r"] for r in recent) / len(recent)})
    return result


def _distribution(closed: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    bins = ("<-1", "[-1,0)", "[0,1)", "[1,2)", ">=2")
    counts = dict.fromkeys(bins, 0)
    for row in closed:
        r = row["net_r"]
        label = bins[0] if r < -1 else bins[1] if r < 0 else bins[2] if r < 1 else bins[3] if r < 2 else bins[4]
        counts[label] += 1
    return [{"bucket": k, "count": v} for k, v in counts.items()]


def _summarize(rows: list[Mapping[str, Any]], *, charts: bool) -> dict[str, Any]:
    score = build_scorecards(rows)[0]  # one explicit partition
    closed = [r for r in rows if r["status"] == "CLOSED"]
    priced = [r for r in closed if r["net_r"] is not None and r["cost_coverage"] == "FULL"]
    days = len({r["day"] for r in priced})
    full = score["coverage_complete"] and score["net_r_coverage_complete"]
    enough = full and score["priced_closed"] >= MIN_CLOSED and days >= 2
    lo, hi = day_block_ci([{"day": r["day"], "net_r": r["net_r"]} for r in priced]) if enough else (None, None)
    enough = enough and lo is not None and hi is not None
    status = "complete_modeled_paper" if enough else (
        "insufficient_data" if score["priced_closed"] < MIN_CLOSED or days < 2 else "incomplete_data")
    out = {key: score[key] for key in ("group", "cohort", "model", "records", "open", "pending", "closed",
             "unknown_status", "priced_closed", "unpriced_closed", "coverage_complete", "rules_versions")}
    out.update(n=score["priced_closed"], days=days, sample_status=status, ci_low=lo, ci_high=hi,
               ci_basis="day-block 95% mean modeled net R/trade",
               sample_reason=None if enough else (
                   "incomplete_pricing_or_model" if not full else "requires_20_priced_closes_and_2_signal_days"),
               **{k: score[k] if enough else None for k in ("net_pnl", "expectancy", "expectancy_r",
                  "profit_factor", "win_rate_pct", "max_drawdown", "max_win_streak", "max_loss_streak")})
    if charts:
        out.update(equity_curve=score["equity_curve"] if enough else None,
                   rolling_expectancy=_rolling(closed) if enough and score["equity_curve"] is not None else None,
                   net_r_distribution=_distribution(closed) if enough else None,
                   cost_drag=({"gross_inr": math.fsum(r["gross_pnl"] for r in closed),
                               "fees_inr": math.fsum(r["fees"] for r in closed),
                               "slippage_inr": math.fsum(r["slippage"] for r in closed),
                               "net_inr": score["net_pnl"]} if enough else None),
                   ordering_unavailable_reason=score["ordering_unavailable_reason"],
                   streak_unavailable_reason=score["streak_unavailable_reason"])
    return out


def _shadow_comparison(root: Path, now: datetime, cohorts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = [
        {"kind": "recorded_paper", "label": "Recorded unblocked options", "group": row["group"],
         "cohort": row["cohort"], "model": row["model"], "n": row["priced_closed"],
         "days": row["days"], "net_pnl": row["net_pnl"], "sample_status": row["sample_status"],
         "ci_low": row["ci_low"], "ci_high": row["ci_high"], "ci_basis": row["ci_basis"],
         "comparison_basis": "recorded_cohort_not_matched_to_shadow", "promotion": "never"}
        for row in cohorts if row["cohort"] == "unblocked-recorded" and row["group"] in ("INDEX", "STOCK")
    ]
    journal = root / "study" / "shadow.jsonl"  # documented WP-C7 prospective source
    try:
        if (journal.is_symlink() or not journal.resolve().is_relative_to(root.resolve()) or
                not journal.is_file() or journal.stat().st_size > 10 * 1024 * 1024):
            raise OSError
        records = list(shadow._read(journal, now).values())
    except (OSError, ValueError, TypeError, shadow.ShadowError):
        records = []
    registrations = [r for r in records if r["shadow_event"] == "registration"]
    if not registrations:
        return result + [{"kind": "shadow", "label": "Prospective shadow", "group": None, "cohort": None,
                          "model": None, "n": None, "days": None, "net_pnl": None,
                          "sample_status": "unavailable", "ci_low": None, "ci_high": None,
                          "ci_basis": None, "comparison_basis": "no_validated_prospective_journal",
                          "promotion": "never"}]
    for registration in sorted(registrations, key=lambda r: r["shadow_variant"]):
        variant = registration["shadow_variant"]
        rows = [r for r in records if r["shadow_variant"] == variant]
        sessions = {r["shadow_session"] for r in rows if r["shadow_event"] == "session"}
        trades = [r for r in rows if r["shadow_event"] == "closed_trade"]
        covered = {r["shadow_session"]: r["shadow_observed_count"] for r in rows
                   if r["shadow_event"] == "coverage" and r["shadow_coverage"] == "complete"}
        rounded = [r for r in trades if r["shadow_net_pnl"]["0.5"] is not None
                   and r["shadow_cost_evidence_sha256"] is not None]
        complete = (len(rounded) == len(trades) and sessions == set(covered)
                    and all(r["shadow_session"] in sessions for r in trades)
                    and all(covered[day] == sum(r["shadow_session"] == day for r in trades) for day in sessions))
        enough = complete and len(trades) >= MIN_CLOSED and len(sessions) >= shadow.MIN_SESSIONS
        # Use shared day-block resampling math on INR/trade (not R); the CI
        # unit is explicit and therefore never compared directly to recorded R.
        lo, hi = day_block_ci([{"day": r["shadow_session"], "net_r": r["shadow_net_pnl"]["0.5"]}
                               for r in rounded]) if enough else (None, None)
        enough = enough and lo is not None and hi is not None
        result.append({"kind": "shadow", "label": variant, "group": None, "cohort": "prospective-shadow",
                       "model": "prospective-0.5pct-per-side", "n": len(rounded), "days": len(sessions),
                       "net_pnl": math.fsum(r["shadow_net_pnl"]["0.5"] for r in rounded) if enough else None,
                       "sample_status": "complete_modeled_paper" if enough else "insufficient_data",
                       "ci_low": lo, "ci_high": hi, "ci_basis": "day-block 95% mean shadow net INR/trade",
                       "comparison_basis": "not_matched_cohorts_cost_digests_require_independent_review",
                       "promotion": "never"})
    return result


def build_analytics(snapshot: Mapping, root: Path, *, now: datetime) -> dict:
    """Build a deterministic, read-only public analytics model from validated evidence."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("analytics time must be timezone-aware")
    validate_staging_snapshot(snapshot)
    if datetime.fromisoformat(snapshot["generated_at"]) > now:
        raise ValueError("future snapshot")
    rows = list(snapshot["ledger"].values())
    signals = snapshot["signals"]
    buckets: dict[tuple, list] = defaultdict(list)
    for row in rows:
        buckets[_partition(row)].append(row)
    cohorts = [_summarize(group, charts=True) for _, group in sorted(buckets.items())]
    dimensions: dict[str, list] = {}
    for dimension in DIMENSIONS:
        groups: dict[tuple, list] = defaultdict(list)
        for row in rows:
            value = _dimension(row, signals[row["id"]], dimension)
            groups[(*_partition(row), value)].append(row)
        cells = []
        for key, group in sorted(groups.items(), key=lambda item: tuple("" if v is None else v for v in item[0])):
            cell = {"dimension": dimension, "dimension_value": key[-1], **_summarize(group, charts=False)}
            if key[-1] is None:
                # Retain missing-evidence denominator, but do not attribute a
                # result to a strategy/grade/regime that was never observed.
                cell.update(sample_status="unavailable", sample_reason="dimension_evidence_missing")
                for field in ("net_pnl", "expectancy", "expectancy_r", "profit_factor",
                              "win_rate_pct", "max_drawdown", "max_win_streak", "max_loss_streak", "ci_low", "ci_high"):
                    cell[field] = None
            cells.append(cell)
        dimensions[dimension] = cells
    return {"status": "available" if rows else "unavailable", "source_id": snapshot["source_id"],
            "as_of": snapshot["source_observed_at"], "generated_at": now.astimezone(timezone.utc).isoformat(),
            "minimum_closed": MIN_CLOSED, "dimensions": dimensions, "cohorts": cohorts,
            "shadow_comparison": _shadow_comparison(Path(root), now, cohorts),
            "limitations": ["Modeled recorded paper only; not actual fills or broker returns.",
                            "Regime is unknown without historical signal-specific evidence.",
                            "Unknown strategy identity remains unknown. Expiry distance is calendar days.",
                            "No cross-cohort, model or unpaired shadow performance comparison or promotion."]}
