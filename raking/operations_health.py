"""Read-only scanner freshness watchdog and allowlisted workflow-run telemetry.

No restart, alert, credential lookup, broker action or live health overwrite.
"""
from __future__ import annotations

import argparse
from datetime import datetime, time, timezone
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile
from typing import Any, Mapping
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
SCHEMA_VERSION = 1
WATCHDOG_SECONDS = 600
WORKFLOWS = ("scan.yml", "swing.yml", "dashboard-pages.yml",
             "master-weekly-research.yml", "next-dashboard-checks.yml", "ci.yml", "watchdog.yml",
             "wake.yml", "master-operations-health.yml", "master-ledger-backup.yml")
RUN_STATUSES = {"queued", "in_progress", "completed", "requested", "waiting", "pending", "unavailable"}
CONCLUSIONS = {"success", "failure", "neutral", "cancelled", "skipped", "timed_out", "action_required", "stale", "startup_failure"}


def _stamp(v, *, local=False):
    try:
        d = v if isinstance(v, datetime) else datetime.fromisoformat(v.replace("Z", "+00:00")) if isinstance(v, str) and len(v) <= 40 else None
        if d is None:
            return None
        if d.tzinfo is None or d.utcoffset() is None:
            if not local:
                return None
            d = d.replace(tzinfo=IST)
        return d.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def _iso(d):
    return d.isoformat() if d is not None else None


def _market(now, sessions):
    local = now.astimezone(IST)
    normal_start = datetime.combine(local.date(), time(9, 15), IST)
    normal_end = datetime.combine(local.date(), time(15, 30), IST)
    if local.weekday() >= 5 or not normal_start <= local < normal_end:
        return "closed", None
    # A known session on either exchange confirms a regular market session.
    unknown = sessions is None or not {"NSE", "BSE"}.issubset(sessions)
    starts = []
    if sessions is not None:
        for windows in sessions.values():
            if windows is None:
                unknown = True
                continue
            for start, end in windows:
                if max(start, normal_start) <= local < min(end, normal_end):
                    starts.append(max(start, normal_start).astimezone(timezone.utc))
    if starts:
        return "open", min(starts)
    return ("unknown", normal_start.astimezone(timezone.utc)) if unknown else ("closed", None)


def _scan_status(market, now, last, session_start):
    age = (now - last).total_seconds() if last is not None else None
    if market == "closed":
        return "market_closed", age
    if age is None:
        return "missing", None
    if age < 0:
        return "future", age
    if session_start is not None and last < session_start and (now - session_start).total_seconds() <= WATCHDOG_SECONDS:
        return "opening_grace", age
    if age > WATCHDOG_SECONDS:
        return ("stalled" if market == "open" else "possible_stall"), age
    return ("ok" if market == "open" else "unknown_calendar"), age


def _unavailable_run():
    return {"status": "unavailable", "conclusion": None, "created_at": None, "updated_at": None}


def project_run(raw: object, checked: datetime) -> dict[str, Any]:
    """Project only fixed, validated run status and timestamp fields."""
    if not isinstance(raw, Mapping):
        return _unavailable_run()
    status, conclusion = raw.get("status"), raw.get("conclusion") or None
    created, updated = _stamp(raw.get("createdAt")), _stamp(raw.get("updatedAt"))
    if (not isinstance(status, str) or status not in RUN_STATUSES - {"unavailable"} or
            (conclusion is not None and (not isinstance(conclusion, str) or conclusion not in CONCLUSIONS)) or
            (status == "completed") != (conclusion is not None) or
            created is None or updated is None or not created <= updated <= checked):
        return _unavailable_run()
    return {"status": status, "conclusion": conclusion, "created_at": _iso(created), "updated_at": _iso(updated)}


def build_operations(*, now: datetime, live_state: Mapping[str, Any] | None = None,
                     health: Mapping[str, Any] | None = None,
                     sessions: Mapping[str, tuple[tuple[datetime, datetime], ...] | None] | None = None,
                     runs: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Compute recorded freshness and operations flags without orders or alerts."""
    checked = _stamp(now)
    if checked is None:
        raise ValueError("invalid check timestamp")
    state, start = _market(checked, sessions)
    live_value = live_state.get("updated") if isinstance(live_state, Mapping) else None
    live = _stamp(live_value, local=True) if isinstance(live_value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?", live_value) else None
    health_time = _stamp(health.get("last_scan_at")) if isinstance(health, Mapping) else None
    health_check = _stamp(health.get("cycle_finished_at")) if isinstance(health, Mapping) else None
    # Health copy must be internally ordered; a newer live timestamp can be
    # used when the last health write lagged. Never silently ignore a future scan.
    if health_time is not None and health_time <= checked and (health_check is None or health_time > health_check or health_check > checked):
        health_time = None
    candidates = [(stamp, source) for stamp, source in ((live, "live_state"), (health_time, "health")) if stamp is not None]
    last, source = max(candidates) if candidates else (None, "unavailable")
    status, age = _scan_status(state, checked, last, start)
    out = {"schema_version": SCHEMA_VERSION, "checked_at": _iso(checked), "market_state": state,
           "session_started_at": _iso(start), "scan": {"last_scan_at": _iso(last), "source": source,
           "age_seconds": age, "status": status}, "runs": {
               name: project_run((runs or {}).get(name), checked) for name in WORKFLOWS}}
    validate_operations(out)
    return out


def validate_operations(data: object, *, generated_at: datetime | None = None) -> None:
    """Exact public contract and semantic consistency; never echo invalid input."""
    def fail():
        raise ValueError("invalid operations health")
    if not isinstance(data, dict) or set(data) != {"schema_version", "checked_at", "market_state", "session_started_at", "scan", "runs"}:
        fail()
    if type(data["schema_version"]) is not int or data["schema_version"] != SCHEMA_VERSION:
        fail()
    checked = _stamp(data["checked_at"])
    if checked is None or _iso(checked) != data["checked_at"] or (generated_at is not None and checked > generated_at):
        fail()
    market = data["market_state"]
    if market not in ("open", "closed", "unknown"):
        fail()
    start = _stamp(data["session_started_at"])
    if _iso(start) != data["session_started_at"] or (market == "closed") != (start is None) or (start is not None and start > checked):
        fail()
    if start is not None:
        local = checked.astimezone(IST)
        normal_start = datetime.combine(local.date(), time(9, 15), IST)
        normal_end = datetime.combine(local.date(), time(15, 30), IST)
        if local.weekday() >= 5 or not normal_start <= start <= local < normal_end:
            fail()
        if market == "unknown" and start != normal_start:
            fail()
    scan = data["scan"]
    if not isinstance(scan, dict) or set(scan) != {"last_scan_at", "source", "age_seconds", "status"}:
        fail()
    last = _stamp(scan["last_scan_at"])
    if _iso(last) != scan["last_scan_at"] or scan["source"] not in ("health", "live_state", "unavailable") or (last is None) != (scan["source"] == "unavailable"):
        fail()
    expected, age = _scan_status(market, checked, last, start)
    if scan["status"] != expected or (scan["age_seconds"] is not None and type(scan["age_seconds"]) not in (int, float)) or scan["age_seconds"] != age:
        fail()
    runs = data["runs"]
    if not isinstance(runs, dict) or set(runs) != set(WORKFLOWS):
        fail()
    for run in runs.values():
        if not isinstance(run, dict) or set(run) != {"status", "conclusion", "created_at", "updated_at"}:
            fail()
        projected = project_run({"status": run["status"], "conclusion": run["conclusion"], "createdAt": run["created_at"], "updatedAt": run["updated_at"]}, checked)
        if run != projected:
            fail()


def _read(path):
    try:
        with path.open("rb") as handle:
            data = handle.read(8_000_001)
        if len(data) > 8_000_000:
            return None
        return json.loads(data)
    except (OSError, ValueError, RecursionError):
        return None


def fetch_sessions(now: datetime) -> dict[str, tuple[tuple[datetime, datetime], ...] | None] | None:
    """Only the public holiday endpoint, with no broker authentication."""
    import requests
    from .holidays import URL, _validated, session_windows
    local = now.astimezone(IST)
    try:
        response = requests.get(URL, headers={"Accept": "application/json"}, timeout=8)
        payload = response.json() if response.ok else None
        rows = _validated(payload.get("data"), local.year) if isinstance(payload, dict) and payload.get("status") == "success" else None
        if rows is not None:
            return {ex: session_windows(ex, local, rows) for ex in ("NSE", "BSE")}
    except (requests.RequestException, ValueError, TypeError, OSError):
        pass
    return None


def fetch_runs() -> dict[str, Any]:
    """One read-only fixed workflow query per named workflow; suppress raw output."""
    runs = {}
    for name in WORKFLOWS:
        try:
            proc = subprocess.run(["gh", "run", "list", "--workflow", name, "--branch", "main",
                                   "--limit", "1", "--json", "status,conclusion,createdAt,updatedAt"],
                                  capture_output=True, text=True, timeout=10, check=False)
            records = json.loads(proc.stdout) if proc.returncode == 0 and len(proc.stdout) <= 32_000 else []
            if isinstance(records, list) and records:
                runs[name] = records[0]
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
    return runs


def write_operations(path: Path, payload: dict[str, Any]) -> None:
    """Atomically replace only the validated staging operations file."""
    validate_operations(payload)
    if path.name != "staging_operations.json" or path.is_symlink():
        raise ValueError("invalid operations destination")
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".staging-operations-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, sort_keys=True, allow_nan=False)
            handle.write("\n")
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def main(argv: list[str] | None = None) -> int:
    """Record public operational observations, never dispatch a workflow."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args(argv)
    try:
        now = datetime.now(timezone.utc)
        sessions = fetch_sessions(now)
        runs = fetch_runs()
        checked = datetime.now(timezone.utc)
        payload = build_operations(now=checked, sessions=sessions, runs=runs,
                                   live_state=_read(args.data_dir / "live_state.json"),
                                   health=_read(args.data_dir / "health.json"))
        write_operations(args.data_dir / "staging_operations.json", payload)
    except (OSError, ValueError, TypeError, OverflowError):
        parser.exit(1, "Operations health unavailable; no scanner files changed.\n")
    print("Allowlisted staging operations health written.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
