from datetime import date, datetime, timedelta

import pandas as pd
import pytest

from raking.config import STRATEGY as S
from raking.strategy import IndexDay, simulate_option


DAY = date(2026, 9, 15)
ZONE = "Asia/Kolkata"


def _ts(hhmm):
    return pd.Timestamp(f"{DAY} {hhmm}").tz_localize(ZONE)


def _signal(signal_time="09:20"):
    return {"day": str(DAY), "signal_time": signal_time, "strike": 25000,
            "side": "CE", "opt_entry": 10.0}


def _day(rows):
    leg = pd.DataFrame(rows, columns=["ts", "low", "high", "close"])
    return IndexDay("NIFTY", 50, "2026-09-24", pd.DataFrame(), pd.DataFrame(),
                    opts={(25000, "CE"): leg})


def test_method_b_sl_persists_modelled_exit_time_and_risk_premium():
    d = _day([
        (_ts("09:10"), 9.0, 10.0, 9.5),       # prior candle defines stop
        (_ts("09:15"), 1.0, 20.0, 10.0),      # signal/entry candle is excluded
        (_ts("09:20"), 8.5, 11.0, 9.0),       # next candle hits stop
    ])
    result = simulate_option(_signal(), d)
    assert result["alt_result"] == "SL"
    assert result["alt_r"] == -1.0
    assert result["alt_exit_premium"] == 9.0
    assert result["alt_risk_premium"] == 1.0
    assert result["alt_exit_time"] == (_ts("09:20") + timedelta(minutes=5)).isoformat()


def test_method_b_tp_persists_target_premium_and_exit_time():
    target = 10.0 + S["reward_risk"] * 1.0
    d = _day([
        (_ts("09:10"), 9.0, 10.0, 9.5),
        (_ts("09:15"), 1.0, 20.0, 10.0),
        (_ts("09:20"), 9.5, target + 0.1, target),
    ])
    result = simulate_option(_signal(), d)
    assert result["alt_result"] == "TP"
    assert result["alt_r"] == S["reward_risk"]
    assert result["alt_exit_premium"] == target
    assert result["alt_risk_premium"] == 1.0
    assert result["alt_exit_time"] == (_ts("09:20") + timedelta(minutes=5)).isoformat()


def test_method_b_time_exit_uses_close_and_records_exit_timestamp():
    d = _day([
        (_ts("15:05"), 9.0, 10.0, 9.5),
        (_ts("15:10"), 1.0, 20.0, 10.0),      # signal candle, excluded
        (_ts("15:15"), 9.5, 10.5, 10.5),      # first subsequent candle, past cutoff
    ])
    result = simulate_option(_signal("15:15"), d)
    assert result["alt_result"] == "TIME"
    assert result["alt_exit_premium"] == 10.5
    assert result["alt_risk_premium"] == 1.0
    assert result["alt_r"] == 0.5
    assert result["alt_exit_time"] == (_ts("15:15") + timedelta(minutes=5)).isoformat()


def test_method_b_open_still_persists_risk_but_not_exit_fields():
    d = _day([
        (_ts("09:10"), 9.0, 10.0, 9.5),
        (_ts("09:15"), 1.0, 20.0, 10.0),
    ])
    result = simulate_option(_signal(), d)
    assert result == {"alt_result": "OPEN", "alt_r": None, "alt_exit_premium": None,
                      "alt_exit_time": None, "alt_risk_premium": 1.0}


def test_method_b_missing_or_non_positive_risk_returns_null_capture():
    missing = IndexDay("NIFTY", 50, "2026-09-24", pd.DataFrame(), pd.DataFrame(), opts={})
    assert simulate_option(_signal(), missing)["alt_exit_premium"] is None
    invalid = _day([(_ts("09:10"), 11.0, 12.0, 11.5)])
    assert simulate_option(_signal(), invalid)["alt_risk_premium"] is None
