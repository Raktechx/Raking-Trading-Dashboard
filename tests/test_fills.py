import pytest
from raking.fills import worsen_entry, worsen_exit, bid_ask_fill, next_bar_entry, round_trip_pnl

def test_worsen():
    assert worsen_entry(100, 1) == 101 and worsen_exit(100, 1) == 99
    with pytest.raises(ValueError):
        worsen_entry(100, -1)
    with pytest.raises(ValueError):
        worsen_exit(float("inf"), 1)

def test_bid_ask():
    assert bid_ask_fill(99, 101, "buy") == 101
    assert bid_ask_fill(99, 101, "sell") == 99
    assert bid_ask_fill(102, 101, "buy") is None
    assert bid_ask_fill(None, 101, "buy") is None
    assert bid_ask_fill(99, float("nan"), "sell") is None
    assert bid_ask_fill(0, 101, "buy") is None
    with pytest.raises(ValueError):
        bid_ask_fill(99, 101, "hold")
    with pytest.raises(ValueError):
        bid_ask_fill(99, 101, None)

def test_next_bar():
    assert next_bar_entry([1, 2, 3], 0) == 2
    assert next_bar_entry([1], 0) is None
    assert next_bar_entry([1, 2], 1) is None
    for bad in (-1, 2, True, 0.5, "0"):
        with pytest.raises(ValueError):
            next_bar_entry([1, 2], bad)

def test_pnl():
    assert round_trip_pnl(100, 120, 25, 100, 0) == 400
    with pytest.raises(ValueError):
        round_trip_pnl(100, 120, 25, 100, -0.5)
