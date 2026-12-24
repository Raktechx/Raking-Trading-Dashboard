"""Staging-only, checksum-bound Phase 2 projection beside the Phase 1 snapshot."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import importlib
import json
import math
from pathlib import Path
import re
from typing import Any, Mapping

from .staging_snapshot import validate_staging_snapshot

SCHEMA_VERSION = 1
FILENAME = "phase2_snapshot.json"
# Each package is added here only after implementation and reviewable tests.
BUILDERS: tuple[tuple[str, str, str, str], ...] = (
    ("market", "phase2_market", "build_market_context", "root"),
    ("workbench", "phase2_workbench", "build_workbench", "snapshot"),
    ("sizing", "phase2_sizing", "build_sizing_context", "snapshot"),
    ("journal", "phase2_journal", "build_journal", "both"),
    ("analytics", "phase2_analytics", "build_analytics", "both"),
    ("watchlist", "phase2_watchlist", "build_watchlist", "both"),
    ("lab", "phase2_lab", "build_lab", "both"),
    ("trust", "phase2_trust", "build_trust", "both"),
    ("shadow", "phase2_shadow", "build_shadow_studies", "both"),
)
_FIELDS = {"schema_version", "generated_at", "source_observed_at", "stage_sha256", "packages", "content_sha256"}
_HASH = re.compile(r"[a-f0-9]{64}")
_PRIVATE_KEY = re.compile(r"(?i)^(?:password|api[_-]?key|access[_-]?token|refresh[_-]?token|secret|chat[_-]?id|broker[_-]?account|owner[_-]?email|instrument[_-]?key|opt[_-]?key|itm[_-]?key|private[_-]?key|authorization|credentials|token)$")
MAX_BYTES = 5_000_000


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _value(value: Any, depth: int = 0) -> None:
    """Reject non-JSON/private-field/nonfinite values and excessive nesting."""
    if depth > 14:
        raise ValueError("Phase 2 projection depth exceeded")
    if value is None or type(value) is bool:
        return
    if type(value) in (int, float):
        try:
            if math.isfinite(value):
                return
        except OverflowError:
            pass
        raise ValueError("Phase 2 non-finite value")
    if type(value) is str:
        if len(value) > 12000 or "\x00" in value:
            raise ValueError("Phase 2 text length or format")
        return
    if type(value) is list and len(value) <= 25000:
        for row in value:
            _value(row, depth + 1)
        return
    if type(value) is dict and len(value) <= 25000:
        for key, row in value.items():
            if not isinstance(key, str) or len(key) > 240 or _PRIVATE_KEY.fullmatch(key):
                raise ValueError("Phase 2 projection field not allowed")
            _value(row, depth + 1)
        return
    raise ValueError("Phase 2 value not supported")


def _unique_pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject duplicated JSON field identities rather than silently collapse them."""
    result: dict[str, Any] = {}
    for key, value in items:
        if key in result:
            raise ValueError("Phase 2 duplicate JSON field")
        result[key] = value
    return result


def _iso(value: str | None) -> None:
    if value is None:
        return
    if not isinstance(value, str):
        raise ValueError("Phase 2 timestamp missing")
    timestamp = datetime.fromisoformat(value)
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("Phase 2 timestamp must have offset")


def validate_phase2(payload: Mapping[str, Any], stage: Mapping[str, Any]) -> None:
    """Strict envelope, canonical digest, and exact upstream snapshot bind."""
    validate_staging_snapshot(stage)
    if not isinstance(payload, Mapping) or set(payload) != _FIELDS or type(payload["schema_version"]) is not int or payload["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Phase 2 schema mismatch")
    if payload["stage_sha256"] != stage["content_sha256"] or payload["generated_at"] != stage["generated_at"] or payload["source_observed_at"] != stage["source_observed_at"]:
        raise ValueError("Phase 2 snapshot pair mismatch")
    _iso(payload["generated_at"])
    _iso(payload["source_observed_at"])
    packages = payload["packages"]
    if type(packages) is not dict or set(packages) != {row[0] for row in BUILDERS}:
        raise ValueError("Phase 2 package mismatch")
    if any(type(item) is not dict for item in packages.values()):
        raise ValueError("Phase 2 package payload missing")
    _value(dict(payload))
    if "market" in packages:
        from .phase2_market import validate_market_context
        validate_market_context(packages["market"], now=datetime.fromisoformat(payload["generated_at"]))
    # Public package envelope schemas are explicit. Pure stage-only projections
    # are additionally rederived from the exact validated upstream snapshot.
    known_fields = {
        "analytics": "as_of cohorts dimensions generated_at limitations minimum_closed shadow_comparison source_id status",
        "journal": "mistakes notes review source_observed_at trades",
        "lab": "as_of banner day_replay future_record_count generated_at heldout_start limitations minimum_closed record_replay replay_days research_only sensitivity source_id status swing_archive swing_archive_status train_end train_start",
        "shadow": "heldout_start limitations mode option_cells prospective regime_daily snapshot_source_observed_at sources swing_exit_cells train_end train_start",
        "sizing": "basis brokerage_round_trip contracts policy_option_lots policy_swing_quantity slippage_pct",
        "trust": "build notices quality_log reconciliation sources",
        "watchlist": "indicators max_age_seconds notes symbols",
    }
    for key, fields in known_fields.items():
        if key in packages and set(packages[key]) != set(fields.split()):
            raise ValueError("Phase 2 public package field mismatch")
    if "workbench" in packages:
        from .phase2_workbench import build_workbench
        if packages["workbench"] != build_workbench(stage):
            raise ValueError("Phase 2 workbench does not match source")
    if "sizing" in packages:
        from .phase2_sizing import build_sizing_context
        if packages["sizing"] != build_sizing_context(stage):
            raise ValueError("Phase 2 sizing does not match source")
    for key in ("analytics", "lab"):
        if key in packages and packages[key]["source_id"] != stage["source_id"]:
            raise ValueError("Phase 2 research source mismatch")
    digest = payload["content_sha256"]
    if not isinstance(digest, str) or not _HASH.fullmatch(digest) or digest != _digest({k: v for k, v in payload.items() if k != "content_sha256"}):
        raise ValueError("Phase 2 checksum mismatch")
    if len(_canonical(payload).encode("utf-8")) + 1 > MAX_BYTES:
        raise ValueError("Phase 2 bundle exceeds budget")


def build_phase2(stage: Mapping[str, Any], root: Path, *, now: datetime) -> dict[str, Any]:
    """Build reviewed package projections, never scan or write live data."""
    validate_staging_snapshot(stage)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Phase 2 build time must have an offset")
    now = now.astimezone(timezone.utc)
    if now.isoformat() != stage["generated_at"]:
        raise ValueError("Phase 2 build must use the same capture time")
    packages: dict[str, Any] = {}
    for key, module, function, signature in BUILDERS:
        fn = getattr(importlib.import_module(f".{module}", package=__package__), function)
        if signature == "root":
            packages[key] = fn(root, now=now)
        elif signature == "snapshot":
            packages[key] = fn(stage)
        elif signature == "both":
            packages[key] = fn(stage, root, now=now)
        elif signature == "constant":
            packages[key] = fn()
        else:
            raise ValueError("Unknown package builder signature")
    payload = {"schema_version": SCHEMA_VERSION, "generated_at": stage["generated_at"],
               "source_observed_at": stage["source_observed_at"], "stage_sha256": stage["content_sha256"],
               "packages": packages}
    payload["content_sha256"] = _digest(payload)
    validate_phase2(payload, stage)
    return payload


def write_phase2(path: Path, payload: Mapping[str, Any], stage: Mapping[str, Any]) -> None:
    """Write only a validated file to the caller's staged temporary destination."""
    if path.name != FILENAME or path.is_symlink() or path.parent.is_symlink():
        raise ValueError("Phase 2 destination must be a non-symlink staging sidecar")
    validate_phase2(payload, stage)
    path.write_text(_canonical(payload) + "\n", encoding="utf-8")


def read_phase2(path: Path, stage: Mapping[str, Any]) -> dict[str, Any]:
    """Fail closed on mismatch, invalid size, malformed JSON or corrupted data."""
    if path.name != FILENAME or path.is_symlink() or path.parent.is_symlink() or not path.is_file():
        raise ValueError("Phase 2 sidecar not readable")
    with path.open("rb") as handle:
        raw = handle.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Phase 2 sidecar not readable")
    payload = json.loads(raw, object_pairs_hook=_unique_pairs)
    if not isinstance(payload, dict):
        raise ValueError("Phase 2 object required")
    validate_phase2(payload, stage)
    return payload
