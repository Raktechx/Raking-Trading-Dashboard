"""Recorded-outcome what-if lab. Offline, no reconstructed fills or live strategy changes."""
from __future__ import annotations

from collections import defaultdict
import csv
from datetime import date, datetime, timezone
from pathlib import Path
import math
from typing import Mapping, Any
from zoneinfo import ZoneInfo

from .master_option_study import (
    TRAIN_START, TRAIN_END, TEST_START, MIN_N, SLIPPAGE, trade, day_block_ci, drawdown,
)
from .master_swing_study import VARIANTS
from .staging_snapshot import validate_staging_snapshot

IST = ZoneInfo("Asia/Kolkata")
SCORE_CUTOFFS = (None, 60, 65, 70, 75, 80)
FILTERS = ("all", "grade_A", "entry_before_or_at_10", "expiry_day")


def _split(day: str) -> str:
    if TRAIN_START <= day <= TRAIN_END:
        return "train"
    if day >= TEST_START:
        return "heldout"
    return "outside_fixed_window"


def _partition(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return row["group"], row["cohort"], row["model"]


def _price(row: Mapping[str, Any], signal: Mapping[str, Any], slip: float, now: datetime) -> tuple[dict | None, str]:
    """Reprice only the same fully validated recorded premium pair at fixed slippage."""
    if row["status"] != "CLOSED":
        return None, "not_closed"
    if signal["instrument_kind"] != "option":
        return None, "equity_cost_model_unavailable"
    if row["cost_coverage"] != "FULL" or row["net_basis"] != "modeled_same_session_option_premium":
        return None, row["missing_reason"] or "incomplete_model_evidence"
    if row["entry_day"] != row["exit_day"] or row["entry_day"] != row["day"]:
        return None, "cross_session_exit"
    stamp = datetime.fromisoformat(f'{row["exit_day"]}T{row["exit_time"]}+05:30')
    if stamp > now:
        return None, "future_close_observation"
    # These are recorded public values, not inferred bars/contract prices.
    source = {"id": row["id"], "index": row["symbol"], "group": row["group"], "side": row["side"],
              "day": row["day"], "signal_time": row["signal_time"], "exit_time": row["exit_time"],
              "result": signal["recorded_result"], "expiry": signal["option_expiry"],
              "opt_entry": row["entry"], "opt_sl": row["stop"], "opt_exit": row["exit"],
              "lot_size": row["quantity"]}
    measured, reason = trade(source, slip)
    if measured is None:
        return None, reason
    if slip == 0.005 and not math.isclose(measured["net"], row["net_pnl"], rel_tol=1e-10, abs_tol=1e-6):
        return None, "baseline_reconciliation_mismatch"
    return measured, ""


def _metrics(rows: list[Mapping[str, Any]], prices: dict, slip: float, *, descriptive_total: bool) -> dict:
    closed = [r for r in rows if r["status"] == "CLOSED"]
    measured = [prices[(r["id"], slip)][0] for r in closed if prices[(r["id"], slip)][0] is not None]
    reasons: dict[str, int] = defaultdict(int)
    for r in closed:
        measured_row, reason = prices[(r["id"], slip)]
        if measured_row is None:
            reasons[reason] += 1
    n = len(measured)
    days = len({r["day"] for r in measured})
    unknown = sum(r["status"] == "UNKNOWN" for r in rows)
    complete = n > 0 and n == len(closed) and not unknown
    enough = complete and n >= MIN_N and days >= 2
    lo, hi = day_block_ci(measured) if enough else (None, None)
    enough = enough and lo is not None and hi is not None
    net = [t["net"] for t in measured]
    losses = -math.fsum(v for v in net if v < 0)
    gains = math.fsum(v for v in net if v > 0)
    show_total = complete and (enough or descriptive_total)
    return {"records": len(rows), "closed": len(closed), "priced_closed": n, "n": n,
            "open": sum(r["status"] == "OPEN" for r in rows),
            "pending": sum(r["status"] == "PENDING" for r in rows), "unknown_status": unknown,
            "missing_closed": len(closed) - n, "missing_reasons": dict(sorted(reasons.items())),
            "days": days, "coverage_complete": complete,
            "sample_status": "complete_modeled_paper" if enough else (
                "incomplete_data" if len(closed) != n or unknown else "insufficient_data"),
            "sample_reason": None if enough else (
                "incomplete_price_cost_or_status_evidence" if not complete and closed else
                "requires_20_priced_closes_and_2_signal_days"),
            "gross_inr": math.fsum(t["gross"] for t in measured) if show_total else None,
            "slippage_inr": math.fsum(t["gross"] - t["gross_slipped"] for t in measured) if show_total else None,
            "charges_inr": math.fsum(t["fees"] for t in measured) if show_total else None,
            "net_inr": math.fsum(net) if show_total else None,
            "net_r_mean": math.fsum(t["net_r"] for t in measured) / n if enough else None,
            "profit_factor": gains / losses if enough and losses else None,
            "win_rate_pct": 100 * sum(v > 0 for v in net) / n if enough else None,
            "drawdown_inr": drawdown(measured) if enough else None,
            "ci_low": lo, "ci_high": hi, "ci_basis": "day-block 95% mean modeled net R/trade"}


def _filter(signal: Mapping[str, Any], row: Mapping[str, Any], name: str) -> bool | None:
    if name == "all":
        return True
    if name == "grade_A":
        return signal["grade"] == "A" if signal["grade"] in ("A", "B", "C", "D") else None
    if name == "entry_before_or_at_10":
        return row["signal_time"] <= "10:00" if row["signal_time"] is not None else None
    expiry = signal["option_expiry"]
    return expiry == row["day"] if expiry is not None and expiry >= row["day"] else None


def _swing_archive(root: Path, as_of: str) -> list[dict[str, Any]]:
    """Read only fixed public coverage columns; verified equity net stays unavailable."""
    path = root / "docs" / "research" / "master-swing.csv"
    names = {v.name for v in VARIANTS}
    counters = ("eligible_signals", "busy_excluded", "attempted", "closed", "not_filled", "unresolved", "signal_days_closed")
    result = []
    try:
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()) or path.stat().st_size > 1024 * 1024:
            return []
        with path.open(encoding="utf-8", newline="") as source:
            for r in csv.DictReader(source):
                day = date.fromisoformat(r["source_as_of"])
                slip = float(r["slippage_pct_per_side"])
                if (r["variant"] not in names or r["split"] not in ("train", "holdout") or
                        day.isoformat() > as_of or slip not in (0.0, 0.5, 1.0)):
                    return []
                counts = {key: int(r[key]) for key in counters}
                if min(counts.values()) < 0:
                    return []
                if any(r[key] for key in ("verified_net_inr", "verified_net_r", "verified_net_pf",
                                           "verified_net_win_pct", "verified_net_drawdown")):
                    return []
                result.append({"split": "heldout" if r["split"] == "holdout" else "train", "variant": r["variant"], "source_as_of": day.isoformat(),
                               "slippage_per_side_pct": slip, **counts, "n": 0, "net_inr": None,
                               "ci_low": None, "ci_high": None, "sample_status": "unavailable",
                               "sample_reason": "verified_equity_cost_model_unavailable", "promotion": "never"})
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return []
    return result


def build_lab(snapshot: Mapping, root: Path, *, now: datetime) -> dict:
    """Replay prices explicitly stored on recorded signals; never simulate missing strategy fills."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("lab time must be timezone-aware")
    validate_staging_snapshot(snapshot)
    if datetime.fromisoformat(snapshot["generated_at"]) > now:
        raise ValueError("future snapshot")
    as_of = now.astimezone(IST).date().isoformat()
    source_rows = list(snapshot["ledger"].values())
    rows = [r for r in source_rows if r["day"] <= as_of]
    signals = snapshot["signals"]
    prices = {(r["id"], slip): _price(r, signals[r["id"]], slip, now) for r in rows for slip in SLIPPAGE}
    daily: dict[tuple, list] = defaultdict(list)
    sensitivity_pool: dict[tuple, list] = defaultdict(list)
    for r in rows:
        daily[(r["day"], *_partition(r), r["strategy_id"])].append(r)
        split = _split(r["day"])
        if split != "outside_fixed_window" and signals[r["id"]]["instrument_kind"] == "option":
            sensitivity_pool[(split, *_partition(r))].append(r)

    day_replay = []
    for (day, group, cohort, model, strategy), records in sorted(
            daily.items(), key=lambda item: tuple("" if v is None else v for v in item[0])):
        for slip in SLIPPAGE:
            day_replay.append({"day": day, "split": _split(day), "group": group, "cohort": cohort,
                               "model": model, "strategy_id": strategy, "slippage_per_side_pct": slip * 100,
                               "replay_basis": "recorded_outcomes_only_not_strategy_resimulation",
                               **_metrics(records, prices, slip, descriptive_total=True)})

    sensitivity = []
    for (split, group, cohort, model), pool in sorted(sensitivity_pool.items()):
        for cutoff in SCORE_CUTOFFS:
            for filter_name in FILTERS:
                selected, unknown = [], 0
                for r in pool:
                    signal = signals[r["id"]]
                    score = signal["score"]
                    passed_score = True if cutoff is None else None if score is None else score >= cutoff
                    passed_filter = _filter(signal, r, filter_name)
                    if passed_score is None or passed_filter is None:
                        unknown += 1
                    if passed_score is True and passed_filter is True:
                        selected.append(r)
                for slip in SLIPPAGE:
                    sensitivity.append({"split": split, "group": group, "cohort": cohort, "model": model,
                                        "score_cutoff": cutoff, "filter": filter_name, "pool_records": len(pool),
                                        "unknown_filter_evidence": unknown, "slippage_per_side_pct": slip * 100,
                                        **_metrics(selected, prices, slip, descriptive_total=False)})

    # Single-record evidence used for the day selector; all amounts are
    # descriptive what-if, never a claim of statistical performance.
    record_replay = []
    for r in sorted(rows, key=lambda row: (row["day"], row["id"])):
        for slip in SLIPPAGE:
            priced, reason = prices[(r["id"], slip)]
            record_replay.append({"id": r["id"], "day": r["day"], "split": _split(r["day"]),
                                  "group": r["group"], "cohort": r["cohort"], "strategy_id": r["strategy_id"],
                                  "symbol": r["symbol"], "status": r["status"], "slippage_per_side_pct": slip * 100,
                                  "gross_inr": priced["gross"] if priced else None,
                                  "slippage_inr": priced["gross"] - priced["gross_slipped"] if priced else None,
                                  "charges_inr": priced["fees"] if priced else None,
                                  "net_inr": priced["net"] if priced else None,
                                  "net_r": priced["net_r"] if priced else None, "missing_reason": reason or None})

    swing = _swing_archive(Path(root), as_of)
    return {"status": "available" if rows else "unavailable", "source_id": snapshot["source_id"],
            "as_of": snapshot["source_observed_at"], "generated_at": now.astimezone(timezone.utc).isoformat(),
            "research_only": True, "banner": "Research only, not a recommendation",
            "train_start": TRAIN_START, "train_end": TRAIN_END, "heldout_start": TEST_START,
            "minimum_closed": MIN_N, "replay_days": sorted({r["day"] for r in rows}),
            "day_replay": day_replay, "record_replay": record_replay, "sensitivity": sensitivity,
            "swing_archive": swing, "swing_archive_status": "coverage_only" if swing else "unavailable",
            "future_record_count": len(source_rows) - len(rows),
            "limitations": ["Recorded closed option premiums only; no full historical contract paths/fills reconstructed.",
                            "Strategy identity stays unknown unless explicitly recorded; no new strategy simulated.",
                            "Daily and individual replay totals are descriptive; performance/CI withheld under 20 priced closes or 2 days.",
                            "Sensitivity cutoffs/filters fixed before held-out evaluation; no parameter selection or promotion.",
                            "Swing verified equity costs unavailable; separate archived shadow coverage only."]}
