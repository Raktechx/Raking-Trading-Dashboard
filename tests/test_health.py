"""Health metadata is honest, atomic, allowlisted and never includes raw errors."""
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path

import pytest

from raking.health import build_health, write_health, main

START = datetime(2026, 12, 24, 5, 30, tzinfo=timezone.utc)
END = START + timedelta(seconds=20)
OK = {"scan": "ok", "swing": "ok", "snapshot": "ok"}


def state():
    return {"updated": START.isoformat(), "checked_at": END.isoformat(),
            "status": {"NIFTY": "OK sample secret-xyz", "BANKNIFTY": "error secret-xyz",
                       "SENSEX": "OK", "STOCKS": "OK", "private": "secret-xyz"},
            "secret": "secret-xyz"}


def test_current_cycle_reports_only_fixed_source_labels():
    result = build_health(state(), started_at=START, finished_at=END, components=OK)
    assert result["sources"]["NIFTY"]["status"] == "ok"
    assert result["sources"]["BANKNIFTY"]["status"] == "error"
    assert result["error_counts"]["total_source"] == 1
    assert result["error_counts"]["total_component"] == 0
    assert "secret-xyz" not in json.dumps(result)
    assert set(result["sources"]) == {"NIFTY", "BANKNIFTY", "SENSEX", "STOCKS"}


def test_failed_scan_or_old_check_never_reports_healthy():
    result = build_health(state(), started_at=START, finished_at=END,
                          components={**OK, "scan": "error"})
    assert all(row["status"] == "unavailable" for row in result["sources"].values())
    assert result["error_counts"]["total_component"] == 1
    result = build_health(state(), started_at=END + timedelta(seconds=1),
                          finished_at=END + timedelta(minutes=1), components=OK)
    assert result["error_counts"]["total_source"] == 4


def test_market_closed_does_not_claim_scan_or_error():
    result = build_health(state(), started_at=START, finished_at=END,
                          components={"scan": "skipped", "swing": "skipped", "snapshot": "ok"},
                          market_closed=True)
    assert all(row["status"] == "market_closed" for row in result["sources"].values())
    assert result["error_counts"]["total_source"] == 0
    assert result["last_scan_at"] is not None


def test_atomic_write_preserves_previous_file_on_failure(tmp_path, monkeypatch):
    path = tmp_path / "health.json"
    write_health(path, {"old": True})
    def fail(*args):
        raise OSError("private exception")
    monkeypatch.setattr("raking.health.os.replace", fail)
    with pytest.raises(OSError):
        write_health(path, {"new": True})
    assert json.loads(path.read_text()) == {"old": True}
    assert list(tmp_path.iterdir()) == [path]


def test_cli_missing_feed_file_is_safe(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("raking.health.config.DATA_DIR", Path(tmp_path))
    code = main(["--started-at", START.isoformat(), "--scan", "error",
                 "--swing", "ok", "--snapshot", "ok"])
    assert code == 0
    result = json.loads((tmp_path / "health.json").read_text())
    assert result["error_counts"]["total_component"] == 1
    assert json.loads(capsys.readouterr().out)["status"] == "ok"


def test_fresh_scan_explicit_closed_status_overrides_old_feed_health():
    result = build_health({**state(), "market": "⚪ Market closed"},
                          started_at=START, finished_at=END, components=OK)
    assert result["market_closed"] is True
    assert result["error_counts"]["total_source"] == 0


def test_failed_source_keeps_only_stale_prior_good_timestamp():
    previous = build_health(state(), started_at=START, finished_at=END, components=OK)
    later = END + timedelta(minutes=5)
    result = build_health(state(), started_at=later, finished_at=later + timedelta(seconds=1),
                          components={**OK, "scan": "error"}, previous_health=previous)
    row = result["sources"]["NIFTY"]
    assert row["status"] == "unavailable"
    assert row["last_recorded_check"] is None
    assert row["last_good_check"] == previous["sources"]["NIFTY"]["last_good_check"]
    assert row["stale_fallback"] is True
    assert result["sources"]["BANKNIFTY"]["last_good_check"] is None
    assert result["sources"]["BANKNIFTY"]["stale_fallback"] is False


def test_prior_health_timestamp_is_not_trusted_if_future_or_malformed():
    future = (END + timedelta(days=1)).isoformat()
    prior = {"sources": {"NIFTY": {"last_good_check": future},
                         "BANKNIFTY": {"last_good_check": "secret-value"}}}
    result = build_health({}, started_at=START, finished_at=END,
                          components={**OK, "scan": "error"}, previous_health=prior)
    assert not any(row["stale_fallback"] for row in result["sources"].values())
    assert "secret-value" not in json.dumps(result)
