"""Build source-freshness metadata and invoke the live-scan snapshot publisher.

This module is called only by the live-scan workflow. It never writes strategy
state and never treats a missing or malformed feed timestamp as healthy.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from . import config, holidays
from .snapshot import SnapshotError
from .snapshot_publish import publish_current_snapshot

IST = ZoneInfo(config.TZ)
FEED_NAMES = tuple(sorted(set(config.INDICES) | {"STOCKS"}))
STALE_AFTER_SECONDS = 15 * 60


def _parse_ist_timestamp(value: Any) -> datetime | None:
    """Parse a stored local timestamp; legacy naive values are explicitly IST."""
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=IST)
    return parsed.astimezone(IST)


def health_and_feeds(
    live_state: Mapping[str, Any] | None,
    *,
    now: datetime,
    market_closed: bool = False,
) -> tuple[dict[str, str], dict[str, str | None]]:
    """Map the scanner's last recorded check into conservative public health.

    live_state.checked_at is the common scan completion timestamp currently
    recorded by the producer. It is not represented as separate feed-specific
    source timestamps because the source file does not contain those.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    state = live_state if isinstance(live_state, Mapping) else {}
    raw_status = state.get("status")
    statuses = raw_status if isinstance(raw_status, Mapping) else {}
    checked_at = _parse_ist_timestamp(state.get("checked_at"))
    now_ist = now.astimezone(IST)

    valid_checked_at = checked_at if checked_at is not None and checked_at <= now_ist else None
    health: dict[str, str] = {}
    feeds: dict[str, str | None] = {}
    for name in FEED_NAMES:
        source_status = statuses.get(name)
        has_status = isinstance(source_status, str) and bool(source_status.strip())
        feed_time = valid_checked_at if has_status else None
        feeds[name] = feed_time.isoformat() if feed_time else None

        if market_closed:
            health[name] = "market_closed"
        elif not has_status or valid_checked_at is None:
            health[name] = "unavailable"
        elif (now_ist - checked_at).total_seconds() > STALE_AFTER_SECONDS:
            health[name] = "stale"
        elif source_status == holidays.EXCHANGE_CLOSED_STATUS:
            health[name] = "market_closed"
        elif source_status.startswith("OK"):
            health[name] = "ok"
        else:
            health[name] = "error"
    return health, feeds


def _read_live_state(root: Path) -> dict[str, Any]:
    path = root / "data" / "live_state.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def publish_from_live_state(
    *,
    root: Path | None = None,
    generated_at: datetime | None = None,
    market_closed: bool = False,
) -> dict[str, Any]:
    """Publish one snapshot using the latest recorded scan-health metadata."""
    root = Path(root or config.ROOT)
    stamp = generated_at or datetime.now(tz=IST)
    health, feeds = health_and_feeds(
        _read_live_state(root), now=stamp, market_closed=market_closed,
    )
    return publish_current_snapshot(
        generated_at=stamp,
        health=health,
        feeds=feeds,
        market_closed=market_closed,
        root=root,
    )


def main(argv: list[str] | None = None) -> int:
    """Parse the snapshot publishing arguments and return the command exit code."""
    parser = argparse.ArgumentParser(description="Publish the validated dashboard snapshot from the live-scan job.")
    parser.add_argument(
        "--market-closed",
        action="store_true",
        help="publish the close state and archive today's final snapshot (live-scan job only)",
    )
    args = parser.parse_args(argv)
    try:
        snapshot = publish_from_live_state(market_closed=args.market_closed)
    except (OSError, RuntimeError, SnapshotError, ValueError) as exc:
        print(
            "::error::Dashboard snapshot publication failed; the prior public snapshot was not replaced. "
            f"See docs/SNAPSHOT_RECOVERY.md. {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 1
    print(f"Dashboard snapshot published: {snapshot['snapshot_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
