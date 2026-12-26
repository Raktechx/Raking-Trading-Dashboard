"""Offline fixture tests for stock-futures swing research (#165)."""
from datetime import date

from run_stock_futures_research import (
    Bar, crosses_expiry, last_thursday, round_trip_cost_pct, rsi2_series,
    universe,
)


def test_universe_is_top50():
    syms = universe()
    assert len(syms) == 50 and "RELIANCE" in syms


def test_rsi2_extremes():
    up = [100 + i for i in range(10)]
    down = [100 - i for i in range(10)]
    assert rsi2_series(up)[-1] == 100.0
    assert rsi2_series(down)[-1] == 0.0


def test_expiry_crossing():
    assert last_thursday(2026, 12) == date(2026, 12, 31)
    assert crosses_expiry(date(2026, 12, 29), date(2027, 1, 4))
    assert not crosses_expiry(date(2026, 12, 1), date(2026, 12, 10))


def test_cost_pct_positive_and_slippage_sensitive():
    cons = round_trip_cost_pct(1000, 1000, "long", date(2026, 5, 1),
                               0.0005, False)
    base = round_trip_cost_pct(1000, 1000, "long", date(2026, 5, 1),
                               0.0002, False)
    assert 0.001 < base < cons < 0.003
    rolled = round_trip_cost_pct(1000, 1000, "long", date(2026, 5, 1),
                                 0.0005, True)
    assert rolled > cons


def test_bar_dataclass():
    b = Bar(date(2026, 1, 1), 10, 11, 9, 10.5, 1000)
    assert b.close == 10.5
