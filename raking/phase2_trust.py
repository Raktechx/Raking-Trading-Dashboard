"""Phase 2 data trust: read-only allowlisted public evidence, never live health writes."""
from __future__ import annotations

import csv
import gzip
import math
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any

from .operations_health import WATCHDOG_SECONDS
from .paper_ledger import reconcile_totals
from .staging_snapshot import FEED_NAMES, STALE_AFTER_MINUTES, validate_staging_snapshot

FRESH_SECONDS = STALE_AFTER_MINUTES * 60
_CHANGELOG_LIMIT = 100_000
_ARCHIVE_LIMIT = 4096
_SAFE_CHANGELOG = re.compile(r"[A-Za-z0-9 ()—–,.:;/%≥<>=+·|#_\-]{1,240}\Z")
_UNSAFE = re.compile(r"api[_ -]?key|token|password|secret|bearer|chat[_ -]?id|https?://|<\s*[/!?A-Za-z]|[A-Za-z0-9_-]{48,}", re.I)


def _freshness(observed: object, reported: str, now: datetime, threshold: int) -> dict[str, Any]:
    """Keep observation time/age independent from producer-reported status."""
    when = None
    if isinstance(observed, str) and len(observed) <= 40:
        try:
            stamp = datetime.fromisoformat(observed.replace("Z", "+00:00"))
            if stamp.tzinfo is not None and stamp.utcoffset() is not None:
                when = stamp.astimezone(timezone.utc)
        except (TypeError, ValueError, OverflowError):
            pass
    age = (now - when).total_seconds() if when is not None else None
    if age is not None and age < 0:
        fresh = "unavailable"
        age = None
    elif reported in {"error", "unavailable"}:
        fresh = "unavailable"
    elif when is None:
        fresh = "unknown"
    elif age is not None and (age > threshold or reported == "stale"):
        fresh = "stale"
    else:
        fresh = "current"
    return {"observed_at": when.isoformat() if when is not None else None,
            "age_seconds": round(age, 3) if age is not None else None,
            "stale_after_seconds": threshold, "freshness": fresh}


def _source_rows(snapshot: Mapping[str, Any], now: datetime) -> list[dict[str, Any]]:
    health = snapshot["health"]
    rows = [
        {"source": "Paper snapshot", "status": "recorded", "source_kind": snapshot["source_time_basis"],
         **_freshness(snapshot["source_observed_at"], "recorded", now, FRESH_SECONDS)},
        {"source": "Health observation", "status": "recorded" if health["reported_at"] else "unavailable",
         "source_kind": "recorded health or matched legacy snapshot",
         **_freshness(health["reported_at"], "recorded" if health["reported_at"] else "unavailable", now, FRESH_SECONDS)},
    ]
    for name in FEED_NAMES:
        feed = health["sources"][name]
        rows.append({"source": name, "status": feed["status"], "source_kind": "recorded feed check",
                     **_freshness(feed["last_recorded_check"], feed["status"], now, FRESH_SECONDS)})
    checks = snapshot["index_checks"]
    rows.append({"source": "Index condition checks", "status": "recorded" if checks else "unavailable",
                 "source_kind": "recorded live state",
                 **_freshness(checks["observed_at"] if checks else None, "recorded" if checks else "unavailable", now, FRESH_SECONDS)})
    ops = snapshot["operations"]
    rows.append({"source": "Operations monitor", "status": "recorded" if ops else "unavailable",
                 "source_kind": "operations observation",
                 **_freshness(ops["checked_at"] if ops else None, "recorded" if ops else "unavailable", now, WATCHDOG_SECONDS)})
    rows.append({"source": "Last scan", "status": "recorded" if health["last_scan_at"] else "unavailable",
                 "source_kind": "cycle health",
                 **_freshness(health["last_scan_at"], "recorded" if health["last_scan_at"] else "unavailable", now, WATCHDOG_SECONDS)})
    return rows


def _read_changelog(root: Path) -> list[str]:
    """Read bounded plain-text headings/package excerpts, excluding secret-like text."""
    path = root / "CHANGELOG.md"
    if path.is_symlink() or not path.is_file():
        return []
    try:
        with path.open("rb") as handle:
            raw = handle.read(_CHANGELOG_LIMIT + 1)
        if len(raw) > _CHANGELOG_LIMIT:
            return []
        lines = raw.decode("utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    out: list[str] = []
    for line in lines:
        title = None
        if line.startswith("## ") or line.startswith("### "):
            title = line.lstrip("# ").strip()
        elif line.startswith("| ") and " | " in line:
            cells = line.strip("| ").split(" | ")
            if len(cells) >= 4 and cells[0] != "Package":
                # Package and main-change summary only, no links or markup.
                main = cells[2].replace(chr(96), "").replace("*", "")
                title = cells[0] + ": " + main
        if title and _SAFE_CHANGELOG.fullmatch(title) and not _UNSAFE.search(title):
            out.append(title)
        if len(out) == 24:
            break
    return out


def _archive_quality(root: Path) -> dict[str, Any]:
    """Replay bounded actual archived daily NIFTY50 sample through WP-B validator."""
    bad = {"source": "swingbars_research.csv.gz / NIFTY50",
           "kind": "offline archived validator replay", "status": "unavailable",
           "sample_rows": None, "valid_rows": None, "quarantined_rows": None,
           "missing_candle_count": None, "source_from": None, "source_to": None,
           "issues": {}, "warnings": {}, "reason": "recorded archive sample absent or invalid"}
    data_dir = root / "data"
    path = data_dir / "swingbars_research.csv.gz"
    if data_dir.is_symlink() or path.is_symlink() or not path.is_file():
        return bad
    try:
        import pandas as pd
        from .candle_validation import validate_candles
        rows = []
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != ["date", "open", "high", "low", "close", "volume", "sym"]:
                return bad
            for i, row in enumerate(reader):
                if i >= _ARCHIVE_LIMIT:
                    break
                if row["sym"] != "NIFTY50":
                    if rows:
                        break
                    continue
                rows.append({key: row[key] for key in ("date", "open", "high", "low", "close", "volume")})
        if not rows:
            return bad
        frame = pd.DataFrame(rows)
        frame["ts"] = pd.to_datetime(frame.pop("date"), format="%Y-%m-%d", errors="coerce").dt.tz_localize("Asia/Kolkata")
        result = validate_candles(frame, "spot")
        available_dates = frame["ts"].dropna()
        return {**bad, "status": "replayed",
                "sample_rows": len(frame), "valid_rows": len(result.candles),
                "quarantined_rows": len(result.quarantine),
                "source_from": available_dates.min().date().isoformat() if len(available_dates) else None,
                "source_to": available_dates.max().date().isoformat() if len(available_dates) else None,
                "issues": result.issues, "warnings": result.warnings,
                "reason": "daily archive only; missing sessions not measured"}
    except (OSError, EOFError, UnicodeError, ValueError, TypeError, KeyError, ImportError, OverflowError):
        return bad


def build_trust(snapshot: Mapping[str, Any], root: Path, *, now: datetime) -> dict[str, Any]:
    """Build a staging-only trust view; invalid snapshot never reconciles as zero."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("trust time must be timezone aware")
    validate_staging_snapshot(dict(snapshot))
    rows = reconcile_totals(snapshot["ledger"])
    counts = {"signals": len(snapshot["ledger"]), "closed": sum(row["closed"] for row in rows),
              "open": sum(row["open"] for row in rows), "pending": sum(row["pending"] for row in rows),
              "unknown": sum(row["unknown"] for row in rows), "with_net": sum(row["priced_closed"] for row in rows)}
    monetary_rows = []
    for row in rows:
        vals = [item["net_pnl"] for item in snapshot["ledger"].values()
                if item["group"] == row["group"] and item["cohort"] == row["cohort"] and
                item["model"] == row["model"] and item["status"] == "CLOSED" and item["net_pnl"] is not None]
        measured = math.fsum(vals) if vals else None
        monetary_rows.append({**row, "recomputed_known_net_pnl": measured,
                              "monetary_match": measured == row["known_net_pnl"]})
    counts_match = counts == snapshot["counts"] and len(snapshot["signals"]) == counts["signals"]
    return {
        "sources": _source_rows(snapshot, now),
        "reconciliation": {
            "status": "reconciled" if counts_match and all(row["monetary_match"] for row in monetary_rows) else "mismatch",
            "counts": [{"metric": metric, "snapshot": snapshot["counts"][metric], "recomputed": counts[metric]}
                       for metric in counts],
            "signal_rows": len(snapshot["signals"]), "ledger_rows": len(snapshot["ledger"]), "cohorts": monetary_rows,
        },
        "quality_log": [
            {"source": "Phase-1 production validators", "kind": "recorded production quality log",
             "status": "unavailable", "sample_rows": None, "valid_rows": None,
             "quarantined_rows": None, "missing_candle_count": None, "source_from": None,
             "source_to": None, "issues": {}, "warnings": {},
             "reason": "validator reason counts are not persisted in the available public scan snapshot"},
            _archive_quality(root),
        ],
        "build": {"schema_version": snapshot["schema_version"], "contract_version": snapshot["contract_version"],
                  "generated_at": snapshot["generated_at"], "source_observed_at": snapshot["source_observed_at"],
                  "source_id": snapshot["source_id"], "content_sha256": snapshot["content_sha256"],
                  "release": "staging only", "changelog": _read_changelog(root), "rollback_path": "../RUNBOOK.md"},
        "notices": [
            "Observation time is distinct from dashboard build time; closed markets can legitimately have old data.",
            "Blocked counterfactuals and unblocked paper results remain separate; missing equity costs are not zero.",
            "Historical validator replay is not a production quarantine log or evidence of live-session stability.",
        ],
    }
