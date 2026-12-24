"""Synthetic, offline tests for swing shadow evidence boundaries."""
from dataclasses import replace

import pandas as pd
import pytest

from raking.master_swing_study import (
    FIELDS, Outcome, Variant, cell, day_block_ci, economics,
    run_variant, simulate_signal,
)


def panel():
    dates = pd.Index(pd.bdate_range("2026-12-07", periods=8).strftime("%Y-%m-%d"))
    values = {"open": [100, 98, 98, 99, 100, 101, 102, 103],
              "high": [101, 99, 100, 102, 103, 104, 105, 106],
              "low": [99, 97, 97, 98, 99, 100, 101, 102],
              "close": [100, 98, 99, 100, 101, 102, 103, 104],
              "volume": [10] * 8}
    return {k: pd.DataFrame({ "TEST": values[k]}, index=dates, dtype=float) for k in FIELDS}


def test_train_boundary_censors_future_target():
    p = panel()
    # Signal Dec 7, entry Dec 8, target Dec 10, but split ending Dec 9
    # must not observe target even though it exists in the full panel.
    early = simulate_signal(p, 0, 0, 2, 2, 10)
    assert early.status == "exit_censored" and early.exit is None
    later = simulate_signal(p, 0, 0, 2, 7, 10)
    assert later.status == "TP" and later.exit_day == "2026-12-10"


def test_same_day_stop_wins_and_no_target_shortcut():
    p = panel()
    p["low"].iat[1, 0] = 90
    p["high"].iat[1, 0] = 110
    result = simulate_signal(p, 0, 0, 1, 7, 10)
    assert result.status == "SL_same_day" and result.exit == 92
    p["low"].iat[1, 0] = 97
    assert simulate_signal(p, 0, 0, 1, 7, 10).exit_day != p["close"].index[1]


def test_missing_candle_and_gap_entry_unavailable():
    p = panel()
    p["volume"].iat[2, 0] = 0
    result = simulate_signal(p, 0, 0, 1, 7, 10)
    assert result.status == "exit_unobserved" and result.exit is None
    p["open"].iat[1, 0] = 88
    p["low"].iat[1, 0] = 87
    assert simulate_signal(p, 0, 0, 1, 7, 10).status == "gap_entry_unverified"


def test_adverse_slippage_and_cost_proxy_not_verified_net():
    o = Outcome("2026-12-07", "X", "TP", "2026-12-09", 100, 110, "2026-12-09", 5)
    gross, proxy, gross_r, proxy_r = economics(o, 0)
    assert gross == 100 and proxy == pytest.approx(96.85)
    assert gross_r == 2 and proxy_r == pytest.approx(1.937)
    assert economics(o, 0.01)[1] < economics(o, 0.005)[1] < proxy
    row = cell([o], 1, 0, "train", Variant("test"), 0, "2026-12-18")
    assert row["verified_net_inr"] is None
    assert row["legacy_cost_proxy_mean_r"] is None
    assert row["sample_status"] == "insufficient_data"


def test_day_block_reproducible_and_minimum_sample():
    assert day_block_ci([("d", 1)] * 19) == (None, None)
    assert day_block_ci([("d", 1)] * 21) == (None, None)
    values = [("d1", 1.0)] * 15 + [("d2", -1.0)] * 10
    assert day_block_ci(values) == day_block_ci(values)
    assert day_block_ci(values) == (-1.0, 1.0)
    o = Outcome("2026-12-07", "X", "TP", "2026-12-09", 100, 110, "2026-12-09", 5)
    rows = [o] * 11 + [replace(o, signal_day="2026-12-08", exit=90)] * 10
    result = cell(rows, 21, 0, "train", Variant("test"), 0.005, "2026-12-18")
    assert result["proxy_mean_r_ci_low"] < 0 < result["proxy_mean_r_ci_high"]
    assert result["gross_pf"] is not None
    assert result["legacy_cost_proxy_pf"] is not None
    assert result["verified_net_pf"] is None


def test_no_cap_but_one_busy_trade_per_symbol():
    p = panel()
    idx = p["close"].index
    shape = p["close"].shape
    feat = {"base": pd.DataFrame(True, index=idx, columns=["TEST"]),
            "trend": pd.DataFrame(True, index=idx, columns=["TEST"]),
            "turn": pd.DataFrame(30.0, index=idx, columns=["TEST"]),
            "atr": pd.DataFrame(2.0, index=idx, columns=["TEST"])}
    assert shape == (8, 1)
    outcomes, eligible, busy = run_variant(p, feat, Variant("test"), idx[0], idx[-1])
    assert eligible == 8
    assert eligible == busy + len(outcomes)
    assert busy > 0
