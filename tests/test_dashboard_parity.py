"""Parity contract tests for the shared snapshot view used by both dashboards.

The renderer modules are deliberately not imported here: PR 3 and the static
renderer are separate slices and may not yet be on main. These tests pin the
common input/output contract first; renderer-level HTML/Streamlit parity is
completed once both renderer slices are integrated.
"""
import json
from datetime import datetime, timedelta, timezone

from raking.dashboard_data import build_dashboard_view, load_dashboard_snapshot
from raking.snapshot import build_snapshot


NOW = datetime(2026, 12, 23, 10, 15, tzinfo=timezone.utc)
STAMP = "2026-12-23T10:00:00+00:00"


def _snapshot(*, mixed_rules=False):
    row_rules = "rv2" if mixed_rules else "rv1"
    saved = {
        "idx-open": {
            "id": "idx-open",
            "day": "2026-12-23",
            "group": "INDEX",
            "result": "OPEN",
            "rules_version": row_rules,
            "tg_state": "sent",
            "result_state": "unconfirmed",
        },
        "stk-win": {
            "id": "stk-win",
            "day": "2026-12-23",
            "group": "STOCK",
            "result": "TP",
            "pnl_net": 125.0,
            "rules_version": "rv1",
            "tg_state": "sent",
            "result_state": "failed",
        },
        "stk-loss": {
            "id": "stk-loss",
            "day": "2026-12-22",
            "group": "STOCK",
            "result": "SL",
            "pnl_net": -50.0,
            "rules_version": "rv1",
            "tg_state": "failed",
            "result_state": "unconfirmed",
        },
        "blocked-1": {
            "id": "blocked-1",
            "day": "2026-12-23",
            "group": "STOCK",
            "blocked": True,
            "block_reason": "quality gate",
            "rules_version": "rv1",
        },
    }
    swing = {
        "pending": [{"sym": "ABC", "signal": "2026-12-23", "rsi2": 1.0, "limit": 100}],
        "open": [],
        "closed": [],
    }
    return build_snapshot(
        saved,
        rules_version="rv1",
        generated_at=STAMP,
        sequence=7,
        health={"NIFTY": "ok", "STOCKS": "market_closed"},
        swing_state=swing,
    )


def _write_snapshot(path, snapshot):
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    return path


def test_memory_and_committed_file_paths_produce_identical_dashboard_view(tmp_path):
    snapshot = _snapshot()
    direct = build_dashboard_view(snapshot, now=NOW)
    loaded = load_dashboard_snapshot(_write_snapshot(tmp_path / "snapshot.json", snapshot), now=NOW)

    assert loaded == direct
    assert loaded["snapshot_id"] == "rv1|2026-12-23|7"
    assert loaded["rules_version"] == "rv1"
    assert loaded["today"]["count"] == 3
    assert [row["id"] for row in loaded["index_options"]] == ["idx-open"]
    assert [row["id"] for row in loaded["stock_options"]] == ["stk-loss", "stk-win"]
    assert [row["id"] for row in loaded["filters"]["blocked"]] == ["blocked-1"]
    assert loaded["swing"]["available"] is True
    assert loaded["net_pnl"] == 75.0
    assert loaded["net_pnl_trade_count"] == 2
    assert loaded["win_rate"] == 50.0
    assert loaded["profit_factor"] == 2.5
    assert loaded["drawdown"] is None


def test_mixed_row_rules_versions_are_preserved_not_silently_relabelled(tmp_path):
    snapshot = _snapshot(mixed_rules=True)
    view = load_dashboard_snapshot(_write_snapshot(tmp_path / "mixed.json", snapshot), now=NOW)

    assert view["status"] == "ok"
    assert view["rules_version"] == "rv1"
    assert view["index_options"][0]["rules_version"] == "rv2"
    assert view["stock_options"][0]["rules_version"] == "rv1"


def test_failed_and_unconfirmed_delivery_fields_survive_shared_projection(tmp_path):
    snapshot = _snapshot()
    view = load_dashboard_snapshot(_write_snapshot(tmp_path / "delivery.json", snapshot), now=NOW)

    by_id = {row["id"]: row for row in view["today"]["signals"]}
    assert by_id["stk-win"]["tg_state"] == "sent"
    assert by_id["stk-win"]["result_state"] == "failed"
    assert by_id["idx-open"]["result_state"] == "unconfirmed"
    assert by_id["blocked-1"]["block_reason"] == "quality gate"
    # Delivery labels are not inferred from missing classifications in this layer.
    assert view["filters"]["failed"] == []
    assert view["filters"]["unconfirmed"] == []


def test_fresh_and_stale_file_views_match_the_same_snapshot_aggregation(tmp_path):
    snapshot = _snapshot()
    path = _write_snapshot(tmp_path / "snapshot.json", snapshot)
    fresh_direct = build_dashboard_view(snapshot, now=NOW, stale_after_minutes=15)
    fresh_file = load_dashboard_snapshot(path, now=NOW, stale_after_minutes=15)
    stale_now = NOW + timedelta(minutes=15, seconds=1)
    stale_direct = build_dashboard_view(snapshot, now=stale_now, stale_after_minutes=15)
    stale_file = load_dashboard_snapshot(path, now=stale_now, stale_after_minutes=15)

    assert fresh_file == fresh_direct
    assert fresh_file["status"] == "ok"
    assert stale_file == stale_direct
    assert stale_file["status"] == "stale"
    assert stale_file["snapshot_id"] == fresh_file["snapshot_id"]


def test_missing_file_and_equivalent_invalid_view_are_both_unavailable(tmp_path):
    missing = load_dashboard_snapshot(tmp_path / "missing.json", now=NOW)
    invalid = build_dashboard_view({}, now=NOW)

    assert missing["status"] == "unavailable"
    assert invalid["status"] == "unavailable"
    assert missing["net_pnl"] is None
    assert invalid["net_pnl"] is None
