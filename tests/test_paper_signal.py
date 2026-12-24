"""Tests for the staging-only unified paper signal projection."""
from copy import deepcopy
from datetime import date
import json

import pytest

from raking.costs import opt_charges
from raking.paper_signal import (
    PUBLIC_PAPER_SIGNAL_FIELDS, SignalProjectionError,
    option_signal, project_paper_signals, swing_signal,
)


def option(**updates):
    record = {
        "id": "2026-12-23|NIFTY|10:00", "index": "NIFTY", "side": "CE",
        "day": "2026-12-23", "signal_time": "10:00", "group": "INDEX",
        "setup": "Breakout", "grade": "D", "score": 40,
        "entry": 25000, "sl": 24990, "tp": 25040,
        "opt_entry": 100, "opt_sl": 95, "opt_tp": 120, "lot_size": 65,
        "reasons": ["Recorded reason"], "score_notes": {"plus": ["Support"], "minus": ["Adverse"]},
        "result": "OPEN", "opt_key": "not public", "broker_token": "do not copy",
    }
    record.update(updates)
    return record


def test_option_preserves_source_fields_no_strategy_inference_or_fill_claim():
    record = option()
    original = deepcopy(record)
    projected = option_signal(record).public_payload()
    assert projected.keys() == PUBLIC_PAPER_SIGNAL_FIELDS
    assert projected["instrument_kind"] == "option"
    assert projected["side"] == "CE"
    assert projected["grade"] == "D"
    assert projected["strategy_id"] is None and projected["strategy_name"] is None
    assert projected["setup"] == "Breakout"
    assert projected["timestamp"] == "2026-12-23T10:00+05:30"
    assert projected["timestamp_precision"] == "minute"
    assert projected["entry"] == 25000 and projected["option_entry"] == 100
    assert projected["price_basis"] == "recorded_underlying_futures_levels"
    assert projected["conditions"] == [] and projected["condition_evidence_available"] is False
    assert projected["reasons"] == ["Recorded reason"]
    assert projected["supporting_notes"] == ["Support"] and projected["adverse_notes"] == ["Adverse"]
    assert projected["cost_estimate"] is None
    assert "opt_key" not in projected and "broker_token" not in projected
    assert original == record


def test_only_explicit_check_evidence_is_binary_and_preserved():
    projected = option_signal(option(checks={"Trend": True, "Volume": False, "OI": None})).public_payload()
    assert projected["condition_evidence_available"] is True
    assert projected["conditions"] == [
        {"name": "OI", "status": "unknown", "source": "checks"},
        {"name": "Trend", "status": "met", "source": "checks"},
        {"name": "Volume", "status": "failed", "source": "checks"},
    ]
    empty = option_signal(option(checks={})).public_payload()
    assert empty["condition_evidence_available"] and not empty["conditions"]
    assert option_signal(option(strategy_id="S1", strategy="Trend")).strategy_id == "S1"


def test_cost_estimate_uses_only_supplied_same_day_option_inputs():
    record = option(result="TP", opt_exit=110, exit_date="2026-12-23", index="SENSEX")
    result = option_signal(record)
    assert result.cost_estimate == pytest.approx(opt_charges(100, 110, 65, date(2026, 12, 23), symbol="SENSEX"))
    assert "default_brokerage" in result.cost_basis
    for fields, label in [
        ({"exit_date": None}, "missing_recorded_exit_date"),
        ({"exit_date": "2026-12-24"}, "cross_date_cost_model_unavailable"),
        ({"lot_size": None}, "missing_recorded_premium_or_lot"),
        ({"opt_exit": None}, "missing_recorded_premium_or_lot"),
    ]:
        unavailable = option_signal({**record, **fields})
        assert unavailable.cost_estimate is None and unavailable.cost_unavailable_reason == label


@pytest.mark.parametrize("fields", [
    {"side": "SELL"}, {"side": "LONG"}, {"action": "SELL"}, {"score": True},
    {"score": 101}, {"opt_entry": float("nan")}, {"lot_size": 0}, {"lot_size": 1.5},
    {"day": "2026-02-30"}, {"signal_time": "24:00"}, {"reasons": ["access token: x"]},
    {"checks": {"Volume": "yes"}}, {"checks": {"Trend": True}, "conditions": {"Trend": False}},
    {"index": "BTC"}, {"strategy": "owner@example.test"},
])
def test_invalid_or_nonpublic_source_fails_closed(fields):
    with pytest.raises(SignalProjectionError):
        option_signal(option(**fields))


def test_swing_is_equity_long_with_date_precision_and_no_assumed_quantity():
    candidate = {"sym": "ABC", "signal": "2026-12-23", "limit": 100, "sl": 90, "tp": 120, "rsi2": 1.5}
    projected = swing_signal(candidate, status="pending").public_payload()
    assert projected["instrument_kind"] == "equity_swing" and projected["side"] == "LONG"
    assert projected["timestamp"] == "2026-12-23" and projected["timestamp_precision"] == "date"
    assert projected["entry"] == 100 and projected["price_basis"] == "recorded_equity_limit"
    assert projected["quantity"] is None and projected["lot_size"] is None
    assert projected["recorded_status"] == "pending"
    assert projected["grade"] is None and projected["score"] is None and projected["strategy_id"] is None
    assert projected["cost_estimate"] is None


def test_batch_deterministic_allowlist_and_duplicates():
    record = option()
    candidate = {"sym": "ABC", "signal": "2026-12-23", "limit": 100, "rsi2": 1.5}
    swing = {"pending": [candidate], "open": [], "closed": []}
    projected = project_paper_signals({record["id"]: record}, swing)
    assert all(set(row) == PUBLIC_PAPER_SIGNAL_FIELDS for row in projected.values())
    assert list(projected) == sorted(projected)
    assert json.loads(json.dumps(projected, allow_nan=False)) == projected
    with pytest.raises(SignalProjectionError, match="identity"):
        project_paper_signals({"wrong": record}, swing)
    with pytest.raises(SignalProjectionError, match="duplicate"):
        project_paper_signals({}, {**swing, "open": [candidate]})


def test_option_contract_fields_are_explicit_source_evidence():
    from raking.paper_signal import option_signal
    row = {"id": "2026-12-24|NIFTY|09:40", "index": "NIFTY", "day": "2026-12-24",
           "side": "CE", "option": "NIFTY 26000 CE", "strike": 26000, "expiry": "2026-12-31"}
    payload = option_signal(row).public_payload()
    assert payload["option_contract"] == "NIFTY 26000 CE"
    assert payload["option_strike"] == 26000
    assert payload["option_expiry"] == "2026-12-31"
    assert "opt_key" not in payload
