"""Secret-free, best-effort operational telemetry for completed scan cycles.

This module reads scanner metadata only. It never invokes a scan, broker API,
alert, or trading calculation. Raw exception messages and arbitrary source data
are deliberately not propagated into the health file or structured log.
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from . import config
from .snapshot_source import FEED_NAMES, _parse_ist_timestamp, health_and_feeds

SCHEMA_VERSION = 2
COMPONENTS = ("scan", "swing", "snapshot")
RESULTS = frozenset({"ok", "error", "skipped"})


def _read_state(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def build_health(
    live_state: Mapping[str, Any],
    *,
    started_at: datetime,
    finished_at: datetime,
    components: Mapping[str, str],
    market_closed: bool = False,
    previous_health: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Return allowlisted source states, timestamps and per-cycle error counts."""
    if any(t.tzinfo is None or t.utcoffset() is None for t in (started_at, finished_at)):
        raise ValueError("cycle timestamps must be timezone-aware")
    if started_at > finished_at:
        raise ValueError("cycle starts after completion")
    if set(components) != set(COMPONENTS) or any(v not in RESULTS for v in components.values()):
        raise ValueError("invalid component status")
    checked = _parse_ist_timestamp(live_state.get("checked_at"))
    last_scan = _parse_ist_timestamp(live_state.get("updated"))
    # Scanner timestamps have second precision. The runner supplies UTC seconds.
    fresh_check = checked is not None and started_at <= checked <= finished_at
    if fresh_check and components["scan"] == "ok" and live_state.get("market") == "⚪ Market closed":
        market_closed = True
    if last_scan is not None and last_scan > finished_at:
        last_scan = None
    # A process exit alone does not prove current data was obtained.
    if not market_closed and (components["scan"] != "ok" or not fresh_check):
        health = {name: "unavailable" for name in FEED_NAMES}
        feeds: dict[str, str | None] = {name: None for name in FEED_NAMES}
    else:
        health, feeds = health_and_feeds(live_state, now=finished_at, market_closed=market_closed)
    source_errors = {name: int(value not in {"ok", "market_closed"}) for name, value in health.items()}
    component_errors = {name: int(components[name] == "error") for name in COMPONENTS}
    prior = previous_health.get("sources", {}) if isinstance(previous_health, Mapping) else {}
    sources: dict[str, dict[str, Any]] = {}
    for name in FEED_NAMES:
        previous = prior.get(name, {}) if isinstance(prior, Mapping) else {}
        # Keep only a validated timestamp as diagnostic fallback. Never reuse
        # stale prices or label the current status healthy based on prior data.
        last_good = _parse_ist_timestamp(previous.get("last_good_check")) if isinstance(previous, Mapping) else None
        if last_good is not None and last_good > finished_at:
            last_good = None
        if health[name] == "ok":
            last_good = _parse_ist_timestamp(feeds[name])
        sources[name] = {
            "status": health[name], "last_recorded_check": feeds[name],
            "last_good_check": last_good.isoformat() if last_good else None,
            "stale_fallback": health[name] not in {"ok", "market_closed"} and last_good is not None,
        }
    return {
        "schema_version": SCHEMA_VERSION,
        "cycle_started_at": started_at.astimezone(timezone.utc).isoformat(),
        "cycle_finished_at": finished_at.astimezone(timezone.utc).isoformat(),
        "last_scan_at": last_scan.isoformat() if last_scan else None,
        "market_closed": market_closed,
        "components": {name: components[name] for name in COMPONENTS},
        "sources": sources,
        "error_counts": {"sources": source_errors, "components": component_errors,
                         "total_source": sum(source_errors.values()),
                         "total_component": sum(component_errors.values())},
    }


def write_health(path: Path, payload: Mapping[str, Any]) -> None:
    """Atomically publish a complete JSON record, leaving the old file on failure."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".health-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, sort_keys=True, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main(argv: list[str] | None = None) -> int:
    """CLI used by the scan workflow; emits only fixed labels and health JSON."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--started-at", required=True)
    for name in COMPONENTS:
        parser.add_argument(f"--{name}", required=True, choices=sorted(RESULTS))
    parser.add_argument("--market-closed", action="store_true")
    args = parser.parse_args(argv)
    try:
        started_at = datetime.fromisoformat(args.started_at.replace("Z", "+00:00"))
        payload = build_health(
            _read_state(config.DATA_DIR / "live_state.json"),
            started_at=started_at, finished_at=datetime.now(timezone.utc),
            components={name: getattr(args, name) for name in COMPONENTS},
            market_closed=args.market_closed,
            previous_health=_read_state(config.DATA_DIR / "health.json"),
        )
        write_health(config.DATA_DIR / "health.json", payload)
    except (OSError, ValueError, TypeError):
        print('{"event":"health_write","status":"error"}')
        return 1
    print(json.dumps({"event": "health_write", "status": "ok", "health": payload}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
