"""Read-only paper ledger projected from recorded signals, never executions."""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date
from typing import Any, Mapping

from .master_option_study import close_stamp, number, trade, valid_time, visibility
from .paper_signal import project_paper_signals

OPTION_MODEL = "option-paper-0.5pct-per-side"
EQUITY_MODEL = "equity-unverified-costs"
SLIPPAGE = 0.005
SWING_QUANTITY = 10
PUBLIC_PAPER_LEDGER_FIELDS = frozenset({
    "id", "group", "symbol", "cohort", "status", "day", "entry_day", "signal_time",
    "exit_day", "exit_time", "side", "quantity", "entry", "exit", "stop",
    "gross_pnl", "fees", "slippage", "net_pnl", "net_r", "mfe", "mae",
    "time_in_trade_minutes", "missing_reason", "model", "grade", "score",
    "strategy_id", "rules_version", "net_basis", "cost_coverage",
})


def _iso_day(value: Any) -> str | None:
    try:
        return value if date.fromisoformat(value).isoformat() == value else None
    except (TypeError, ValueError):
        return None


def _base(projection: dict, *, status: str, cohort: str, model: str) -> dict:
    group = projection.get("group")
    return {
        "id": projection["id"], "group": group if group in ("STOCK", "INDEX", "SWING") else "UNKNOWN",
        "symbol": projection["symbol"], "cohort": cohort, "status": status,
        "day": projection["timestamp"][:10], "entry_day": None, "signal_time": None,
        "exit_day": None, "exit_time": None, "side": projection["side"], "quantity": None,
        "entry": None, "exit": None, "stop": None, "gross_pnl": None, "fees": None,
        "slippage": None, "net_pnl": None, "net_r": None, "mfe": None, "mae": None,
        "time_in_trade_minutes": None, "missing_reason": None, "model": model,
        "grade": projection.get("grade"), "score": projection.get("score"),
        "strategy_id": projection.get("strategy_id"), "rules_version": projection.get("rules_version"),
        "net_basis": None, "cost_coverage": "MISSING" if status == "CLOSED" else "NOT_APPLICABLE",
    }


def _option(record: Mapping[str, Any], projection: dict) -> dict:
    status = {"open": "OPEN", "closed": "CLOSED"}.get(projection["recorded_status"], "UNKNOWN")
    row = _base(projection, status=status, cohort=visibility(dict(record)), model=OPTION_MODEL)
    row.update(entry_day=row["day"], signal_time=record.get("signal_time"),
               quantity=projection["lot_size"], entry=projection["option_entry"],
               exit=projection["option_exit"] if status == "CLOSED" else None,
               stop=projection["option_stop"])
    if status != "CLOSED":
        row["missing_reason"] = "not_closed"
        return row
    # Same-session legacy base result semantics are established in strategy.simulate
    # (one day) and live.fast_exits (today signals). A conflicting explicit date
    # must not be relabelled same-session. h2/alt/tier exits are separate.
    explicit_dates = (record.get("exit_date"), record.get("exit_day"))
    if any(value is not None and _iso_day(value) != row["day"] for value in explicit_dates):
        row["missing_reason"] = "cross_session_exit"
        return row
    safe = dict(record, index=row["symbol"], day=row["day"])
    stamp = close_stamp(safe)
    if stamp is None or not valid_time(record.get("exit_time")):
        row["missing_reason"] = "invalid_exit_time"
        return row
    row.update(exit_day=row["day"], exit_time=stamp.strftime("%H:%M"))
    start_h, start_m = map(int, row["signal_time"].split(":"))
    row["time_in_trade_minutes"] = stamp.hour * 60 + stamp.minute - start_h * 60 - start_m
    # We use the recorded base premium pair and the exact shared C3 model.
    # No actual executions, no invented intrabar paths, MFE/MAE stay null.
    if row["group"] not in {"STOCK", "INDEX"}:
        row["missing_reason"] = "unknown_option_group"
        return row
    measured, reason = trade(safe, SLIPPAGE)
    if measured is None:
        row["missing_reason"] = reason
        return row
    row.update(gross_pnl=measured["gross"], fees=measured["fees"],
               slippage=measured["gross"] - measured["gross_slipped"], net_pnl=measured["net"],
               net_r=measured["net_r"], net_basis="modeled_same_session_option_premium",
               cost_coverage="FULL")
    return row


def _swing(record: Mapping[str, Any], projection: dict, status: str) -> dict:
    row = _base(projection, status=status, cohort="unknown" if status == "PENDING" else "unblocked-recorded",
                model=EQUITY_MODEL)
    if status == "PENDING":
        row.update(stop=projection["stop"], missing_reason="candidate_not_entered")
        return row
    entry_day = _iso_day(record.get("entry_date"))
    if entry_day is not None and entry_day < row["day"]:
        entry_day = None
    qty = projection["quantity"]
    # The owner-defined 10-share sizing is the modeled basis, not a claim
    # about actual broker fills. Do not silently override contradictory qty.
    quantity = SWING_QUANTITY if qty in (None, SWING_QUANTITY) else None
    entry = number(record.get("entry"))
    entry = entry if entry is not None and entry > 0 else None
    row.update(entry_day=entry_day, quantity=quantity, entry=entry, stop=projection["stop"])
    if status != "CLOSED":
        row["missing_reason"] = "not_closed"
        return row
    exit_day = _iso_day(record.get("exit_date"))
    if entry_day is None or exit_day is None or exit_day < entry_day:
        row["missing_reason"] = "invalid_swing_dates"
        return row
    price = number(record.get("exit"))
    row.update(exit_day=exit_day, exit=price if price is not None and price >= 0 else None)
    # Only date precision is recorded; no time-in-trade minute estimate. No
    # dated verified equity costs in costs.py: net, fees, slippage and R null.
    if entry is None or row["exit"] is None or quantity is None:
        row["missing_reason"] = "missing_or_invalid_swing_premium_qty"
        return row
    gross = (row["exit"] - entry) * quantity
    if not math.isfinite(gross):
        row["missing_reason"] = "invalid_calculation"
        return row
    row.update(gross_pnl=gross, missing_reason="equity_cost_model_unavailable")
    return row


def build_paper_ledger(options: Mapping[str, Mapping[str, Any]],
                       swing: Mapping[str, Any] | None = None) -> dict[str, dict]:
    """Return one normalized ledger row per C1 stable identity, without I/O."""
    projected = project_paper_signals(options, swing)
    ledger = {key: _option(record, projected[key]) for key, record in options.items()}
    if swing is not None:
        for status in ("pending", "open", "closed"):
            for record in swing[status]:
                key = f"{record['signal']}|{record['sym']}"
                ledger[key] = _swing(record, projected[key], status.upper())
    return dict(sorted(ledger.items()))


def reconcile_totals(ledger: Mapping[str, Mapping[str, Any]]) -> list[dict]:
    """Reconcile exact counts and monetary coverage, no cross-cohort/model pooling."""
    grouped: dict[tuple[str, str, str], list] = defaultdict(list)
    for row in ledger.values():
        grouped[(row["group"], row["cohort"], row["model"])].append(row)
    totals = []
    for (group, cohort, model), rows in sorted(grouped.items()):
        closed = [r for r in rows if r["status"] == "CLOSED"]
        full = [r for r in closed if r["cost_coverage"] == "FULL" and number(r["net_pnl"]) is not None]
        known = math.fsum(r["net_pnl"] for r in full) if full else None
        totals.append({"group": group, "cohort": cohort, "model": model, "records": len(rows),
                       "closed": len(closed), "open": sum(r["status"] == "OPEN" for r in rows),
                       "pending": sum(r["status"] == "PENDING" for r in rows),
                       "unknown": sum(r["status"] == "UNKNOWN" for r in rows),
                       "priced_closed": len(full), "missing_closed": len(closed) - len(full),
                       "known_net_pnl": known,
                       "net_pnl": known if len(full) == len(closed) else None})
    return totals
