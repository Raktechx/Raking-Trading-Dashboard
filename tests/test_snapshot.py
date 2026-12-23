import copy

import pytest

from raking.snapshot import SnapshotError, build_snapshot, canonical_json, validate_snapshot

STAMP = "2026-12-23T04:30:00+00:00"


def sample():
    return {
        "s1": {"id": "s1", "day": "2026-12-23", "index": "NIFTY", "group": "INDEX", "side": "CE", "signal_time": "10:00",
               "entry": 100.0, "tp": 120.0, "sl": 90.0, "result": "OPEN", "r": None,
               "pnl_net": None, "grade": "A", "score": 85, "rules_version": "rv1",
               "opt_key": "PRIVATE|KEY", "chat_id": "private"},
        "s2": {"id": "s2", "day": "2026-12-23", "index": "RELIANCE", "group": "STOCK", "side": "PE", "signal_time": "10:05",
               "entry": 200.0, "tp": 180.0, "sl": 210.0, "exit": 180.0, "exit_time": "10:30",
               "result": "TP", "r": 2.0, "pnl_net": 125.0, "block_reason": None},
    }


def test_public_allowlist_drops_private_source_fields_and_splits_trades():
    result = build_snapshot(sample(), rules_version="rv1", generated_at=STAMP, sequence=4,
                            health={"NIFTY": "ok"}, feeds={"NIFTY": STAMP})
    assert "opt_key" not in result["signals"]["s1"]
    assert "chat_id" not in result["signals"]["s1"]
    assert list(result["trades"]) == ["s2"]
    assert result["counts"] == {"signals": 2, "trades": 1, "open": 1, "blocked": 0}
    validate_snapshot(result)


def test_content_hash_excludes_generated_at_and_identity_uses_sequence():
    a = build_snapshot({}, rules_version="rv1", generated_at=STAMP, sequence=4)
    b = build_snapshot({}, rules_version="rv1", generated_at="2026-12-23T04:31:00+00:00", sequence=4)
    c = build_snapshot({}, rules_version="rv1", generated_at=STAMP, sequence=5)
    assert a["content_sha256"] == b["content_sha256"]
    assert a["snapshot_id"] == b["snapshot_id"]
    assert a["snapshot_id"] != c["snapshot_id"]


def test_canonical_json_sorts_objects_and_normalises_negative_zero():
    assert canonical_json({"b": -0.0, "a": 1}) == '{"a":1,"b":0}'


def test_rejects_naive_timestamp_and_bad_sequence():
    with pytest.raises(SnapshotError):
        build_snapshot({}, rules_version="rv1", generated_at="2026-12-23T04:30:00", sequence=0)
    with pytest.raises(SnapshotError):
        build_snapshot({}, rules_version="rv1", generated_at=STAMP, sequence=True)


def test_rejects_key_id_mismatch_and_non_finite_number():
    with pytest.raises(SnapshotError):
        build_snapshot({"wrong": {"id": "right"}}, rules_version="rv1", generated_at=STAMP, sequence=0)
    bad = {"s": {"id": "s", "entry": float("nan")}}
    with pytest.raises(SnapshotError):
        build_snapshot(bad, rules_version="rv1", generated_at=STAMP, sequence=0)


def test_rejects_secret_like_free_text_and_invalid_health_status():
    bad = {"s": {"id": "s", "block_reason": "access_token leaked"}}
    with pytest.raises(SnapshotError):
        build_snapshot(bad, rules_version="rv1", generated_at=STAMP, sequence=0)
    with pytest.raises(SnapshotError):
        build_snapshot({}, rules_version="rv1", generated_at=STAMP, sequence=0, health={"NIFTY": "green"})


def test_validation_rejects_unknown_keys_and_hash_tampering():
    good = build_snapshot({}, rules_version="rv1", generated_at=STAMP, sequence=0)
    extra = copy.deepcopy(good)
    extra["private"] = "no"
    with pytest.raises(SnapshotError):
        validate_snapshot(extra)
    tampered = copy.deepcopy(good)
    tampered["counts"]["signals"] = 99
    with pytest.raises(SnapshotError):
        validate_snapshot(tampered)



def test_day_is_required_and_validated():
    bad_missing = {"s": {"id": "s"}}
    with pytest.raises(SnapshotError):
        build_snapshot(bad_missing, rules_version="rv1", generated_at=STAMP, sequence=0)
    bad_date = {"s": {"id": "s", "day": "2026-02-30"}}
    with pytest.raises(SnapshotError):
        build_snapshot(bad_date, rules_version="rv1", generated_at=STAMP, sequence=0)


@pytest.mark.parametrize("bad_id", ["chat_id=12345@x", "access_token=abc"])
def test_rejects_secret_like_signal_ids(bad_id):
    with pytest.raises(SnapshotError):
        build_snapshot({bad_id: {"id": bad_id, "day": "2026-12-23"}},
                       rules_version="rv1", generated_at=STAMP, sequence=0)


def test_rejects_secret_like_rules_version_and_empty_block_reason_not_counted():
    with pytest.raises(SnapshotError):
        build_snapshot({}, rules_version="chat_id=12345@x", generated_at=STAMP, sequence=0)
    result = build_snapshot(
        {"s": {"id": "s", "day": "2026-12-23", "block_reason": ""}},
        rules_version="rv1", generated_at=STAMP, sequence=0,
    )
    assert result["counts"]["blocked"] == 0
    validate_snapshot(result)


def test_v11_projects_swing_and_blocked_rows_through_explicit_allowlists():
    saved = {
        "blocked-1": {
            "id": "blocked-1", "day": "2026-12-23", "index": "RELIANCE", "group": "STOCK",
            "grade": "B", "score": 72, "block_reason": "quality gate", "signal_time": "10:05",
            "alt_result": "TP", "alt_r": 1.5, "blocked": True,
            "future": "must not leak", "opt_key": "PRIVATE",
        }
    }
    swing = {
        "pending": [{"sym": "ABC", "signal": "2026-12-22", "rsi2": 1.2, "limit": 100,
                     "sl": 90, "tp": 120}],
        "open": [{"sym": "XYZ", "signal": "2026-12-21", "rsi2": 2.5, "entry": 100,
                  "sl": 90, "tp": 120, "qty": 10}],
        "closed": [{"sym": "DEF", "signal": "2026-12-20", "rsi2": 1.0, "entry": 100,
                    "sl": 90, "tp": 120, "exit": 110, "exit_date": "2026-12-22",
                    "why": "TARGET", "ret": 0.1, "qty": 10}],
    }
    result = build_snapshot(saved, rules_version="rv1", generated_at=STAMP, sequence=1,
                            swing_state=swing)
    assert result["swing"]["available"] is True
    assert result["swing"]["records"]["2026-12-22|ABC"]["strength"] == "Strong"
    assert result["swing"]["records"]["2026-12-22|ABC"]["status"] == "pending"
    assert result["swing"]["records"]["2026-12-21|XYZ"]["strength"] == "Weak"
    closed = result["swing"]["records"]["2026-12-20|DEF"]
    assert closed["result"] == "TP"
    assert closed["net_return_pct"] == 10.0
    assert closed["net_pnl"] == 100.0
    blocked = result["blocked_signals"]["blocked-1"]
    assert set(blocked) == {
        "id", "index", "symbol", "group", "grade", "score", "block_reason",
        "alt_result", "alt_r", "signal_time",
    }
    assert "future" not in blocked and "opt_key" not in blocked
    validate_snapshot(result)


def test_v11_missing_swing_source_is_explicitly_unavailable():
    result = build_snapshot({}, rules_version="rv1", generated_at=STAMP, sequence=1)
    assert result["swing"] == {"available": False, "records": {}}
    validate_snapshot(result)


def test_v11_rejects_swing_outside_approved_rsi_cohorts():
    with pytest.raises(SnapshotError, match="approved Strong/Weak"):
        build_snapshot({}, rules_version="rv1", generated_at=STAMP, sequence=1,
                       swing_state={"pending": [{"sym": "ABC", "signal": "2026-12-22", "rsi2": 5.1}],
                                    "open": [], "closed": []})


def test_v11_validation_rejects_unknown_swing_and_blocked_fields():
    result = build_snapshot({}, rules_version="rv1", generated_at=STAMP, sequence=1)
    bad_swing = copy.deepcopy(result)
    bad_swing["swing"]["records"]["x"] = {"private": "no"}
    with pytest.raises(SnapshotError):
        validate_snapshot(bad_swing)
    bad_blocked = copy.deepcopy(result)
    bad_blocked["blocked_signals"]["x"] = {"id": "x", "private": "no"}
    with pytest.raises(SnapshotError):
        validate_snapshot(bad_blocked)


def test_v11_reader_accepts_previous_committed_v10_snapshot_during_rollout():
    import hashlib

    legacy = build_snapshot({}, rules_version="rv1", generated_at=STAMP, sequence=1)
    legacy.pop("contract_version")
    legacy.pop("swing")
    legacy.pop("blocked_signals")
    hash_payload = {key: value for key, value in legacy.items()
                    if key not in {"generated_at", "content_sha256"}}
    legacy["content_sha256"] = hashlib.sha256(canonical_json(hash_payload).encode("utf-8")).hexdigest()
    validate_snapshot(legacy)


def test_v11_preserves_pre_19_december_swing_rule_classification():
    result = build_snapshot(
        {}, rules_version="rv1", generated_at=STAMP, sequence=1,
        swing_state={
            "pending": [{"sym": "OLD", "signal": "2026-12-18", "rsi2": 2.5,
                         "limit": 100, "sl": 90, "tp": 120}],
            "open": [], "closed": [],
        },
    )
    assert result["swing"]["records"]["2026-12-18|OLD"]["strength"] == "Strong"
