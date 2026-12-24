from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path

import pytest

from raking.operations_health import (IST, WORKFLOWS, build_operations,
                                      validate_operations, write_operations)
from raking.staging_snapshot import build_staging_snapshot, build_from_files, StagingSnapshotError
from raking.next_dashboard_data import build_view


NOW = datetime(2026, 12, 24, 11, 0, tzinfo=IST)
START = NOW.replace(hour=9, minute=15)
END = NOW.replace(hour=15, minute=30)
OPEN = {"NSE": [(START, END)], "BSE": [(START, END)]}
CLOSED = {"NSE": [], "BSE": []}


def live(ago):
    return {"updated": (NOW - timedelta(seconds=ago)).strftime("%Y-%m-%d %H:%M:%S"), "secret": "never-print"}


@pytest.mark.parametrize(("age", "sessions", "expected"), [
    (600, OPEN, "ok"), (601, OPEN, "stalled"), (601, None, "possible_stall"),
    (600, None, "unknown_calendar"), (601, CLOSED, "market_closed"),
    (-1, OPEN, "future"),
])
def test_threshold_and_calendar(age, sessions, expected):
    out = build_operations(now=NOW, live_state=live(age), sessions=sessions)
    assert out["scan"]["status"] == expected
    assert out["scan"]["age_seconds"] == age
    assert "never-print" not in json.dumps(out)


def test_missing_grace_holiday_and_after_hours():
    assert build_operations(now=NOW, sessions=OPEN)["scan"]["status"] == "missing"
    assert build_operations(now=NOW, live_state={"updated": "2026-12-24"}, sessions=OPEN)["scan"]["status"] == "missing"
    assert build_operations(now=START + timedelta(minutes=10), live_state={"updated": "2026-12-23 15:30:00"}, sessions=OPEN)["scan"]["status"] == "opening_grace"
    for now in (NOW.replace(hour=8), END, NOW + timedelta(days=2)):
        assert build_operations(now=now)["scan"]["status"] == "market_closed"
    assert build_operations(now=NOW, sessions=CLOSED)["scan"]["status"] == "market_closed"
    assert build_operations(now=NOW, sessions={"NSE": [], "BSE": None})["market_state"] == "unknown"


def test_health_chooses_trusted_newer_scan_and_future_is_explicit():
    h = {"last_scan_at": (NOW - timedelta(seconds=50)).isoformat(), "cycle_finished_at": NOW.isoformat()}
    assert build_operations(now=NOW, health=h, live_state=live(100), sessions=OPEN)["scan"]["source"] == "health"
    h["last_scan_at"] = (NOW + timedelta(seconds=10)).isoformat()
    assert build_operations(now=NOW, health=h, sessions=OPEN)["scan"]["status"] == "future"


def test_runs_allowlisted_and_invalid_operations_rejected(tmp_path):
    raw = {"status": "completed", "conclusion": "success", "createdAt": (NOW - timedelta(minutes=10)).isoformat(),
           "updatedAt": NOW.isoformat(), "url": "https://private.example/secret", "databaseId": 123}
    result = build_operations(now=NOW, sessions=OPEN, live_state=live(600),
                              runs={"scan.yml": raw, "unknown.yml": raw, "swing.yml": dict(raw, conclusion="secret")})
    assert set(result["runs"]) == set(WORKFLOWS)
    assert result["runs"]["scan.yml"]["conclusion"] == "success"
    assert result["runs"]["swing.yml"]["status"] == "unavailable"
    assert "private.example" not in json.dumps(result)
    for change in (lambda r: r["scan"].update({"status": "stalled"}),
                   lambda r: r["runs"]["scan.yml"].update({"url": "private"}),
                   lambda r: r.update({"checked_at": "future"}),
                   lambda r: r["runs"].update({"unknown": {}})):
        bad = deepcopy(result)
        change(bad)
        with pytest.raises(ValueError):
            validate_operations(bad)
        with pytest.raises(StagingSnapshotError):
            build_staging_snapshot({}, generated_at=NOW, operations=bad)
    path = tmp_path / "staging_operations.json"
    write_operations(path, result)
    assert json.loads(path.read_text()) == result
    with pytest.raises(ValueError):
        write_operations(tmp_path / "health.json", result)


def test_staging_projection_and_historical_freshness(tmp_path):
    result = build_operations(now=NOW, sessions=OPEN, live_state=live(601))
    path = tmp_path / "staging_operations.json"
    write_operations(path, result)
    opts = tmp_path / "signals.json"
    opts.write_text("{}")
    snapshot = build_from_files(opts, generated_at=NOW, operations_path=path)
    assert snapshot["operations"] == result
    assert snapshot["schema_version"] == 3
    view = build_view(snapshot, now=NOW)
    assert view["meta"]["operations_freshness"] == "current"
    assert view["meta"]["operations_checked_at"] == result["checked_at"]
    view = build_view(snapshot, now=NOW + timedelta(minutes=11))
    assert view["meta"]["operations_freshness"] == "stale"
    assert any(m["label"] == "Operations check" and "stalled (recorded; stale)" == m["value"]
               for m in view["sections"][0]["metrics"])
    assert len(view["sections"][-1]["tables"][-1]["rows"]) == len(WORKFLOWS)
    with pytest.raises(StagingSnapshotError):
        build_staging_snapshot({}, generated_at=NOW - timedelta(seconds=1), operations=result)


def test_workflow_telemetry_only():
    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/master-operations-health.yml").read_text()
    assert "actions: read" in workflow
    assert "git add -- data/staging_operations.json" in workflow
    assert "secrets." not in workflow
    assert "git push --force" not in workflow
    assert "refs/heads/main" in workflow



def test_corrupt_optional_ops_never_erases_valid_ledger(tmp_path):
    opts = tmp_path / "signals.json"
    opts.write_text("{}")
    path = tmp_path / "staging_operations.json"
    path.write_text('{"invalid":"mock-sensitive"}')
    snapshot = build_from_files(opts, generated_at=NOW, operations_path=path)
    assert snapshot["operations"] is None
    assert "mock-sensitive" not in json.dumps(snapshot)
    assert build_view(snapshot, now=NOW)["meta"]["operations_freshness"] == "unavailable"


def test_aware_live_update_is_supported():
    stamp = (NOW - timedelta(seconds=601)).isoformat()
    assert build_operations(now=NOW, live_state={"updated": stamp}, sessions=OPEN)["scan"]["status"] == "stalled"
