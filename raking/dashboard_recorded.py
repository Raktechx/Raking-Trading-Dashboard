"""Descriptive monthly outcomes from the validated dashboard snapshot only."""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date
from typing import Any, Mapping


OUTCOME_COLUMNS = (
    "Signal month", "Cohort", "Closed records", "TP", "SL", "TIME", "Other/unknown",
    "With recorded R", "Recorded R sum", "Unknown rules version",
)
OUTCOME_NOTE = (
    "Recorded option outcomes by signal month; unblocked records are not confirmed deliveries "
    "or executions, and blocked records are counterfactual. Recorded R is a source field, "
    "not verified net P&L or a strategy performance claim. Mixed rules versions may be present."
)


def recorded_outcome_rows(view: Mapping[str, Any]) -> list[dict[str, Any]] | None:
    """Count each closed record once, without inventing money or delivery status.

    None indicates unavailable/malformed input; [] is a validated empty cohort.
    The validated snapshot contract permits omission of block_reason on unblocked
    records. R sums are withheld unless every record in the cohort has finite R.
    """
    if not isinstance(view, Mapping) or view.get("status") not in {"ok", "stale"}:
        return None
    records = view.get("closed_trades")
    if not isinstance(records, list):
        return None
    cohorts: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in records:
        if not isinstance(row, Mapping):
            return None
        day, reason = row.get("day"), row.get("block_reason")
        result = row.get("result")
        if not isinstance(day, str) or (reason is not None and not isinstance(reason, str)):
            return None
        try:
            if date.fromisoformat(day).isoformat() != day:
                return None
        except ValueError:
            return None
        if result == "OPEN" or (result is not None and not isinstance(result, str)):
            return None
        cohorts[(day[:7], "Blocked" if (reason or "").strip() else "Unblocked")].append(row)
    result_rows = []
    for (month, cohort), items in sorted(cohorts.items(), key=lambda item: (-int(item[0][0].replace("-", "")), item[0][1] != "Unblocked")):
        counts = {key: 0 for key in ("TP", "SL", "TIME", "Other/unknown")}
        values = []
        unknown_rules = 0
        for row in items:
            outcome = row.get("result")
            counts[outcome if outcome in ("TP", "SL", "TIME") else "Other/unknown"] += 1
            value = row.get("r")
            if type(value) in (int, float):
                try:
                    if math.isfinite(value):
                        values.append(value)
                except OverflowError:
                    pass
            version = row.get("rules_version")
            if not isinstance(version, str) or not version.strip():
                unknown_rules += 1
        r_sum = "Unavailable"
        if len(values) == len(items):
            try:
                total = math.fsum(values)
                if math.isfinite(total):
                    r_sum = f"{total:+,.2f}"
            except (OverflowError, ValueError):
                pass
        result_rows.append(dict(zip(OUTCOME_COLUMNS, (
            month, cohort, len(items), counts["TP"], counts["SL"], counts["TIME"],
            counts["Other/unknown"], len(values), r_sum, unknown_rules,
        ))))
    return result_rows


def recorded_cohort_summary(view: Mapping[str, Any]) -> list[dict[str, Any]] | None:
    """Compact counts across months; never combine blocked and unblocked outcomes."""
    rows = recorded_outcome_rows(view)
    if rows is None:
        return None
    columns = ("Closed records", "TP", "SL", "TIME", "Other/unknown", "With recorded R")
    return [
        {"Cohort": cohort, **{key: sum(row[key] for row in rows if row["Cohort"] == cohort)
                              for key in columns}}
        for cohort in ("Unblocked", "Blocked")
        if any(row["Cohort"] == cohort for row in rows)
    ]


def cohort_count_detail(row: Mapping[str, Any]) -> str:
    """A compact, phone-readable descriptive outcome breakdown."""
    return (f"TP {row['TP']} · SL {row['SL']} · TIME {row['TIME']} · "
            f"Other/unknown {row['Other/unknown']} · "
            f"R recorded {row['With recorded R']}/{row['Closed records']}")
