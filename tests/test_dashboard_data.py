"""Tests for the snapshot-only dashboard aggregation layer."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest

from raking.dashboard_data import build_dashboard_view, load_dashboard_snapshot
from raking.snapshot import build_snapshot, canonical_json


NOW = datetime(2026, 12, 23, 10, 15, tzinfo=timezone.utc)
STAMP = "2026-12-23T10:00:00+00:00"


def _snapshot():
    saved = {
        "idx-1": {
            "id": "idx-1", "day": "2026-12-23", "group": "INDEX",
            "result": "OPEN", "rules_version": "rv1",
        },
        "stk-1": {
            "id": "stk-1", "day": "2026-12-23", "group": "STOCK",
            "result": "TP", "pnl_net": 125.0, "rules_version": "rv1",
        },
        "stk-2": {
            "id": "stk-2", "day": "2026-12-22", "group": "STOCK",
            "result": "SL", "pnl_net": -50.0, "rules_version": "rv1",
        },
        "blocked-1": {
            "id": "blocked-1", "day": "2026-12-23", "group": "STOCK",
            "blocked": True, "block_reason": "quality gate", "rules_version": "rv1",
        },
    }
    swing = {
        "pending": [{"sym": "ABC", "signal": "2026-12-23", "rsi2": 1.0, "limit": 100}],
        "open": [], "closed": [],
    }
    return build_snapshot(
        saved, rules_version="rv1", generated_at=STAMP, sequence=1,
        health={"NIFTY": "ok", "STOCKS": "market_closed"},
        swing_state=swing,
    )


def _rehash(snapshot):
    payload = {key: value for key, value in snapshot.items()
               if key not in {"generated_at", "content_sha256"}}
    snapshot["content_sha256"] = hashlib.sha256(
        canonical_json(payload).encode("utf-8")
    ).hexdigest()


def test_aggregates_snapshot_without_reading_live_state():
    view = build_dashboard_view(_snapshot(), now=NOW)
    assert view["status"] == "ok"
    assert view["today"]["count"] == 3
    assert len(view["index_options"]) == 1
    assert len(view["stock_options"]) == 2
    assert "blocked-1" not in {row["id"] for row in view["stock_options"]}
    assert len(view["filters"]["blocked"]) == 1
    assert view["filters"]["blocked"][0]["id"] == "blocked-1"
    assert view["open_trades"] == 1
    assert view["net_pnl"] == 75.0
    assert view["net_pnl_trade_count"] == 2
    assert view["win_rate"] == 50.0
    assert view["profit_factor"] == 2.5
    assert view["drawdown"] is None
    assert view["health"]["status"] == "all_ok"
    assert view["swing"]["available"] is True
    assert len(view["swing"]["records"]) == 1


def test_stale_boundary_is_inclusive_at_limit_and_stale_after_limit():
    snapshot = _snapshot()
    exactly = build_dashboard_view(snapshot, now=NOW, stale_after_minutes=15)
    after = build_dashboard_view(
        snapshot, now=NOW + timedelta(seconds=1), stale_after_minutes=15,
    )
    assert exactly["status"] == "ok"
    assert after["status"] == "stale"
    assert after["snapshot_id"] == exactly["snapshot_id"]


def test_future_snapshot_timestamp_is_unavailable():
    snapshot = _snapshot()
    view = build_dashboard_view(snapshot, now=NOW - timedelta(hours=1))
    assert view["status"] == "unavailable"
    assert view["net_pnl"] is None


def test_partial_net_pnl_is_not_summed_or_reported_as_zero():
    snapshot = _snapshot()
    snapshot["trades"]["stk-2"]["pnl_net"] = None
    _rehash(snapshot)
    view = build_dashboard_view(snapshot, now=NOW)
    assert view["net_pnl"] is None
    assert view["net_pnl_trade_count"] == 0
    assert view["win_rate"] is None


def test_missing_and_corrupt_snapshot_are_unavailable(tmp_path):
    missing = load_dashboard_snapshot(tmp_path / "missing.json", now=NOW)
    assert missing["status"] == "unavailable"
    assert missing["reason"] == "snapshot_missing"
    broken = tmp_path / "snapshot.json"
    broken.write_text("{broken", encoding="utf-8")
    corrupt = load_dashboard_snapshot(broken, now=NOW)
    assert corrupt["status"] == "unavailable"
    assert corrupt["reason"] == "snapshot_unreadable"


def test_snapshot_loader_reads_only_the_given_snapshot_file(tmp_path):
    snapshot_path = tmp_path / "snapshot.json"
    snapshot_path.write_text(json.dumps(_snapshot()), encoding="utf-8")
    view = load_dashboard_snapshot(snapshot_path, now=NOW)
    assert view["status"] == "ok"
    assert view["snapshot_id"] == "rv1|2026-12-23|1"


def test_unknown_snapshot_fields_fail_closed():
    snapshot = _snapshot()
    snapshot["private_token"] = "must not pass"
    view = build_dashboard_view(snapshot, now=NOW)
    assert view["status"] == "unavailable"


def test_partial_health_is_attention_needed():
    snapshot = _snapshot()
    snapshot["health"]["NIFTY"] = "stale"
    _rehash(snapshot)
    view = build_dashboard_view(snapshot, now=NOW)
    assert view["health"]["status"] == "attention_needed"


def test_naive_now_is_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        build_dashboard_view(_snapshot(), now=datetime(2026, 12, 23, 10, 15))
