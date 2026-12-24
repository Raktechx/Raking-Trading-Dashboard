"""Exact arithmetic and fail-closed scorecard contracts."""
from copy import deepcopy
import json

import pytest

from raking.paper_scorecards import build_scorecards


def record(i, value=10.0, **changes):
    data = {"id": str(i), "group": "INDEX", "cohort": "unblocked-recorded",
            "status": "CLOSED", "model": "option-paper-0.5pct-per-side",
            "day": "2026-12-23", "signal_time": "09:35",
            "exit_day": "2026-12-24", "exit_time": f"10:{i:02d}",
            "net_pnl": value, "net_r": value / 10 if type(value) in (int, float) else None,
            "gross_pnl": value + 15 if type(value) in (int, float) else None, "fees": 10.0, "slippage": 5.0,
            "cost_coverage": "FULL", "net_basis": "modeled_same_session_option_premium",
            "strategy_id": None, "grade": "A", "rules_version": "v1"}
    data.update(changes)
    return data


def card(rows, **kwargs):
    result = build_scorecards(rows, **kwargs)
    assert len(result) == 1
    return result[0]


def test_complete_totals_zero_is_not_missing_and_small_sample_metrics_withheld():
    out = card([record(0, -10), record(1, 10), record(2, 0)])
    assert out["net_pnl"] == 0
    assert out["net_r"] == 0
    assert out["coverage_complete"] is True
    assert out["priced_closed"] == 3
    assert out["sample_status"] == "insufficient_data"
    assert out["win_rate_pct"] is None and out["max_drawdown"] is None


@pytest.mark.parametrize("bad", [None, float("nan"), float("inf"), True, "10"])
def test_partial_pricing_never_summed(bad):
    rows = [record(i) for i in range(19)] + [record(19, bad, net_r=None)]
    out = card(rows)
    assert out["closed"] == 20 and out["priced_closed"] == 19
    assert out["net_pnl"] is None
    assert out["profit_factor"] is None
    assert out["net_unavailable_reason"] == "incomplete_pricing"


def test_exact_metrics_and_no_arbitrary_order():
    values = [-10, -20, 30, 10, 0] + [5] * 15
    rows = [record(i, v) for i, v in enumerate(values)]
    original = deepcopy(rows)
    out = card(list(reversed(rows)))
    total = sum(values)
    assert out["net_pnl"] == total
    assert out["expectancy"] == total / 20
    assert out["expectancy_r"] == pytest.approx(total / 10 / 20)
    assert out["win_rate_pct"] == 85
    assert out["profit_factor"] == pytest.approx(115 / 30)
    assert out["max_drawdown"] == 30
    assert out["max_loss_streak"] == 2
    assert out["max_win_streak"] == 15
    assert out["equity_curve"][-1]["cumulative_net_pnl"] == total
    assert rows == original
    assert card(rows) == out
    json.dumps(out, allow_nan=False)


def test_simultaneous_mixed_signs_bucketed_for_drawdown_but_streak_unknown():
    rows = [record(0, 50, exit_time="10:01"), record(1, -30, exit_time="10:01")]
    rows.extend(record(i, -1, exit_time=f"10:{i:02d}") for i in range(2, 20))
    out = card(rows)
    assert out["equity_curve"][0]["trades"] == 2
    assert out["equity_curve"][0]["net_pnl"] == 20
    assert out["max_drawdown"] == 18
    assert out["max_win_streak"] is None and out["max_loss_streak"] is None
    assert out["streak_unavailable_reason"] == "simultaneous_mixed_outcomes"


def test_missing_timestamp_withholds_ordered_metrics_but_not_unordered_net():
    rows = [record(i) for i in range(20)]
    rows[0]["exit_time"] = None
    out = card(rows)
    assert out["net_pnl"] == 200
    assert out["win_rate_pct"] == 100
    assert out["profit_factor"] is None
    assert out["profit_factor_unavailable_reason"] == "no_losing_trades"
    assert out["equity_curve"] is None and out["max_drawdown"] is None
    assert out["timed_closed"] == 19
    assert out["ordering_unavailable_reason"] == "missing_close_timestamp"


def test_partitions_never_pool_models_or_counterfactual_or_equity():
    rows = [record(0, 10), record(1, 200, cohort="blocked-counterfactual"),
            record(2, None, group="SWING", model="equity-unverified-costs"),
            record(3, 500, cohort="unknown"), record(4, 100, group="STOCK")]
    values = build_scorecards(rows)
    assert len(values) == 5
    assert sorted(v["net_pnl"] for v in values if v["net_pnl"] is not None) == [10, 100, 200]
    assert sum(v["closed"] for v in values) == 5


def test_week_month_closed_by_exit_date_and_open_unknown_buckets():
    rows = [record(0, exit_day="2027-01-01"), record(1, exit_day=None),
            record(2, status="OPEN", net_pnl=None),
            record(3, status="UNKNOWN", net_pnl=None), record(4, status="PENDING", net_pnl=None)]
    daily = build_scorecards(rows, period="daily")
    assert {(v["period"], v["period_status"]) for v in daily} == {
        ("2027-01-01", "dated-close"), (None, "undated-close"),
        (None, "open"), (None, "pending"), (None, "unknown-status")}
    weekly = build_scorecards(rows, period="weekly")
    assert "2026-W53" in {v["period"] for v in weekly}
    monthly = build_scorecards(rows, period="monthly")
    assert "2027-01" in {v["period"] for v in monthly}
    assert card(rows)["net_pnl"] is None  # unknown status could conceal a closed trade


def test_unknown_strategy_not_invented_and_grade_no_guess():
    rows = [record(0, strategy_id=None, grade=None), record(1, strategy_id="explicit", grade="B")]
    assert {v["dimension_value"] for v in build_scorecards(rows, dimension="strategy")} == {None, "explicit"}
    assert {v["dimension_value"] for v in build_scorecards(rows, dimension="grade")} == {None, "B"}
    assert card(rows)["rules_versions"] == ["v1"]


def test_empty_and_duplicate_contract():
    assert build_scorecards({}) == []
    with pytest.raises(ValueError, match="duplicate"):
        build_scorecards([record(0), record(0)])
    assert card({"first": record(0)})["closed"] == 1



def test_numeric_net_without_full_documented_cost_basis_is_unpriced():
    out = card([record(0, 0, cost_coverage="MISSING"), record(1, 100, net_basis=None)])
    assert out["priced_closed"] == 0
    assert out["net_pnl"] is None
    assert out["net_unavailable_reason"] == "incomplete_pricing"
    # A pending order is not a fill, and does not make a closed total partial.
    valid = card([record(0, 0), record(1, status="PENDING", net_pnl=None)])
    assert valid["pending"] == 1 and valid["priced_closed"] == 1 and valid["net_pnl"] == 0


def test_net_requires_matching_gross_fees_and_slippage():
    assert card([record(0, fees=None)])["net_pnl"] is None
    assert card([record(0, gross_pnl=1000)])["net_pnl"] is None
