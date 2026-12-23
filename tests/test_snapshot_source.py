from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from raking.snapshot_source import FEED_NAMES, health_and_feeds

IST = ZoneInfo("Asia/Kolkata")


def test_maps_ok_and_error_statuses_with_actual_scan_timestamp():
    checked = datetime(2026, 12, 23, 11, 15, tzinfo=IST)
    health, feeds = health_and_feeds(
        {"checked_at": "2026-12-23 11:15:00", "status": {
            "NIFTY": "OK", "BANKNIFTY": "OK (delayed)", "SENSEX": "API error", "STOCKS": "OK (0 checked)",
        }},
        now=checked + timedelta(minutes=2),
    )
    assert health == {"NIFTY": "ok", "BANKNIFTY": "ok", "SENSEX": "error", "STOCKS": "ok"}
    assert set(feeds) == set(FEED_NAMES)
    assert all(value == checked.isoformat() for value in feeds.values())


def test_stale_scan_never_maps_healthy():
    checked = datetime(2026, 12, 23, 11, 0, tzinfo=IST)
    health, feeds = health_and_feeds(
        {"checked_at": "2026-12-23 11:00:00", "status": {name: "OK" for name in FEED_NAMES}},
        now=checked + timedelta(minutes=16),
    )
    assert set(health.values()) == {"stale"}
    assert all(value == checked.isoformat() for value in feeds.values())


def test_missing_or_invalid_health_metadata_is_unavailable_not_green():
    now = datetime(2026, 12, 23, 11, 15, tzinfo=IST)
    for state in ({}, {"checked_at": "not-a-time", "status": {"NIFTY": "OK"}}):
        health, feeds = health_and_feeds(state, now=now)
        assert set(health.values()) == {"unavailable"}
        assert set(feeds.values()) == {None}


def test_missing_feed_status_is_unavailable_even_with_recent_scan():
    now = datetime(2026, 12, 23, 11, 15, tzinfo=IST)
    health, feeds = health_and_feeds(
        {"checked_at": "2026-12-23 11:14:00", "status": {"NIFTY": "OK"}},
        now=now,
    )
    assert health["NIFTY"] == "ok"
    assert feeds["NIFTY"] == datetime(2026, 12, 23, 11, 14, tzinfo=IST).isoformat()
    for name in set(FEED_NAMES) - {"NIFTY"}:
        assert health[name] == "unavailable"
        assert feeds[name] is None


def test_future_scan_timestamp_is_unavailable():
    now = datetime(2026, 12, 23, 11, 15, tzinfo=IST)
    health, feeds = health_and_feeds(
        {"checked_at": "2026-12-23 11:16:00", "status": {name: "OK" for name in FEED_NAMES}},
        now=now,
    )
    assert set(health.values()) == {"unavailable"}
    assert set(feeds.values()) == {None}


def test_close_state_is_explicit_and_preserves_last_good_timestamp():
    checked = datetime(2026, 12, 23, 15, 30, tzinfo=IST)
    health, feeds = health_and_feeds(
        {"checked_at": "2026-12-23 15:30:00", "status": {name: "OK" for name in FEED_NAMES}},
        now=checked + timedelta(minutes=16),
        market_closed=True,
    )
    assert set(health.values()) == {"market_closed"}
    assert all(value == checked.isoformat() for value in feeds.values())


def test_naive_now_is_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        health_and_feeds({}, now=datetime(2026, 12, 23, 11, 15))
