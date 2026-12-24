"""Offline regression: paper-only cohorts, honest costs and frozen split."""
from pathlib import Path

import pytest

from raking import master_option_study as study
from raking.costs import opt_charges


def record(**updates):
    return {"id": "synthetic", "day": "2026-12-10", "signal_time": "09:35", "exit_time": "10:05",
            "index": "NIFTY", "group": "INDEX", "side": "CE", "expiry": "2026-12-31",
            "result": "TP", "opt_entry": 100, "opt_exit": 120, "opt_sl": 90, "lot_size": 65,
            "score": 80, "grade": "A", **updates}


def test_costed_one_lot_and_slippage():
    base = record()
    row, reason = study.trade(base, 0.005)
    assert reason == ""
    expected = (120 * .995 - 100 * 1.005) * 65 - opt_charges(
        100 * 1.005, 120 * .995, 65, study.date.fromisoformat(base["day"]), symbol="NIFTY")
    assert row["gross"] == 1300 and row["net"] == pytest.approx(expected)
    assert row["net_r"] == pytest.approx(expected / 650)
    assert study.trade(base, 0.01)[0]["net"] < row["net"] < study.trade(base, 0)[0]["net"]


@pytest.mark.parametrize("updates,reason", [
    ({"result": "OPEN"}, "not_closed"), ({"lot_size": 10}, "lot_mismatch"),
    ({"opt_exit": None}, "missing_or_invalid_premium_lot"),
    ({"opt_sl": 100}, "missing_or_invalid_option_risk"),
    ({"side": "SELL"}, "unknown_side"),
])
def test_missing_data_not_imputed(updates, reason):
    assert study.trade(record(**updates), 0) == (None, reason)


def test_frozen_cohorts_and_missing_delivery():
    rows = study.cells([record(), record(day="2026-12-11", blocked=True)])
    assert next(r for r in rows if r["split"] == "train" and r["filter"] == "all"
                and r["group"] == "INDEX" and r["visibility"] == "unblocked-recorded"
                and r["slippage_per_side_pct"] == 0)["records"] == 1
    heldout = next(r for r in rows if r["split"] == "heldout" and r["filter"] == "all"
                   and r["group"] == "INDEX" and r["visibility"] == "blocked-counterfactual"
                   and r["slippage_per_side_pct"] == 0)
    assert heldout["priced_closed"] == 1 and heldout["delivery_unknown"] == 1
    assert heldout["ci_low"] is None and heldout["evidence"] == "descriptive-insufficient"


def test_ci_is_day_clustered_deterministic_and_drawdown_ordered():
    trades = [study.trade(record(day="2026-12-09"), 0)[0]] * 10 + [
        study.trade(record(day="2026-12-10", opt_exit=90, result="SL"), 0)[0]] * 10
    assert study.day_block_ci(trades) == study.day_block_ci(list(reversed(trades)))
    low, high = study.day_block_ci(trades)
    assert low < 0 < high
    assert study.drawdown(trades) == pytest.approx(-10 * trades[-1]["net"])
    assert study.trade(record(exit_time="09:00"), 0) == (None, "invalid_close_timestamp")
    assert study.drawdown([{**trades[0], "closed": None}]) is None


def test_real_source_deterministic(tmp_path):
    source = Path("data/signals.json")
    a, b = tmp_path / "a", tmp_path / "b"
    study.write_reports(source, a)
    study.write_reports(source, b)
    for name in ("master-options.csv", "master-options.md"):
        assert (a / name).read_bytes() == (b / name).read_bytes()
    assert "blocked-counterfactual" in (a / "master-options.md").read_text()


def test_incomplete_closed_cost_coverage_cannot_be_positive_evidence():
    records = [record(day="2026-12-09")] * 15 + [record(day="2026-12-10")] * 15
    records.append(record(opt_exit=None))
    result = study.metrics(records, 0)
    assert result["evidence"] == "incomplete-priced-coverage"
    assert result["drawdown_inr"] is None
    assert study.trade(record(), -0.01) == (None, "unsupported_slippage")


def test_weekly_holdout_disjoint_frozen_windows():
    rows = study.weekly_holdout([record(day="2026-12-10"), record(day="2026-12-11"),
                                record(day="2026-12-14"), record(day="2026-12-24", blocked=True)])
    assert sum(r["records"] for r in rows) == 3
    assert min(r["week_start"] for r in rows) == "2026-12-11"
    assert max(r["week_end"] for r in rows) == "2026-12-24"
    assert len({(r["week_start"], r["week_end"]) for r in rows}) == 3
