"""Read-only aggregation for the snapshot-backed dashboard.

This module never reads live stores, performs trading calculations, or mutates
snapshot data. Missing or invalid snapshots are represented as unavailable.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from .snapshot import SnapshotError, validate_snapshot

DEFAULT_SNAPSHOT_PATH = Path("docs/snapshot.json")
DEFAULT_STALE_MINUTES = 15
_CLOSED_RESULTS = {"TP", "SL", "TIME"}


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


def _health_view(health: Mapping[str, str]) -> dict[str, Any]:
    feeds = dict(health)
    if not feeds:
        return {"status": "unavailable", "feeds": feeds}
    attention = any(value not in {"ok", "market_closed"} for value in feeds.values())
    return {
        "status": "attention_needed" if attention else "all_ok",
        "feeds": feeds,
    }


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
    except (SnapshotError, TypeError, ValueError):
        return _unavailable("missing_or_invalid_snapshot")

    age_seconds = (current - generated.astimezone(timezone.utc)).total_seconds()
    if age_seconds < 0:
        return _unavailable("snapshot_timestamp_in_future")
    age_minutes = age_seconds / 60
    status = "stale" if age_seconds > stale_after_minutes * 60 else "ok"

    signals = list(snapshot["signals"].values())
    today = generated.date().isoformat()
    todays_signals = [row for row in signals if row.get("day") == today]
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
        "open_trades": snapshot["counts"]["open"],
        "closed_trades": closed,
        "net_pnl": net_pnl,
        "net_pnl_trade_count": pnl_count,
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        # The snapshot contract has no ordered equity curve; do not fabricate drawdown.
        "drawdown": None,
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
