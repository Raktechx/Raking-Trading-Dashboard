"""Read-only destinations for legacy Trades and Playbook bookmarks."""
from __future__ import annotations

import math
from typing import Any, Mapping

RECORD_COLUMNS = ("Date", "Time", "Instrument", "Group", "Side", "Cohort", "Result",
                  "Recorded R", "Alert delivery", "Result delivery", "Rules version", "Block reason")
RECORD_NOTE = ("Option signal records, not confirmed executions. Blocked records are counterfactual; "
               "missing alert or result delivery is Unknown. Swing records are shown separately.")
PLAYBOOK_NOTE = ("Read-only strategy reference. Paper trading and alerts only; no real orders. "
                 "The snapshot rules version is separate from the latest documentation; "
                 "the dashboard does not implement or change trading rules.")
PLAYBOOK_URL = "https://github.com/Raktechx/Raking-Trading-Dashboard/blob/main/STRATEGY.md"
WORKBOOK_URL = "https://github.com/Raktechx/Raking-Trading-Dashboard/blob/main/data/signal_log.xlsx"
WORKBOOK_NOTE = ("Historical Excel report — legacy modeled paper P&L; cost/fill assumptions are "
                 "not current or verified. Not included in snapshot net P&L.")


def _label(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else "Unknown"


def trade_record_rows(view: Mapping[str, Any]) -> list[dict[str, Any]] | None:
    """Use the already-validated option records, without reclassifying delivery or outcomes."""
    if view.get("status") not in {"ok", "stale"}:
        return None
    source = view.get("option_records")
    if not isinstance(source, list):
        return None
    rows = []
    for record in source:
        if not isinstance(record, Mapping):
            return None
        reason = record.get("block_reason")
        if reason is not None and not isinstance(reason, str):
            return None
        blocked = bool((reason or "").strip())
        r = record.get("r")
        try:
            r_label = f"{r:+.2f}" if type(r) in (int, float) and math.isfinite(r) else "Unavailable"
        except (OverflowError, ValueError):
            r_label = "Unavailable"
        rows.append(dict(zip(RECORD_COLUMNS, (
            _label(record.get("day")), _label(record.get("signal_time")),
            _label(record.get("symbol") or record.get("index")), _label(record.get("group")),
            _label(record.get("side")), "Blocked" if blocked else "Unblocked",
            _label(record.get("result")), r_label, _label(record.get("tg_state")),
            _label(record.get("result_state")), _label(record.get("rules_version")),
            _label(reason) if blocked else "—",
        ))))
    return sorted(rows, key=lambda row: (row["Date"], row["Time"], row["Instrument"]), reverse=True)


def trade_record_summary(rows: list[dict[str, Any]] | None) -> str:
    """Describe record counts by cohort and unknown delivery state."""
    if rows is None:
        return "Record counts unavailable."
    blocked = sum(row["Cohort"] == "Blocked" for row in rows)
    alert_unknown = sum(row["Alert delivery"] == "Unknown" for row in rows)
    result_unknown = sum(row["Result delivery"] == "Unknown" for row in rows)
    return (f"{len(rows)} records · {len(rows) - blocked} unblocked · {blocked} blocked · "
            f"Alert delivery unknown: {alert_unknown} · Result delivery unknown: {result_unknown}")
