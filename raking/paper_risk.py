"""Informational daily metrics over the modeled paper ledger, never a risk gate."""
from __future__ import annotations

from datetime import date
import math
from typing import Any, Mapping

COHORTS = (
    ("options-unblocked", "Unblocked option records"),
    ("options-blocked", "Blocked counterfactual options"),
    ("equity-unblocked", "Unblocked swing equity records"),
    ("equity-blocked", "Blocked counterfactual swing equity"),
    ("unknown", "Unknown group or cohort"),
)


def _date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    return day if day.isoformat() == value else None


def _bucket(row: Mapping[str, Any]) -> str:
    group, cohort = row.get("group"), row.get("cohort")
    if group in ("INDEX", "STOCK"):
        prefix = "options"
    elif group == "SWING":
        prefix = "equity"
    else:
        return "unknown"
    if cohort == "unblocked-recorded":
        return prefix + "-unblocked"
    if cohort == "blocked-counterfactual":
        return prefix + "-blocked"
    return "unknown"


def _finite(value: Any) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _net(row: Mapping[str, Any]) -> float | None:
    # D1's option model is explicit about fees and slippage. Equity
    # delivery costs are not verified, and unknown models do not imply net.
    pnl, fees, slip, gross = (row.get(k) for k in ("net_pnl", "fees", "slippage", "gross_pnl"))
    if (row.get("model") != "option-paper-0.5pct-per-side" or
            row.get("group") not in ("INDEX", "STOCK") or
            row.get("net_basis") != "modeled_same_session_option_premium" or
            row.get("cost_coverage") != "FULL" or
            not all(_finite(v) for v in (pnl, fees, slip, gross)) or fees < 0 or slip < 0
            or not math.isclose(gross - fees - slip, pnl, rel_tol=1e-9, abs_tol=1e-7)):
        return None
    return float(pnl)


def _unavailable(bucket: str, label: str, reason: str) -> dict[str, Any]:
    return {
        "cohort": bucket, "label": label, "source_available": False, "coverage": "unavailable",
        "records_on_day": None, "records_missing_date": None,
        "modeled_entries_on_day": None, "modeled_entries_missing_date": None,
        "closed_on_day": None, "closed_missing_exit_date": None, "unknown_status_possible_exit": None,
        "closed_with_net": None, "closed_missing_net": None,
        "modeled_daily_net": None, "modeled_daily_loss": None,
        "reasons": [reason],
    }


def daily_risk(
    ledger: Mapping[str, Mapping[str, Any]] | None,
    market_date: str | None,
    *,
    options_available: bool = True,
    equity_available: bool | None = None,
) -> dict[str, Any]:
    """Display dated paper record/closure counts and complete modeled daily loss.

    Caller supplies market_date from the validated snapshot, not wall clock.
    Dates are sourced: day is record/signal date, exit_day is realization.
    None is unavailable, not zero. No limits or instructions are returned.
    """
    day = _date(market_date)
    result: dict[str, Any] = {"market_date": day.isoformat() if day else None, "informational_only": True,
                              "cohorts": []}
    if day is None or not isinstance(ledger, Mapping) or not all(isinstance(row, Mapping) for row in ledger.values()):
        reason = "Market date unavailable" if day is None else "Paper ledger unavailable or malformed"
        result["cohorts"] = [_unavailable(bucket, label, reason) for bucket, label in COHORTS]
        return result
    grouped: dict[str, list[Mapping[str, Any]]] = {bucket: [] for bucket, _ in COHORTS}
    for row in ledger.values():
        grouped[_bucket(row)].append(row)
    if equity_available is None:
        # A missing swing source cannot be distinguished from an omitted
        # section without caller metadata. Only infer when rows are present.
        equity_available = any(row.get("group") == "SWING" for row in ledger.values())
    for bucket, label in COHORTS:
        available = (equity_available if bucket.startswith("equity") else options_available
                     if bucket.startswith("options") else options_available or equity_available)
        if not available:
            result["cohorts"].append(_unavailable(bucket, label, "Source not supplied"))
            continue
        rows = grouped[bucket]
        dated_count = 0
        undated_count = 0
        entries_today = 0
        entries_undated = 0
        closed_count = 0
        undated_closed = 0
        unknown_status = 0
        nets: list[float] = []
        missing_net = 0
        for row in rows:
            record_day = _date(row.get("day"))
            exit_day = _date(row.get("exit_day"))
            entry_day = _date(row.get("entry_day"))
            status = row.get("status")
            if record_day == day:
                dated_count += 1
            elif record_day is None:
                undated_count += 1

            if status in ("OPEN", "CLOSED") and _finite(row.get("entry")) and row["entry"] > 0:
                if entry_day == day:
                    entries_today += 1
                elif entry_day is None:
                    entries_undated += 1

            if status == "CLOSED":
                if exit_day is None or (record_day is not None and exit_day < record_day):
                    # If record starts in future it cannot close today.
                    if record_day is None or record_day <= day:
                        undated_closed += 1
                elif exit_day == day:
                    closed_count += 1
                    amount = _net(row)
                    if amount is None:
                        missing_net += 1
                    else:
                        nets.append(amount)
            elif status in ("OPEN", "PENDING"):
                if exit_day == day:
                    # Contradictory open-with-exit is not a counted closure.
                    unknown_status += 1
            elif record_day is None or record_day <= day:
                # Unknown state with known exit on another day is not a
                # possible closure here; unknown date remains unresolved.
                if exit_day is None or exit_day == day:
                    unknown_status += 1

        reasons = []
        if undated_count:
            reasons.append("Records have no valid signal date")
        if entries_undated:
            reasons.append("Modeled entries lack entry dates")
        if undated_closed:
            reasons.append("Closed records lack a valid attributable exit date")
        if unknown_status:
            reasons.append("Records have unknown or contradictory outcome status")
        if missing_net:
            reasons.append("Dated closures lack complete modeled net/cost evidence")
        if bucket == "unknown":
            reasons.append("Group/cohort unknown; no monetary totals inferred")
        # Undated signals alone do not prevent a dated realization, but
        # missing closure dates/status or amounts prevent a complete total.
        net = loss = None
        if bucket != "unknown" and not (undated_closed or unknown_status or missing_net):
            try:
                total = math.fsum(nets)
                if math.isfinite(total):
                    net = total
                    loss = max(0.0, -total)
                else:
                    reasons.append("Daily total is not finite")
            except OverflowError:
                reasons.append("Daily total is not finite")
        coverage = "partial" if reasons else "complete"
        if not reasons and not dated_count and not closed_count and not entries_today:
            coverage = "empty"
        result["cohorts"].append({
            "cohort": bucket, "label": label, "source_available": True, "coverage": coverage,
            "records_on_day": dated_count, "records_missing_date": undated_count,
            "modeled_entries_on_day": entries_today, "modeled_entries_missing_date": entries_undated,
            "closed_on_day": closed_count, "closed_missing_exit_date": undated_closed,
            "unknown_status_possible_exit": unknown_status,
            "closed_with_net": len(nets), "closed_missing_net": missing_net,
            "modeled_daily_net": net, "modeled_daily_loss": loss,
            "reasons": reasons,
        })
    return result
