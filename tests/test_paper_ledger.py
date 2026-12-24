"""Read-only modeled ledger, explicit gaps and cohort reconciliation."""
import json
from copy import deepcopy
from pathlib import Path

import pytest

from raking.master_option_study import trade
from raking.paper_ledger import PUBLIC_PAPER_LEDGER_FIELDS, build_paper_ledger, reconcile_totals
from raking.paper_signal import project_paper_signals


def option(**updates):
    row = {"id": "2026-12-23|NIFTY|09:35", "index": "NIFTY", "group": "INDEX",
           "day": "2026-12-23", "signal_time": "09:35", "side": "CE", "result": "TP",
           "exit_time": "10:00", "expiry": "2026-12-31", "opt_entry": 100,
           "opt_exit": 120, "opt_sl": 90, "lot_size": 65, "grade": "A", "score": 82,
           "alt_result": "SL", "h2_opt_exit": 1, "itm_premium": 999, "opt_key": "private"}
    row.update(updates)
    return row


def one(row):
    return next(iter(build_paper_ledger({row["id"]: row}).values()))


def test_option_model_exact_c3_and_public_allowlist():
    row = option()
    out = one(row)
    expected, _ = trade(row, .005)
    assert out.keys() == PUBLIC_PAPER_LEDGER_FIELDS
    assert out["status"] == "CLOSED" and out["cohort"] == "unblocked-recorded"
    assert out["quantity"] == 65 and out["entry"] == 100 and out["exit"] == 120
    assert out["net_pnl"] == pytest.approx(expected["net"])
    assert out["net_pnl"] == pytest.approx(out["gross_pnl"] - out["fees"] - out["slippage"])
    assert out["net_r"] == pytest.approx(expected["net_r"])
    assert out["time_in_trade_minutes"] == 25
    assert out["exit_day"] == row["day"] and out["entry_day"] == row["day"]
    assert out["mfe"] is None and out["mae"] is None
    assert out["strategy_id"] is None and out["missing_reason"] is None
    assert out["cost_coverage"] == "FULL" and "private" not in json.dumps(out)


@pytest.mark.parametrize("updates,reason", [
    ({"result": "OPEN", "exit_time": None, "opt_exit": None}, "not_closed"),
    ({"exit_time": "09:34"}, "invalid_exit_time"),
    ({"exit_time": "9:40"}, "invalid_exit_time"),
    ({"exit_date": "2026-12-24"}, "cross_session_exit"),
    ({"exit_day": "2026-12-24"}, "cross_session_exit"),
    ({"lot_size": 60}, "lot_mismatch"),
    ({"opt_exit": None}, "missing_or_invalid_premium_lot"),
    ({"opt_sl": 100}, "missing_or_invalid_option_risk"),
    ({"group": None}, "unknown_option_group"),
])
def test_missing_or_invalid_never_fabricates_net(updates, reason):
    row = one(option(**updates))
    assert row["net_pnl"] is None and row["net_r"] is None
    assert row["missing_reason"] == reason
    assert row["cost_coverage"] != "FULL"


def test_swing_quantity_and_cost_model_are_distinct():
    pending = {"sym": "ABC", "signal": "2026-12-22", "limit": 100, "sl": 90}
    closed = {"sym": "XYZ", "signal": "2026-12-21", "entry_date": "2026-12-22",
              "exit_date": "2026-12-23", "entry": 100, "exit": 110, "sl": 90}
    swing = {"pending": [pending], "open": [], "closed": [closed]}
    rows = build_paper_ledger({}, swing)
    assert rows.keys() == project_paper_signals({}, swing).keys()
    p, c = rows["2026-12-22|ABC"], rows["2026-12-21|XYZ"]
    assert p["status"] == "PENDING" and p["quantity"] is None and p["entry"] is None
    assert c["quantity"] == 10 and c["gross_pnl"] == 100
    assert c["net_pnl"] is None and c["fees"] is None and c["slippage"] is None
    assert c["time_in_trade_minutes"] is None and c["signal_time"] is None
    assert c["missing_reason"] == "equity_cost_model_unavailable"


def test_actual_records_reconcile_without_pooling():
    options = json.loads(Path("data/signals.json").read_text())
    swing = json.loads(Path("data/pullback_signals.json").read_text())
    old_options, old_swing = deepcopy(options), deepcopy(swing)
    ledger = build_paper_ledger(options, swing)
    assert ledger.keys() == project_paper_signals(options, swing).keys()
    assert len(ledger) == len(options) + sum(len(swing[k]) for k in ("pending", "open", "closed"))
    assert all(row.keys() == PUBLIC_PAPER_LEDGER_FIELDS for row in ledger.values())
    assert options == old_options and swing == old_swing
    totals = reconcile_totals(ledger)
    assert sum(r["records"] for r in totals) == len(ledger)
    assert sum(r["closed"] for r in totals) == sum(r["status"] == "CLOSED" for r in ledger.values())
    assert len({(r["group"], r["cohort"], r["model"]) for r in totals}) == len(totals)
    for total in totals:
        matching = [r for r in ledger.values() if (r["group"], r["cohort"], r["model"]) ==
                    (total["group"], total["cohort"], total["model"]) and r["net_pnl"] is not None]
        assert total["priced_closed"] == len(matching)
        if matching:
            assert total["known_net_pnl"] == pytest.approx(sum(r["net_pnl"] for r in matching))
        if total["missing_closed"]:
            assert total["net_pnl"] is None
