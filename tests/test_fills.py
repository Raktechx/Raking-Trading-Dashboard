from raking.fills import worsen_entry, worsen_exit, bid_ask_fill, next_bar_entry, round_trip_pnl

def test_worsen():
    assert worsen_entry(100, 1) == 101 and worsen_exit(100, 1) == 99

def test_bid_ask():
    assert bid_ask_fill(99, 101, "buy") == 101
    assert bid_ask_fill(99, 101, "sell") == 99
    assert bid_ask_fill(102, 101, "buy") is None

def test_next_bar():
    assert next_bar_entry([1, 2, 3], 0) == 2
    assert next_bar_entry([1], 0) is None

def test_pnl():
    assert round_trip_pnl(100, 120, 25, 100, 0) == 400
