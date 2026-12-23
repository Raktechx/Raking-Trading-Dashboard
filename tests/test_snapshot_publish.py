import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from raking import config, store
from raking.snapshot import SnapshotError, validate_snapshot
from raking.snapshot_publish import publish_current_snapshot

IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture
def publisher_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "STORE", tmp_path / "signals.json")
    monkeypatch.setattr(config, "RULES_VERSION", "rules-test")
    store.save({
        "sig-1": {
            "id": "sig-1", "day": "2026-12-23", "index": "NIFTY", "group": "INDEX",
            "side": "CE", "signal_time": "10:00", "entry": 100.0, "tp": 120.0,
            "sl": 90.0, "result": "OPEN", "rules_version": "rules-test",
            "opt_key": "PRIVATE|INSTRUMENT", "chat_id": "PRIVATE",
        }
    })
    return tmp_path


def test_publishes_valid_public_snapshot_atomically(publisher_paths):
    root = publisher_paths
    stamp = datetime(2026, 12, 23, 10, 0, tzinfo=IST)
    snapshot = publish_current_snapshot(
        generated_at=stamp, health={"NIFTY": "ok"}, feeds={"NIFTY": stamp.isoformat()}, root=root,
    )
    current = root / "docs" / "snapshot.json"
    assert current.exists()
    saved = json.loads(current.read_text(encoding="utf-8"))
    validate_snapshot(saved)
    assert saved == snapshot
    assert saved["snapshot_id"] == "rules-test|2026-12-23|1"
    assert "opt_key" not in saved["signals"]["sig-1"]
    assert "chat_id" not in saved["signals"]["sig-1"]
    assert not list(current.parent.glob("*.tmp"))
    assert not list(current.parent.glob(".snapshot.json.*.tmp"))


def test_sequence_increments_for_each_publication_same_day(publisher_paths):
    root = publisher_paths
    stamp = datetime(2026, 12, 23, 10, 0, tzinfo=IST)
    first = publish_current_snapshot(generated_at=stamp, root=root)
    second = publish_current_snapshot(generated_at=stamp + timedelta(minutes=5), root=root)
    assert first["snapshot_id"] == "rules-test|2026-12-23|1"
    assert second["snapshot_id"] == "rules-test|2026-12-23|2"


def test_close_archives_snapshot_and_prunes_beyond_60_days(publisher_paths):
    root = publisher_paths
    archive = root / "data" / "snapshots"
    archive.mkdir(parents=True)
    (archive / "2026-10-24.json").write_text("old", encoding="utf-8")
    (archive / "2026-10-25.json").write_text("keep-boundary", encoding="utf-8")
    (archive / "not-a-date.json").write_text("leave-unrecognised", encoding="utf-8")
    stamp = datetime(2026, 12, 23, 15, 46, tzinfo=IST)
    snapshot = publish_current_snapshot(generated_at=stamp, market_closed=True, root=root)
    archived = json.loads((archive / "2026-12-23.json").read_text(encoding="utf-8"))
    assert archived == snapshot
    assert not (archive / "2026-10-24.json").exists()
    assert (archive / "2026-10-25.json").exists()
    assert (archive / "not-a-date.json").exists()


def test_refuses_to_overwrite_corrupt_current_snapshot(publisher_paths):
    root = publisher_paths
    current = root / "docs" / "snapshot.json"
    current.parent.mkdir(parents=True)
    current.write_text("{broken", encoding="utf-8")
    with pytest.raises(SnapshotError, match="refusing to overwrite"):
        publish_current_snapshot(
            generated_at=datetime(2026, 12, 23, 10, 0, tzinfo=IST), root=root,
        )
    assert current.read_text(encoding="utf-8") == "{broken"


def test_rejects_naive_generated_at(publisher_paths):
    with pytest.raises(SnapshotError, match="timezone-aware"):
        publish_current_snapshot(
            generated_at=datetime(2026, 12, 23, 10, 0), root=publisher_paths,
        )


def test_publisher_includes_public_swing_projection_and_marks_missing_source(publisher_paths):
    root = publisher_paths
    swing_path = root / "data" / "pullback_signals.json"
    swing_path.parent.mkdir(parents=True, exist_ok=True)
    swing_path.write_text(json.dumps({
        "pending": [{"sym": "ABC", "signal": "2026-12-22", "rsi2": 1.5,
                     "limit": 100, "sl": 90, "tp": 120}],
        "open": [], "closed": [],
        "private": "must not be copied",
    }), encoding="utf-8")
    snapshot = publish_current_snapshot(
        generated_at=datetime(2026, 12, 23, 10, 0, tzinfo=IST), root=root,
    )
    assert snapshot["swing"]["available"] is True
    assert list(snapshot["swing"]["records"]) == ["2026-12-22|ABC"]
    assert "private" not in snapshot["swing"]
    validate_snapshot(snapshot)


def test_publisher_marks_unreadable_swing_source_unavailable(publisher_paths):
    root = publisher_paths
    swing_path = root / "data" / "pullback_signals.json"
    swing_path.parent.mkdir(parents=True, exist_ok=True)
    swing_path.write_text("{broken", encoding="utf-8")
    snapshot = publish_current_snapshot(
        generated_at=datetime(2026, 12, 23, 10, 0, tzinfo=IST), root=root,
    )
    assert snapshot["swing"] == {"available": False, "records": {}}
    validate_snapshot(snapshot)
