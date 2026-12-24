from datetime import datetime, timezone
from pathlib import Path

from raking.phase2_lab import build_lab
from raking.staging_snapshot import build_staging_snapshot

NOW = datetime(2026, 12, 24, 14, tzinfo=timezone.utc)


def _row(i, day, **kwargs):
    r = {"id": f"r{i}", "index": "NIFTY", "group": "INDEX", "day": day,
         "signal_time": "09:35", "exit_time": "10:00", "side": "CE", "result": "TP",
         "expiry": "2026-12-31", "opt_entry": 100, "opt_exit": 120, "opt_sl": 90,
         "lot_size": 65, "score": 75, "grade": "A", "strategy_id": "recorded"}
    r.update(kwargs)
    return r


def _build(rows, swing=None):
    return build_staging_snapshot({r["id"]: r for r in rows}, swing, generated_at=NOW)


def test_replays_exact_recorded_premium_pair_costs_and_slippage(tmp_path):
    s = _build([_row(1, "2026-12-23")])
    out = build_lab(s, tmp_path, now=NOW)
    replay = out["record_replay"]
    assert len(replay) == 3 and [x["slippage_per_side_pct"] for x in replay] == [0, 0.5, 1]
    assert replay[0]["net_inr"] > replay[1]["net_inr"] > replay[2]["net_inr"]
    assert replay[1]["net_inr"] == s["ledger"]["r1"]["net_pnl"]
    assert out["day_replay"][1]["sample_status"] == "insufficient_data"
    assert out["day_replay"][1]["net_inr"] == replay[1]["net_inr"]
    assert out["day_replay"][1]["ci_low"] is None
    assert out["research_only"] is True


def test_sensitivity_fixed_boundaries_and_unknown_feature_coverage(tmp_path):
    rows = [_row(i, "2026-12-09" if i % 2 else "2026-12-10") for i in range(24)]
    rows += [_row(100, "2026-12-11", score=None), _row(101, "2026-11-15")]
    out = build_lab(_build(rows), tmp_path, now=NOW)
    cases = [r for r in out["sensitivity"] if r["filter"] == "all" and r["score_cutoff"] == 75
             and r["slippage_per_side_pct"] == 0.5]
    train, heldout = (next(r for r in cases if r["split"] == split) for split in ("train", "heldout"))
    assert train["n"] == 24 and train["ci_low"] is not None and train["net_inr"] is not None
    assert heldout["n"] == 0 and heldout["unknown_filter_evidence"] == 1
    assert heldout["ci_low"] is heldout["net_inr"] is None
    assert {r["split"] for r in out["sensitivity"]} == {"train", "heldout"}
    assert any(r["split"] == "outside_fixed_window" for r in out["day_replay"])


def test_missing_premium_blocked_and_swing_not_invented(tmp_path):
    s = _build([_row(0, "2026-12-22", opt_exit=None, blocked=True),
                _row(1, "2026-12-23")],
               {"pending": [{"sym": "ABC", "signal": "2026-12-23", "limit": 100}], "open": [],
                "closed": [{"sym": "XYZ", "signal": "2026-12-21", "entry_date": "2026-12-22",
                            "entry": 100, "exit": 110, "exit_date": "2026-12-23"}]})
    out = build_lab(s, tmp_path, now=NOW)
    missing = [r for r in out["record_replay"] if r["cohort"] == "blocked-counterfactual" or r["group"] == "SWING"]
    assert missing and all(r["net_inr"] is None and r["missing_reason"] for r in missing)
    assert any(r["group"] == "INDEX" and r["cohort"] == "unblocked-recorded" and r["net_inr"] is not None
               for r in out["record_replay"])
    assert out["swing_archive_status"] == "unavailable"


def test_archived_swing_has_coverage_but_no_verified_net(tmp_path):
    source = Path(__file__).resolve().parents[1]
    out = build_lab(_build([]), source, now=NOW)
    assert out["swing_archive_status"] == "coverage_only"
    assert len(out["swing_archive"]) == 24
    assert all(r["net_inr"] is r["ci_low"] is None and r["promotion"] == "never" for r in out["swing_archive"])


def test_future_signal_not_replayed(tmp_path):
    s = _build([_row(1, "2026-12-25")])
    out = build_lab(s, tmp_path, now=NOW)
    assert out["future_record_count"] == 1 and not out["record_replay"]
