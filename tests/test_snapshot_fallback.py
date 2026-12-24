"""Staging fallback requires an explicit, valid previous-good public snapshot."""
import json
from datetime import datetime, timedelta, timezone

from raking.dashboard_data import load_dashboard_snapshot, load_staging_snapshot
from raking.snapshot import build_snapshot

NOW = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)


def snapshot(sequence=1, stamp=NOW):
    return build_snapshot({}, rules_version="rv", generated_at=stamp.isoformat(), sequence=sequence)


def test_current_valid_always_wins_even_when_previous_exists(tmp_path):
    current, backup = tmp_path / "snapshot.json", tmp_path / "previous-good.json"
    current.write_text(json.dumps(snapshot(2)))
    backup.write_text(json.dumps(snapshot()))
    view = load_staging_snapshot(current, previous_good=backup, now=NOW)
    assert view == load_dashboard_snapshot(current, now=NOW)
    assert view["snapshot_id"].endswith("|2")


def test_corrupt_current_uses_unchanged_valid_backup_marked_stale(tmp_path):
    current, backup = tmp_path / "snapshot.json", tmp_path / "previous-good.json"
    current.write_text("{corrupt")
    value = snapshot()
    backup.write_text(json.dumps(value))
    view = load_staging_snapshot(current, previous_good=backup, now=NOW + timedelta(minutes=1))
    assert view["status"] == "stale"  # even inside freshness window
    assert view["reason"] == "previous_good_fallback"
    assert view["fallback_reason"] == "snapshot_unreadable"
    assert view["fallback_used"] is True
    assert view["snapshot_id"] == value["snapshot_id"]
    assert view["generated_at"] == value["generated_at"]
    assert view["age_minutes"] == 1
    assert current.read_text() == "{corrupt"
    assert json.loads(backup.read_text()) == value
    assert load_dashboard_snapshot(current, now=NOW)["status"] == "unavailable"


def test_missing_current_and_corrupt_or_future_backup_fail_closed(tmp_path):
    current, backup = tmp_path / "snapshot.json", tmp_path / "previous-good.json"
    value = snapshot()
    value["content_sha256"] = "0" * 64
    backup.write_text(json.dumps(value))
    invalid = load_staging_snapshot(current, previous_good=backup, now=NOW)
    assert invalid["status"] == "unavailable"
    assert invalid["reason"] == "snapshot_missing"
    assert invalid["fallback_used"] is False
    assert invalid["net_pnl"] is None
    backup.write_text(json.dumps(snapshot(stamp=NOW + timedelta(minutes=1))))
    future = load_staging_snapshot(current, previous_good=backup, now=NOW)
    assert future["status"] == "unavailable"
    assert future["fallback_reason"] == "snapshot_timestamp_in_future"


def test_no_fallback_path_does_not_search_files(tmp_path):
    backup = tmp_path / "previous-good.json"
    backup.write_text(json.dumps(snapshot()))
    assert load_staging_snapshot(tmp_path / "snapshot.json", now=NOW)["status"] == "unavailable"
