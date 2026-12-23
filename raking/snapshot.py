"""Public, deterministic dashboard snapshot schema and serializer.

This module deliberately does not read files or publish snapshots. The live-scan
publisher and both renderers are separate, later migration steps.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime
from typing import Any, Mapping

SCHEMA_VERSION = 1
SIGNAL_FIELDS = (
    "id", "day", "index", "symbol", "group", "side", "signal_time", "entry", "tp", "sl",
    "exit", "exit_time", "result", "r", "pnl_net", "grade", "score", "block_reason",
    "tg_state", "result_state", "rules_version",
)
STRING_LIMITS = {
    "id": 128, "day": 10, "index": 32, "symbol": 32, "group": 16, "side": 2,
    "signal_time": 32, "exit_time": 32, "result": 16, "grade": 8,
    "block_reason": 240, "tg_state": 24, "result_state": 24, "rules_version": 64,
}
NUMERIC_FIELDS = {"entry", "tp", "sl", "exit", "r", "pnl_net", "score"}
STATUSES = {"ok", "stale", "error", "unavailable", "market_closed"}
_SECRET_TEXT = re.compile(r"(?i)(api[_ -]?key|access[_ -]?token|refresh[_ -]?token|password|secret|chat[_ -]?id|@|bearer\s)")


class SnapshotError(ValueError):
    """Snapshot input is invalid or cannot be safely projected to public data."""


def _timestamp(value: str, field: str) -> str:
    if not isinstance(value, str) or len(value) > 40:
        raise SnapshotError(f"{field} must be an ISO timestamp string")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SnapshotError(f"{field} must be an ISO timestamp string") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise SnapshotError(f"{field} must include a timezone")
    return parsed.isoformat()


def _number(value: Any, field: str) -> int | float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SnapshotError(f"{field} must be a finite number or null")
    if not math.isfinite(value):
        raise SnapshotError(f"{field} must be a finite number or null")
    if value == 0:
        return 0
    return value


def _public_signal(key: str, signal: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(signal, Mapping):
        raise SnapshotError("each signal must be an object")
    signal_id = signal.get("id")
    if not isinstance(signal_id, str) or not signal_id or len(signal_id) > STRING_LIMITS["id"]:
        raise SnapshotError("signal id is missing or invalid")
    if key != signal_id:
        raise SnapshotError("signal mapping key must match its existing id")
    if _SECRET_TEXT.search(signal_id):
        raise SnapshotError("id contains a prohibited secret-like value")
    day = signal.get("day")
    if not isinstance(day, str) or not re.fullmatch(r"\\d{4}-\\d{2}-\\d{2}", day):
        raise SnapshotError("day must be an ISO date (YYYY-MM-DD)")
    try:
        datetime.strptime(day, "%Y-%m-%d")
    except ValueError as exc:
        raise SnapshotError("day must be a valid ISO date (YYYY-MM-DD)") from exc
    out: dict[str, Any] = {"id": signal_id, "day": day}
    for field in SIGNAL_FIELDS:
        if field == "id" or field not in signal:
            continue
        value = signal[field]
        if field in STRING_LIMITS:
            if value is None:
                out[field] = None
                continue
            if not isinstance(value, str) or len(value) > STRING_LIMITS[field]:
                raise SnapshotError(f"{field} must be a string of at most {STRING_LIMITS[field]} characters")
            if _SECRET_TEXT.search(value):
                raise SnapshotError(f"{field} contains a prohibited secret-like value")
            out[field] = value
        elif field in NUMERIC_FIELDS:
            out[field] = _number(value, field)
    return out


def _status_map(values: Mapping[str, Any] | None, field: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for name, status in (values or {}).items():
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", name):
            raise SnapshotError(f"{field} contains an invalid name")
        if not isinstance(status, str) or status not in STATUSES:
            raise SnapshotError(f"{field}.{name} has an invalid status")
        out[name] = status
    return dict(sorted(out.items()))


def _feed_map(values: Mapping[str, Any] | None) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for name, stamp in (values or {}).items():
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", name):
            raise SnapshotError("feeds contains an invalid name")
        out[name] = None if stamp is None else _timestamp(stamp, f"feeds.{name}")
    return dict(sorted(out.items()))


def _normalise(value: Any) -> Any:
    if isinstance(value, float):
        if not math.isfinite(value):
            raise SnapshotError("snapshot contains a non-finite number")
        return 0 if value == 0 else value
    if isinstance(value, dict):
        return {key: _normalise(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_normalise(item) for item in value]
    return value


def canonical_json(payload: Mapping[str, Any]) -> str:
    """Canonical JSON: sorted object keys, stable separators, no NaN/Infinity."""
    return json.dumps(_normalise(dict(payload)), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def build_snapshot(
    saved_signals: Mapping[str, Mapping[str, Any]],
    *,
    rules_version: str,
    generated_at: str,
    sequence: int,
    health: Mapping[str, str] | None = None,
    feeds: Mapping[str, str | None] | None = None,
) -> dict[str, Any]:
    """Build a public snapshot; source-only fields are discarded by explicit allowlist."""
    if (not isinstance(rules_version, str) or not rules_version or len(rules_version) > 64
            or _SECRET_TEXT.search(rules_version)):
        raise SnapshotError("rules_version is required, bounded and must not contain secret-like text")
    if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 0:
        raise SnapshotError("sequence must be a non-negative integer")
    generated = _timestamp(generated_at, "generated_at")
    public = {key: _public_signal(key, signal) for key, signal in saved_signals.items()}
    public = dict(sorted(public.items()))
    trades = {key: value for key, value in public.items() if value.get("result") in {"TP", "SL", "TIME"}}
    counts = {
        "signals": len(public),
        "trades": len(trades),
        "open": sum(value.get("result") == "OPEN" for value in public.values()),
        "blocked": sum(bool(value.get("block_reason")) for value in public.values()),
    }
    snapshot = {
        "schema_version": SCHEMA_VERSION,
        "rules_version": rules_version,
        "generated_at": generated,
        "snapshot_id": f"{rules_version}|{generated[:10]}|{sequence}",
        "signals": public,
        "trades": trades,
        "counts": counts,
        "health": _status_map(health, "health"),
        "feeds": _feed_map(feeds),
    }
    hash_payload = {key: value for key, value in snapshot.items() if key != "generated_at"}
    snapshot["content_sha256"] = hashlib.sha256(canonical_json(hash_payload).encode("utf-8")).hexdigest()
    return snapshot


def validate_snapshot(snapshot: Mapping[str, Any]) -> None:
    """Fail closed on unknown top-level/public fields, invalid identity or hash mismatch."""
    allowed = {"schema_version", "rules_version", "generated_at", "snapshot_id", "content_sha256",
               "signals", "trades", "counts", "health", "feeds"}
    if set(snapshot) != allowed:
        raise SnapshotError("snapshot top-level keys do not match the public schema")
    if snapshot.get("schema_version") != SCHEMA_VERSION:
        raise SnapshotError("unsupported snapshot schema_version")
    rules_version = snapshot.get("rules_version")
    if (not isinstance(rules_version, str) or not rules_version or len(rules_version) > 64
            or _SECRET_TEXT.search(rules_version)):
        raise SnapshotError("invalid rules_version")
    generated = _timestamp(snapshot.get("generated_at"), "generated_at")
    if not isinstance(snapshot.get("snapshot_id"), str) or not re.fullmatch(
            re.escape(rules_version) + r"\|\d{4}-\d{2}-\d{2}\|\d+", snapshot["snapshot_id"]):
        raise SnapshotError("invalid snapshot_id")
    if snapshot["snapshot_id"].split("|")[1] != generated[:10]:
        raise SnapshotError("snapshot_id date does not match generated_at")
    if not isinstance(snapshot.get("content_sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", snapshot["content_sha256"]):
        raise SnapshotError("invalid content_sha256")
    for collection in ("signals", "trades"):
        values = snapshot.get(collection)
        if not isinstance(values, dict):
            raise SnapshotError(f"{collection} must be an object keyed by signal id")
        for key, value in values.items():
            if not isinstance(value, dict) or set(value) - set(SIGNAL_FIELDS):
                raise SnapshotError(f"{collection} contains unknown public signal fields")
            if value.get("id") != key or _public_signal(key, value) != value:
                raise SnapshotError(f"{collection} contains a non-canonical public signal")
    if not isinstance(snapshot.get("counts"), dict) or set(snapshot["counts"]) != {"signals", "trades", "open", "blocked"}:
        raise SnapshotError("counts do not match the public schema")
    if not all(isinstance(value, int) and not isinstance(value, bool) and value >= 0
               for value in snapshot["counts"].values()):
        raise SnapshotError("counts must be non-negative integers")
    expected_counts = {
        "signals": len(snapshot["signals"]),
        "trades": sum(value.get("result") in {"TP", "SL", "TIME"} for value in snapshot["signals"].values()),
        "open": sum(value.get("result") == "OPEN" for value in snapshot["signals"].values()),
        "blocked": sum(bool(value.get("block_reason")) for value in snapshot["signals"].values()),
    }
    if snapshot["counts"] != expected_counts:
        raise SnapshotError("counts do not reconcile with signals")
    expected_trades = {key: value for key, value in snapshot["signals"].items()
                       if value.get("result") in {"TP", "SL", "TIME"}}
    if snapshot["trades"] != expected_trades:
        raise SnapshotError("trades do not match closed signals")
    if _status_map(snapshot.get("health"), "health") != snapshot["health"]:
        raise SnapshotError("health map is not canonical")
    if _feed_map(snapshot.get("feeds")) != snapshot["feeds"]:
        raise SnapshotError("feeds map is not canonical")
    hash_payload = {key: value for key, value in snapshot.items() if key not in {"generated_at", "content_sha256"}}
    expected = hashlib.sha256(canonical_json(hash_payload).encode("utf-8")).hexdigest()
    if snapshot.get("content_sha256") != expected:
        raise SnapshotError("snapshot content hash mismatch")
