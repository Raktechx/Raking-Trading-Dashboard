"""Tests for run_futures_research (#165). Synthetic bars only."""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from run_futures_research import (  # noqa: E402
    Bar, bootstrap_total_ci, crosses_expiry, last_thursday, signals,
    simulate, summarise,
)


def bars(closes, start=date(2025, 1, 1)):
    out, day = [], start
    for c in closes:
        while day.weekday() >= 5:
            day += timedelta(days=1)
        out.append(Bar(day, c, c + 5, c - 5, c))
        day += timedelta(days=1)
    return out


def test_breakout_signal_is_causal():
    base = bars([100.0] * 60 + [120.0])
    assert signals(base, 60)["B_breakout20"] == "long"
    changed_future = base + bars([50.0] * 5, start=date(2025, 6, 1))
    assert signals(changed_future, 60)["B_breakout20"] == "long"


def test_short_breakout_and_ema_filter():
    down = bars([300.0 - i for i in range(60)] + [200.0])
    sig = signals(down, 60)
    assert sig["B_breakout20"] == "short"
    assert sig["B_breakout20+C_ema"] == "short"


def test_gap_through_stop_fills_at_open():
    series = bars([100.0] * 60 + [120.0, 119.0, 80.0, 79.0])
    t = simulate("NIFTY", series, "B_breakout20", "long", 2, 60)
    assert t is not None and t.exit == 80.0  # gap open, not the stop level
    assert t.gross_points < 0 and t.net_points < t.gross_points


def test_short_net_below_gross_and_r_defined():
    series = bars([300.0 - 3 * i for i in range(70)])
    t = simulate("BANKNIFTY", series, "B_breakout20", "short", 3, 60)
    assert t is not None and t.stop_distance > 0
    assert t.net_points < t.gross_points
    assert t.net_points_base > t.net_points  # lower slippage, higher net


def test_expiry_crossing():
    assert last_thursday(2026, 12) == date(2026, 12, 31)
    assert crosses_expiry(date(2026, 12, 29), date(2027, 1, 4))
    assert not crosses_expiry(date(2026, 12, 1), date(2026, 12, 10))


def test_empty_summary_is_unavailable_not_zero():
    assert summarise([]) == {"n": 0}
    assert bootstrap_total_ci([]) is None
