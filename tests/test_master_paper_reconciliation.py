"""Reconcile current committed paper sources across ledger, cards and daily risk."""
from pathlib import Path
import json
import math

from raking.paper_ledger import build_paper_ledger, reconcile_totals
from raking.paper_risk import daily_risk
from raking.paper_scorecards import build_scorecards


def test_committed_ledger_scorecards_and_daily_reconcile():
    options = json.loads(Path("data/signals.json").read_text(encoding="utf-8"))
    swing = json.loads(Path("data/pullback_signals.json").read_text(encoding="utf-8"))
    ledger = build_paper_ledger(options, swing)
    totals = reconcile_totals(ledger)
    cards = build_scorecards(ledger)
    assert sum(r["records"] for r in totals) == len(ledger)
    assert sum(r["records"] for r in cards) == len(ledger)
    by_key = {(r["group"], r["cohort"], r["model"]): r for r in totals}
    for card in cards:
        total = by_key[(card["group"], card["cohort"], card["model"])]
        assert card["closed"] == total["closed"] and card["priced_closed"] == total["priced_closed"]
        if card["net_pnl"] is not None:
            assert math.isclose(card["net_pnl"], total["net_pnl"], abs_tol=1e-7)
    # Use the latest actual recorded exit date, not wall time.
    dates = [r["exit_day"] for r in ledger.values() if r["exit_day"]]
    if dates:
        date = max(dates)
        risk = daily_risk(ledger, date, equity_available=True)
        for risk_row in risk["cohorts"]:
            if risk_row["cohort"] not in ("options-unblocked", "options-blocked"):
                continue
            cohort = "unblocked-recorded" if risk_row["cohort"].endswith("unblocked") else "blocked-counterfactual"
            matching = [r for r in ledger.values() if r["group"] in ("INDEX", "STOCK")
                        and r["cohort"] == cohort and r["status"] == "CLOSED" and r["exit_day"] == date]
            assert risk_row["closed_on_day"] == len(matching)
            if risk_row["modeled_daily_net"] is not None:
                assert all(r["net_pnl"] is not None for r in matching)
                assert math.isclose(risk_row["modeled_daily_net"], math.fsum(r["net_pnl"] for r in matching), abs_tol=1e-7)
