"""Pure paper risk display, with no dependence on trading decisions."""
from copy import deepcopy

from raking.paper_risk import daily_risk

DAY = "2026-12-24"


def row(**changes):
    data = {"group": "INDEX", "cohort": "unblocked-recorded", "status": "CLOSED",
            "day": DAY, "entry_day": DAY, "entry": 25, "exit_day": DAY, "model": "option-paper-0.5pct-per-side",
            "cost_coverage": "FULL", "net_basis": "modeled_same_session_option_premium",
            "net_pnl": -100.0, "fees": 10.0, "slippage": 5.0} | changes
    if "gross_pnl" not in data:
        values = [data.get(k) for k in ("net_pnl", "fees", "slippage")]
        data["gross_pnl"] = sum(values) if all(type(v) in (int, float) for v in values) else None
    return data


def by_cohort(result):
    return {r["cohort"]: r for r in result["cohorts"]}


def test_unblocked_blocked_and_equity_not_combined():
    ledger = {
        "a": row(net_pnl=-100),
        "b": row(net_pnl=20),
        "c": row(group="STOCK", cohort="blocked-counterfactual", net_pnl=500),
        "d": row(group="SWING", model="equity-unverified-costs", net_pnl=None, fees=None),
        "e": row(group="INDEX", cohort="unknown", net_pnl=1000),
    }
    before = deepcopy(ledger)
    result = daily_risk(ledger, DAY, equity_available=True)
    assert ledger == before
    assert result["informational_only"]
    values = by_cohort(result)
    assert values["options-unblocked"]["modeled_daily_net"] == -80
    assert values["options-unblocked"]["modeled_daily_loss"] == 80
    assert values["options-unblocked"]["records_on_day"] == 2
    assert values["options-unblocked"]["modeled_entries_on_day"] == 2
    assert values["options-blocked"]["modeled_daily_net"] == 500
    assert values["options-blocked"]["modeled_daily_loss"] == 0
    assert values["equity-unblocked"]["modeled_daily_loss"] is None
    assert values["equity-unblocked"]["closed_missing_net"] == 1
    assert values["unknown"]["modeled_daily_net"] is None


def test_realization_uses_exit_day_not_signal_day():
    values = by_cohort(daily_risk({
        "a": row(day="2026-12-23", exit_day=DAY),
        "b": row(day=DAY, exit_day="2026-12-25"),
        "c": row(status="OPEN", exit_day=None),
    }, DAY))
    r = values["options-unblocked"]
    assert r["records_on_day"] == 2
    assert r["closed_on_day"] == 1
    assert r["modeled_daily_net"] == -100


def test_known_empty_vs_unavailable_market_date_or_source():
    assert by_cohort(daily_risk({}, DAY))["options-unblocked"]["modeled_daily_loss"] == 0
    assert by_cohort(daily_risk({}, DAY))["equity-unblocked"]["modeled_daily_loss"] is None
    assert by_cohort(daily_risk({}, DAY, equity_available=True))["equity-unblocked"]["modeled_daily_loss"] == 0
    for ledger, day in [(None, DAY), ({}, None), ({}, "20261224"), ({"bad": 0}, DAY)]:
        assert all(r["modeled_daily_loss"] is None and r["records_on_day"] is None
                   for r in daily_risk(ledger, day)["cohorts"])


def test_partial_net_and_unknown_closed_dates_never_sum_subset():
    ledger = {"a": row(net_pnl=-100), "b": row(net_pnl=None),
              "c": row(day="2026-12-23", exit_day=None), "d": row(status="UNKNOWN", exit_day=None)}
    r = by_cohort(daily_risk(ledger, DAY))["options-unblocked"]
    assert r["closed_on_day"] == 2
    assert r["closed_with_net"] == 1
    assert r["closed_missing_net"] == 1
    assert r["closed_missing_exit_date"] == 1
    assert r["unknown_status_possible_exit"] == 1
    assert r["modeled_daily_net"] is None and r["modeled_daily_loss"] is None
    assert r["coverage"] == "partial"


def test_no_cost_or_unverified_model_is_not_monetary_evidence():
    for changes in ({"fees": None}, {"slippage": -1}, {"net_pnl": float("inf")}, {"model": "legacy"},
                    {"net_pnl": True}, {"cost_coverage": "MISSING"}, {"net_basis": None}):
        r = by_cohort(daily_risk({"a": row(**changes)}, DAY))["options-unblocked"]
        assert r["closed_missing_net"] == 1
        assert r["modeled_daily_net"] is None


def test_undated_signals_counted_separately_and_no_undated_future_close():
    r = by_cohort(daily_risk({
        "a": row(day=None, exit_day=DAY),
        "b": row(day="2026-12-25", exit_day=None),
        "c": row(day="2026-12-25", exit_day="2026-12-23"),
    }, DAY))["options-unblocked"]
    assert r["records_on_day"] == 0 and r["records_missing_date"] == 1
    assert r["closed_missing_exit_date"] == 0
    assert r["modeled_daily_net"] == -100
    assert r["coverage"] == "partial"


def test_pending_is_not_a_modeled_fill_or_uncertain_close():
    ledger = {"a": row(status="PENDING", entry_day=DAY, exit_day=None)}
    r = by_cohort(daily_risk(ledger, DAY))["options-unblocked"]
    assert r["records_on_day"] == 1
    assert r["modeled_entries_on_day"] == 0
    assert r["unknown_status_possible_exit"] == 0 and r["modeled_daily_loss"] == 0


def test_inconsistent_net_is_not_a_daily_loss():
    record = row(gross_pnl=1234)
    result = by_cohort(daily_risk({"x": record}, DAY, equity_available=True))["options-unblocked"]
    assert result["modeled_daily_net"] is None
    assert result["closed_missing_net"] == 1
