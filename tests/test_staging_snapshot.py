"""Strict public staging contract, independent of the live snapshot."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json

import pytest

from raking.paper_ledger import build_paper_ledger, reconcile_totals
from raking.snapshot import build_snapshot
from raking.staging_snapshot import (
    StagingSnapshotError, build_staging_snapshot, build_from_files,
    canonical_staging_json, read_staging_snapshot, source_freshness,
    validate_staging_snapshot, write_staging_snapshot,
)

NOW = datetime(2026, 12, 23, 5, 30, tzinfo=timezone.utc)


def options():
    base = {"index": "NIFTY", "group": "INDEX", "side": "CE", "day": "2026-12-23",
            "signal_time": "09:35", "exit_time": "10:00", "result": "TP", "expiry": "2026-12-31",
            "opt_entry": 100, "opt_exit": 120, "opt_sl": 90, "lot_size": 65,
            "grade": "A", "score": 82, "opt_key": "never-publish-this"}
    return {
        "a": {**base, "id": "a"},
        "b": {**base, "id": "b", "blocked": True, "block_reason": "recorded gate"},
        "c": {**base, "id": "c", "opt_exit": None},
    }


def swing():
    return {"pending": [{"sym": "ABC", "signal": "2026-12-23", "limit": 100}],
            "open": [], "closed": [{"sym": "XYZ", "signal": "2026-12-21", "entry_date": "2026-12-22",
                                   "entry": 100, "exit": 110, "exit_date": "2026-12-23"}]}


def built():
    return build_staging_snapshot(options(), swing(), generated_at=NOW)


def rehash(data, *, source=True):
    if source:
        payload = {"signals": data["signals"], "ledger": data["ledger"]}
        data["source_id"] = hashlib.sha256(canonical_staging_json(payload).encode()).hexdigest()
    data["content_sha256"] = hashlib.sha256(canonical_staging_json(
        {key: value for key, value in data.items() if key != "content_sha256"}).encode()).hexdigest()


def test_snapshot_exact_ledger_reconciliation_no_cross_cohort_or_partial_claim():
    source = options()
    swing_rows = swing()
    prior = deepcopy((source, swing_rows))
    data = build_staging_snapshot(source, swing_rows, generated_at=NOW)
    validate_staging_snapshot(data)
    assert data["ledger"] == build_paper_ledger(source, swing_rows)
    assert data["reconciliation"] == reconcile_totals(data["ledger"])
    assert data["counts"] == {"signals": 5, "closed": 4, "open": 0, "pending": 1, "unknown": 0, "with_net": 2}
    groups = {(r["group"], r["cohort"]): r for r in data["reconciliation"]}
    unblocked = groups[("INDEX", "unblocked-recorded")]
    assert unblocked["priced_closed"] == 1 and unblocked["missing_closed"] == 1
    assert unblocked["known_net_pnl"] is not None and unblocked["net_pnl"] is None
    assert groups[("INDEX", "blocked-counterfactual")]["priced_closed"] == 1
    assert groups[("SWING", "unblocked-recorded")]["net_pnl"] is None
    assert data["source_observed_at"] is None and data["source_freshness_at_build"] == "unknown"
    assert "never-publish-this" not in canonical_staging_json(data)
    assert (source, swing_rows) == prior


def test_generation_changes_checksum_but_not_public_source_identity():
    a = built()
    b = build_staging_snapshot(options(), swing(), generated_at=NOW + timedelta(minutes=1))
    assert a["source_id"] == b["source_id"]
    assert a["content_sha256"] != b["content_sha256"]
    a["generated_at"] = b["generated_at"]
    with pytest.raises(StagingSnapshotError, match="checksum mismatch"):
        validate_staging_snapshot(a)


@pytest.mark.parametrize("mutator", [
    lambda d: d["signals"]["a"].update({"secret": "invalid"}),
    lambda d: d["signals"]["a"].update({"reasons": ["owner@example.test"]}),
    lambda d: d["signals"]["a"].update({"side": "SELL"}),
    lambda d: d["signals"]["a"].update({"cost_estimate": 0}),
    lambda d: d["ledger"]["a"].update({"net_pnl": 1000000}),
    lambda d: d["ledger"]["a"].update({"strategy_id": "fabricated"}),
    lambda d: d["ledger"]["a"].update({"symbol": "XXX"}),
    lambda d: d["ledger"]["a"].update({"quantity": 1}),
    lambda d: d["ledger"]["a"].update({"gross_pnl": 0}),
    lambda d: d["ledger"]["a"].update({"missing_reason": "invented_code"}),
    lambda d: d["ledger"].pop("a"),
    lambda d: d["counts"].update({"with_net": 0}),
    lambda d: d["reconciliation"][0].update({"net_pnl": 0}),
    lambda d: d["health"]["sources"]["NIFTY"].update({"secret": "invalid"}),
])
def test_unknown_or_corrupt_data_fails_even_when_hash_recomputed(mutator):
    data = built()
    mutator(data)
    rehash(data)
    with pytest.raises(StagingSnapshotError):
        validate_staging_snapshot(data)


def test_health_projection_is_scalar_allowlist_and_source_time_independent():
    raw = {
        "cycle_finished_at": NOW.isoformat(), "last_scan_at": NOW.isoformat(),
        "market_closed": False, "components": {"scan": "ok", "untrusted": "raw"},
        "sources": {"NIFTY": {"status": "ok", "last_recorded_check": NOW.isoformat(),
                              "private": "not in snapshot"}},
        "credentials": "never included",
    }
    data = build_staging_snapshot({}, generated_at=NOW, health=raw)
    assert data["health"]["sources"]["NIFTY"]["status"] == "ok"
    assert data["health"]["components"]["snapshot"] == "unavailable"
    assert data["source_freshness_at_build"] == "unknown"
    assert "credentials" not in canonical_staging_json(data)
    assert "private" not in canonical_staging_json(data)
    raw["cycle_finished_at"] = (NOW + timedelta(seconds=1)).isoformat()
    with pytest.raises(StagingSnapshotError, match="future health timestamp"):
        build_staging_snapshot({}, generated_at=NOW, health=raw)


def test_source_freshness_uses_only_observation_and_current_check_time():
    data = build_staging_snapshot({}, generated_at=NOW, source_observed_at=NOW)
    assert data["source_freshness_at_build"] == "current"
    assert source_freshness(data["source_observed_at"], now=NOW + timedelta(minutes=16)) == "stale"
    assert source_freshness(data["source_observed_at"], now=NOW, force_stale=True) == "stale"
    assert source_freshness(None, now=NOW) == "unknown"
    with pytest.raises(StagingSnapshotError, match="future"):
        build_staging_snapshot({}, generated_at=NOW, source_observed_at=NOW + timedelta(seconds=1))


def test_legacy_source_time_requires_exact_projection(tmp_path):
    opts = options()
    source = tmp_path / "options.json"
    source.write_text(json.dumps(opts))
    old = tmp_path / "legacy.json"
    old.write_text(json.dumps(build_snapshot(opts, rules_version="v1", generated_at=NOW.isoformat(), sequence=1)))
    matched = build_from_files(source, generated_at=NOW, legacy_snapshot_path=old)
    assert matched["source_observed_at"] == NOW.isoformat()
    assert matched["source_time_basis"] == "matched_legacy_snapshot"
    opts["a"]["grade"] = "D"
    source.write_text(json.dumps(opts))
    mismatch = build_from_files(source, generated_at=NOW, legacy_snapshot_path=old)
    assert mismatch["source_observed_at"] is None
    assert mismatch["source_time_basis"] == "unavailable"
    assert mismatch["source_freshness_at_build"] == "unknown"
    with pytest.raises(StagingSnapshotError):
        build_from_files(source, generated_at=NOW, source_observed_at=NOW, legacy_snapshot_path=old)


def test_explicit_staging_file_writer_reader_and_duplicate_json(tmp_path):
    destination = tmp_path / "docs" / "next" / "staging_snapshot.json"
    data = built()
    write_staging_snapshot(destination, data)
    assert read_staging_snapshot(destination) == data
    with pytest.raises(StagingSnapshotError, match="destination"):
        write_staging_snapshot(tmp_path / "snapshot.json", data)
    before = destination.read_bytes()
    with pytest.raises(StagingSnapshotError):
        write_staging_snapshot(destination, {"bad": "snapshot"})
    assert destination.read_bytes() == before
    destination.write_text('{"schema_version":1,"schema_version":1}')
    with pytest.raises(StagingSnapshotError):
        read_staging_snapshot(destination)


def test_staging_display_fallback_is_always_stale_and_cannot_use_future_stage(tmp_path):
    from raking.staging_snapshot import read_staging_for_display
    primary = tmp_path / "primary" / "staging_snapshot.json"
    backup = tmp_path / "backup" / "staging_snapshot.json"
    data = build_staging_snapshot({}, generated_at=NOW, source_observed_at=NOW)
    write_staging_snapshot(backup, data)
    primary.parent.mkdir()
    primary.write_text("{broken")
    unavailable = read_staging_for_display(primary, now=NOW)
    assert unavailable["snapshot"] is None and unavailable["status"] == "unavailable"
    fallback = read_staging_for_display(primary, now=NOW, previous_good=backup)
    assert fallback["snapshot"] == data and fallback["status"] == "stale" and fallback["fallback_used"]
    assert primary.read_text() == "{broken"
    assert read_staging_for_display(primary, now=NOW - timedelta(seconds=1), previous_good=backup)["snapshot"] is None


def test_coherent_forged_gross_and_net_cannot_pass_recomputed_rollup():
    data = built()
    data["ledger"]["a"]["gross_pnl"] += 100
    data["ledger"]["a"]["net_pnl"] += 100
    data["reconciliation"] = reconcile_totals(data["ledger"])
    rehash(data)
    with pytest.raises(StagingSnapshotError, match="reconciliation"):
        validate_staging_snapshot(data)


def test_matched_legacy_only_supplies_historical_health_when_new_file_absent(tmp_path):
    opts = options()
    source = tmp_path / "options.json"
    source.write_text(json.dumps(opts))
    old = tmp_path / "v1.json"
    old.write_text(json.dumps(build_snapshot(
        opts, rules_version="v1", generated_at=NOW.isoformat(), sequence=1,
        health={"NIFTY": "ok"}, feeds={"NIFTY": NOW.isoformat()},
    )))
    matched = build_from_files(source, generated_at=NOW + timedelta(minutes=20),
                               legacy_snapshot_path=old)
    assert matched["source_freshness_at_build"] == "stale"
    assert matched["health"]["sources"]["NIFTY"]["status"] == "ok"
    assert matched["health"]["sources"]["NIFTY"]["last_recorded_check"] == NOW.isoformat()
    assert matched["health"]["components"]["scan"] == "unavailable"
    assert matched["health"]["market_closed"] is None
    source.write_text(json.dumps({}))
    mismatch = build_from_files(source, generated_at=NOW, legacy_snapshot_path=old)
    assert mismatch["health"]["sources"]["NIFTY"]["status"] == "unavailable"


def test_one_closed_legacy_feed_is_not_global_market_closure(tmp_path):
    opts = options()
    source = tmp_path / "options.json"
    source.write_text(json.dumps(opts))
    old = tmp_path / "v1.json"
    old.write_text(json.dumps(build_snapshot(
        opts, rules_version="v1", generated_at=NOW.isoformat(), sequence=1,
        health={"NIFTY": "market_closed"}, feeds={"NIFTY": NOW.isoformat()},
    )))
    matched = build_from_files(source, generated_at=NOW, legacy_snapshot_path=old)
    assert matched["health"]["market_closed"] is None
    assert matched["health"]["sources"]["NIFTY"]["status"] == "market_closed"
