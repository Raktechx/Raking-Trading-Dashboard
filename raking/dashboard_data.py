"""Read-only aggregation for the snapshot-backed dashboard.

This module never reads live stores, performs trading calculations, or mutates
snapshot data. Missing or invalid snapshots are represented as unavailable.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from .snapshot import SnapshotError, validate_snapshot

DEFAULT_SNAPSHOT_PATH = Path("docs/snapshot.json")
DEFAULT_STALE_MINUTES = 15


@dataclass(frozen=True)
class Overview:
    eligible: list[Mapping[str, Any]] | None = None
    blocked_count: int | None = None
    explanation: str = "Signal breakdown unavailable for this snapshot."

    @property
    def eligible_count(self) -> int | None:
        """Count eligible open records, or return None when unavailable."""
        return None if self.eligible is None else len(self.eligible)


def overview_rows(today: Any) -> Overview:
    """Summarize only the snapshot date. Never interpret incomplete data as zero."""
    if not isinstance(today, Mapping):
        return Overview()
    rows, count = today.get("signals"), today.get("count")
    if not isinstance(rows, list) or type(count) is not int or count != len(rows):
        return Overview()

    eligible = []
    reasons: Counter[str] = Counter()
    for row in rows:
        if not isinstance(row, Mapping) or "block_reason" not in row:
            return Overview()
        reason = row.get("block_reason")
        if reason is not None and not isinstance(reason, str):
            return Overview()
        label = (reason or "").strip()
        if label:
            reasons[label] += 1
        else:
            eligible.append(row)

    blocked = count - len(eligible)
    if not rows:
        explanation = "No eligible signals are recorded for this snapshot date."
    else:
        noun = "signal" if len(eligible) == 1 else "signals"
        summary = f"{len(eligible)} eligible {noun} today" if eligible else "No eligible signals today"
        if blocked:
            ordered = sorted(reasons.items(), key=lambda item: (-item[1], item[0]))
            details = ", ".join(f"{label} ({n})" for label, n in ordered)
            summary += f"; {blocked} blocked: {details}"
        explanation = summary + "."
    return Overview(eligible, blocked, explanation)


def _now_utc(now: datetime | None) -> datetime:
    value = now or datetime.now(timezone.utc)
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return value.astimezone(timezone.utc)


def _unavailable(reason: str) -> dict[str, Any]:
    return {
        "status": "unavailable",
        "reason": reason,
        "snapshot_id": None,
        "rules_version": None,
        "generated_at": None,
        "age_minutes": None,
        "today": {"date": None, "signals": [], "count": None},
        "index_options": [],
        "stock_options": [],
        "open_trades": None,
        "open_signals": None,
        "closed_trades": [],
        "net_pnl": None,
        "net_pnl_trade_count": 0,
        "win_rate": None,
        "profit_factor": None,
        "drawdown": None,
        "health": {"status": "unavailable", "feeds": {}},
        "filters": {"blocked": [], "weak": [], "failed": [], "unconfirmed": []},
        "swing": {"available": False, "records": []},
    }


def _timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise SnapshotError("generated_at must be a timezone-aware timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SnapshotError("generated_at must be a timezone-aware timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise SnapshotError("generated_at must include a timezone")
    return parsed


def snapshot_time_ist(view: Mapping[str, Any]) -> str:
    """Format the snapshot timestamp in IST, or return an unavailable label."""
    try:
        generated = _timestamp(view.get("generated_at"))
        return generated.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d %H:%M:%S IST")
    except (SnapshotError, OverflowError):
        return "Unavailable"


def open_summary(view: Mapping[str, Any]) -> tuple[list[Mapping[str, Any]] | None, str]:
    """Return eligible rows and their denominator across all snapshot dates."""
    group = view.get("open_signals")
    if not isinstance(group, Mapping):
        return None, "Open signal breakdown unavailable."
    rows = group.get("eligible")
    blocked = group.get("blocked_count")
    if not isinstance(rows, list) or type(blocked) is not int or blocked < 0:
        return None, "Open signal breakdown unavailable."
    for row in rows:
        if not isinstance(row, Mapping) or "block_reason" not in row or row.get("result") != "OPEN":
            return None, "Open signal breakdown unavailable."
        reason = row["block_reason"]
        if reason is not None and (not isinstance(reason, str) or reason.strip()):
            return None, "Open signal breakdown unavailable."
    total = len(rows) + blocked
    expected = view.get("open_trades")
    if type(expected) is not int or total != expected:
        return None, "Open signal breakdown unavailable."
    return rows, f"{total} total OPEN signals · {blocked} blocked"


def feed_summary(view: Mapping[str, Any]) -> str:
    """Summarize statuses in the provided snapshot rather than inferring current exchange status."""
    health = view.get("health") or {}
    states = set((health.get("feeds") or {}).values())
    if not states:
        return "Feed status unavailable"
    if states == {"market_closed"}:
        return "Market closed"
    if states - {"ok", "market_closed"}:
        return "Feed attention needed"
    if "market_closed" in states:
        return "Some markets closed"
    return "Feeds OK at snapshot time"


def feed_rows(view: Mapping[str, Any]) -> list[dict[str, str]]:
    """Return display rows for each reported feed and its last update."""
    health = view.get("health") or {}
    statuses = health.get("feeds") or {}
    stamps = view.get("feed_timestamps") or {}
    return [
        {"Feed": name, "Status": statuses.get(name, "unavailable").replace("_", " ").capitalize(),
         "Last feed update": snapshot_time_ist({"generated_at": stamps.get(name)})}
        for name in sorted(set(statuses) | set(stamps))
    ]


def _health_view(health: Mapping[str, str]) -> dict[str, Any]:
    feeds = dict(health)
    if not feeds:
        return {"status": "unavailable", "feeds": feeds}
    attention = any(value not in {"ok", "market_closed"} for value in feeds.values())
    return {
        "status": "attention_needed" if attention else "all_ok",
        "feeds": feeds,
    }


def closed_record_label(view: Mapping[str, Any]) -> str:
    """Describe recorded closed outcomes separately by block status."""
    records = view.get("closed_trades")
    if not isinstance(records, list):
        return "Closed records unavailable"
    blocked = sum(bool((row.get("block_reason") or "").strip()) for row in records)
    return (f"{len(records)} closed records · {len(records) - blocked} unblocked · "
            f"{blocked} blocked. Blocked outcomes are not executions.")


def journal_rows(view: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Count closed records by signal date without treating blocked rows as fills."""
    days: dict[str, list] = {}
    for row in view.get("closed_trades") or []:
        days.setdefault(row.get("day") or "Undated", []).append(row)
    result = []
    for day, records in sorted(days.items(), reverse=True):
        blocked = sum(bool((row.get("block_reason") or "").strip()) for row in records)
        covered = sum(complete_monthly_pnl([row.get("pnl_net")]) for row in records)
        result.append({"Signal date": day, "Closed records": len(records),
                       "Blocked": blocked, "With net P&L": covered})
    return result


def coverage_label(view: Mapping[str, Any]) -> str:
    """Describe availability of recorded net P&L among closed trades."""
    trades = view.get("closed_trades")
    if not isinstance(trades, list):
        return "Closed trade count unavailable"
    if not trades:
        return "No closed trades"
    covered = sum(complete_monthly_pnl([row.get("pnl_net")]) for row in trades)
    return f"{covered} of {len(trades)} closed trades have net P&L"


def data_readiness_label(view: Mapping[str, Any]) -> str | None:
    """Distinguish a loaded snapshot from absent fields and absent records."""
    if view.get("status") not in {"ok", "stale"}:
        return None
    records = view.get("option_records")
    if not isinstance(records, list):
        return None
    swing = view.get("swing")
    if isinstance(swing, Mapping) and swing.get("available") and isinstance(swing.get("records"), list):
        swing_label = f"{len(swing['records'])} swing records"
    else:
        swing_label = "swing records not supplied"
    return f"Data loaded: {len(records)} option records · {swing_label}."


def pnl_readiness_label(view: Mapping[str, Any]) -> str | None:
    """Explain the monetary source gap without interpreting missing values as zero."""
    if view.get("status") not in {"ok", "stale"}:
        return None
    trades = view.get("closed_trades")
    if not isinstance(trades, list):
        return None
    if not trades:
        return "No closed option records yet; monetary results are not available."
    covered = sum(complete_monthly_pnl([row.get("pnl_net")]) for row in trades)
    if covered == len(trades):
        return None
    return (f"Net P&L not supplied for {len(trades) - covered} of {len(trades)} closed option records. "
            "Net-based win rate and profit factor are withheld; recorded outcomes below remain available.")


def complete_monthly_pnl(values: list[Any]) -> bool:
    """Only display a monthly total when every value is a finite number."""
    return bool(values) and all(
        isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
        for value in values
    )


def _closed_metrics(trades: list[dict[str, Any]]) -> tuple[float | None, int, float | None, float | None]:
    # A partial P&L set is not summed: that would silently understate the result.
    values = [trade.get("pnl_net") for trade in trades]
    if not trades or any(value is None for value in values):
        return None, 0, None, None
    if any(isinstance(value, bool) or not isinstance(value, (int, float))
           or not math.isfinite(value) for value in values):
        return None, 0, None, None
    net = float(sum(values))
    gains = sum(value for value in values if value > 0)
    losses = -sum(value for value in values if value < 0)
    win_rate = sum(value > 0 for value in values) / len(values) * 100
    profit_factor = gains / losses if losses > 0 else None
    return net, len(values), win_rate, profit_factor


def build_dashboard_view(
    snapshot: Mapping[str, Any],
    *,
    now: datetime | None = None,
    stale_after_minutes: int = DEFAULT_STALE_MINUTES,
) -> dict[str, Any]:
    """Validate and aggregate one committed snapshot without consulting live state."""
    if isinstance(stale_after_minutes, bool) or not isinstance(stale_after_minutes, int) or stale_after_minutes < 0:
        raise ValueError("stale_after_minutes must be a non-negative integer")
    current = _now_utc(now)
    try:
        validate_snapshot(snapshot)
        generated = _timestamp(snapshot.get("generated_at"))
    except (SnapshotError, TypeError, ValueError, OverflowError):
        return _unavailable("missing_or_invalid_snapshot")

    age_seconds = (current - generated.astimezone(timezone.utc)).total_seconds()
    if age_seconds < 0:
        return _unavailable("snapshot_timestamp_in_future")
    age_minutes = age_seconds / 60
    status = "stale" if age_seconds > stale_after_minutes * 60 else "ok"

    signals = list(snapshot["signals"].values())
    # Snapshot v1.1 permits omission of block_reason for legitimate unblocked
    # signals. Normalize only the validated Overview view, never the snapshot.
    overview_signals = [{**row, "block_reason": row.get("block_reason")} for row in signals]
    open_signals = overview_rows({
        "signals": [row for row in overview_signals if row.get("result") == "OPEN"],
        "count": snapshot["counts"]["open"],
    })
    today = generated.date().isoformat()
    todays_signals = [row for row in overview_signals if row.get("day") == today]
    # Blocked rows are rendered in Filters, not as eligible option signals.
    eligible = [row for row in signals if not row.get("block_reason")]
    index_signals = [row for row in eligible if row.get("group") == "INDEX"]
    stock_signals = [row for row in eligible if row.get("group") == "STOCK"]
    closed = list(snapshot["trades"].values())
    net_pnl, pnl_count, win_rate, profit_factor = _closed_metrics(closed)

    blocked = list(snapshot.get("blocked_signals", {}).values())
    swing = snapshot.get("swing", {"available": False, "records": {}})
    swing_available = bool(swing.get("available")) if isinstance(swing, Mapping) else False
    swing_records = list(swing.get("records", {}).values()) if swing_available else []

    return {
        "status": status,
        "reason": None if status == "ok" else "snapshot_stale",
        "snapshot_id": snapshot["snapshot_id"],
        "rules_version": snapshot["rules_version"],
        "generated_at": snapshot["generated_at"],
        "age_minutes": age_minutes,
        "today": {"date": today, "signals": todays_signals, "count": len(todays_signals)},
        "index_options": index_signals,
        "stock_options": stock_signals,
        "stale_after_minutes": stale_after_minutes,
        "open_signals": {"eligible": open_signals.eligible, "blocked_count": open_signals.blocked_count},
        "open_trades": snapshot["counts"]["open"],
        "closed_trades": closed,
        "option_records": signals,
        "net_pnl": net_pnl,
        "net_pnl_trade_count": pnl_count,
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        # The snapshot contract has no ordered equity curve; do not fabricate drawdown.
        "drawdown": None,
        "feed_timestamps": dict(snapshot.get("feeds") or {}),
        "health": _health_view(snapshot.get("health", {})),
        "filters": {
            "blocked": blocked,
            # The v1.1 contract does not encode these classifications independently.
            "weak": [],
            "failed": [],
            "unconfirmed": [],
        },
        "swing": {"available": swing_available, "records": swing_records},
    }


def load_dashboard_snapshot(
    path: str | Path = DEFAULT_SNAPSHOT_PATH,
    *,
    now: datetime | None = None,
    stale_after_minutes: int = DEFAULT_STALE_MINUTES,
) -> dict[str, Any]:
    """Load only the committed snapshot path; fail closed on I/O or JSON errors."""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _unavailable("snapshot_missing")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return _unavailable("snapshot_unreadable")
    if not isinstance(payload, Mapping):
        return _unavailable("snapshot_not_object")
    return build_dashboard_view(payload, now=now, stale_after_minutes=stale_after_minutes)


def load_staging_snapshot(
    path: str | Path = DEFAULT_SNAPSHOT_PATH,
    *,
    previous_good: str | Path | None = None,
    now: datetime | None = None,
    stale_after_minutes: int = DEFAULT_STALE_MINUTES,
) -> dict[str, Any]:
    """Opt-in staging-only previous-good fallback; never writes or repairs a file.

    Valid current data always wins. If the current pointer is unavailable, an
    explicitly supplied and independently validated previous-good snapshot can
    be displayed as stale regardless of timestamp age, with current failure
    reason and source metadata. The legacy dashboard loader is unchanged.
    """
    primary = load_dashboard_snapshot(path, now=now, stale_after_minutes=stale_after_minutes)
    if primary["status"] != "unavailable" or previous_good is None:
        return primary
    backup = load_dashboard_snapshot(previous_good, now=now, stale_after_minutes=stale_after_minutes)
    if backup["status"] == "unavailable":
        return {**primary, "fallback_used": False, "fallback_reason": backup["reason"]}
    return {
        **backup,
        "status": "stale",
        "reason": "previous_good_fallback",
        "fallback_used": True,
        "fallback_reason": primary["reason"],
    }
