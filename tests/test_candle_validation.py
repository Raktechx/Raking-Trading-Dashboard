"""WP-B2: fail closed on corrupt, gappy or stale candle inputs."""
from datetime import date, timedelta

import pandas as pd
import pytest

from raking import data, live
from raking.strategy import _asof
from raking.candle_validation import validate_candles, require_candles, CandleValidationError

DAY = date(2026, 12, 24)
TZ = "Asia/Kolkata"


def bars(start="2026-12-24 09:15", count=4, volume=10):
    ts = pd.date_range(start, periods=count, freq="5min", tz=TZ)
    return pd.DataFrame({
        "ts": ts, "open": 100.0, "high": 101.0, "low": 99.0,
        "close": 100.0, "volume": float(volume), "oi": 20.0,
    })


def test_dense_valid_bars_preserved_and_index_spot_volume_allowed():
    frame = bars(volume=0)
    result = validate_candles(frame, "spot", interval_minutes=5)
    assert result.usable and result.quarantine.empty
    pd.testing.assert_frame_equal(result.candles, frame)
    assert validate_candles(frame, "future").warnings == {"zero_volume": 4}
    assert validate_candles(frame, "future").usable


@pytest.mark.parametrize(("field", "value", "reason"), [
    ("close", float("nan"), "invalid_number"),
    ("open", float("inf"), "invalid_number"),
    ("high", 97.0, "invalid_ohlc"),
    ("low", 0.0, "nonpositive_price"),
    ("volume", -1.0, "invalid_volume"),
    ("oi", -1.0, "invalid_oi"),
    ("ts", pd.NaT, "invalid_timestamp"),
])
def test_invalid_row_quarantines_entire_series(field, value, reason):
    frame = bars()
    frame.loc[1, field] = value
    result = validate_candles(frame, "future", interval_minutes=5)
    assert not result.usable and result.candles.empty
    assert len(result.quarantine) == len(frame)
    assert reason in result.issues


def test_conflicting_duplicate_rejected_exact_duplicate_coalesced():
    frame = bars()
    identical = pd.concat([frame, frame.iloc[[0]]])
    assert len(require_candles(identical, "spot")) == len(frame)
    mismatch = frame.iloc[[0]].assign(close=100.5)
    result = validate_candles(pd.concat([frame, mismatch]), "spot")
    assert not result.usable
    assert result.issues["conflicting_timestamp"] == 2


def test_timestamp_gaps_and_session_boundary():
    current = bars()
    previous = bars("2026-12-23 15:10")
    combined = pd.concat([previous, current])
    assert validate_candles(combined, "future", interval_minutes=5).usable
    missing = current.drop(index=1)
    assert validate_candles(missing, "future", interval_minutes=5).issues["missing_candle"] == 1
    assert "missing_first_candle" in validate_candles(
        current.iloc[1:], "future", expected_first=current.ts.iloc[0]
    ).issues
    assert "stale_or_wrong_last_candle" in validate_candles(
        current.iloc[:-1], "future", expected_last=current.ts.iloc[-1]
    ).issues


def test_dense_extreme_outlier_and_option_no_premium_return_cap():
    frame = bars()
    frame.loc[1, ["open", "high", "low", "close"]] = 1000
    assert "price_outlier" in validate_candles(frame, "spot").warnings
    assert validate_candles(frame, "spot").usable
    # An option premium can legitimately change manyfold; valid OHLC and
    # volume do not imply an entry or alter thresholds.
    assert validate_candles(frame, "option").usable


class Provider:
    def __init__(self):
        self.intra = {"spot": bars(volume=0), "future": bars(), "option": bars()}

    def spec(self, idx):
        return {"spot_key": "spot", "step": 50}

    def intraday(self, key, minutes=5):
        return self.intra[key]

    def near_future(self, idx, today):
        return {"instrument_key": "future", "lot_size": 65}

    def historical(self, key, start, end, minutes=5):
        return bars("2026-12-23 15:10")

    def listed_option_expiries(self, idx):
        return [DAY + timedelta(days=7)]

    def listed_option_keys(self, idx, exp):
        return {(100, "CE"): "option"}


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setattr(pd.Timestamp, "now", classmethod(
        lambda cls, tz=None: pd.Timestamp("2026-12-24 09:35", tz=tz)))
    return Provider()


def test_live_day_valid_data_passes_and_option_gap_never_asof(provider):
    d = data.live_day(provider, "NIFTY", DAY)
    assert d is not None and len(d.spot) == 4
    assert len(d.opts.get((100, "CE"))) == 4
    provider.intra["option"] = bars().iloc[:-1]
    d = data.live_day(provider, "NIFTY", DAY)
    sparse = d.opts.get((100, "CE"))
    assert len(sparse) == 3  # previous genuine observations survive
    missing_ts = bars().ts.iloc[-1]
    assert _asof(sparse, missing_ts, "close") is None
    assert _asof(sparse, bars().ts.iloc[1], "close") == 100.0


@pytest.mark.parametrize("case", ["missing", "stale", "bad_ohlc"])
def test_scan_load_rejects_bad_futures_without_inserting_strategy_inputs(provider, case):
    frame = provider.intra["future"]
    if case == "missing":
        provider.intra["future"] = frame.drop(index=1)
    elif case == "stale":
        provider.intra["future"] = frame.iloc[:-1]
    else:
        frame.loc[1, "low"] = 102
    statuses, days = {}, {}
    live._load(provider, "NIFTY", DAY, False, statuses, days)
    assert "NIFTY" not in days
    assert "quarantined" in statuses["NIFTY"]


def test_exclude_unclosed_current_bar_before_numeric_validation(provider):
    frame = bars(count=5)
    frame.loc[4, "close"] = float("nan")
    provider.intra["future"] = frame
    assert data.live_day(provider, "NIFTY", DAY) is not None


def test_invalid_timezone_and_missing_volume_fail_closed():
    frame = bars()
    frame["ts"] = frame["ts"].dt.tz_localize(None)
    with pytest.raises(CandleValidationError, match="invalid_timestamp"):
        require_candles(frame, "spot")
    with pytest.raises(CandleValidationError, match="missing_columns"):
        require_candles(bars().drop(columns=["volume"]), "spot")
    with pytest.raises(CandleValidationError, match="missing_columns"):
        require_candles(bars().drop(columns=["oi"]), "option")



def test_sparse_option_preserves_valid_earlier_bars_no_lookahead():
    frame = bars(count=6)
    frame.loc[4, "close"] = float("nan")
    frame.loc[2, "volume"] = 0
    frame = frame.drop(index=3)
    result = validate_candles(frame, "option", interval_minutes=5)
    clean = result.candles
    assert len(clean) == 4 and len(result.quarantine) == 1
    assert result.issues["invalid_number"] == 1
    assert result.warnings["zero_volume"] == 1
    assert result.warnings["missing_candle"] == 1
    assert _asof(clean, bars(count=6).ts.iloc[1], "close") == 100.0
    for i in (2, 3, 4):
        assert _asof(clean, bars(count=6).ts.iloc[i], "close") is None
    assert _asof(clean, bars(count=6).ts.iloc[5], "close") == 100.0
    # Per-day slicing must preserve the exact-observation policy.
    sliced = data._opts_slice({(100, "CE"): clean}, DAY)[(100, "CE")]
    assert sliced.attrs["validated_option_exact"] is True
    assert _asof(sliced, bars(count=6).ts.iloc[3], "oi") is None


def test_zero_volume_future_history_is_not_wholesale_rejected(provider):
    provider.intra["future"].loc[1, "volume"] = 0
    result = data.live_day(provider, "NIFTY", DAY)
    assert result is not None and result.fut["volume"].eq(0).any()


def test_special_session_bounds_support_known_intraday_break():
    a = bars(count=2)
    b = bars("2026-12-24 10:30", count=2)
    windows = ((a.ts.iloc[0], a.ts.iloc[-1] + pd.Timedelta(minutes=5)),
               (b.ts.iloc[0], b.ts.iloc[-1] + pd.Timedelta(minutes=5)))
    result = validate_candles(pd.concat([a, b]), "future", interval_minutes=5,
                              session_windows=windows, expected_last=b.ts.iloc[-1])
    assert result.usable
    assert data._last_closed(pd.Timestamp("2026-12-24 10:50", tz=TZ), 5, windows) == b.ts.iloc[-1]
    assert data._last_closed(pd.Timestamp("2026-12-24 09:10", tz=TZ), 5, windows) is None


def test_late_special_open_uses_supplied_bounds(provider):
    # Feed starts after regular 09:15 but within a known shortened session.
    provider.intra["spot"] = bars("2026-12-24 09:25", 2, volume=0)
    provider.intra["future"] = bars("2026-12-24 09:25", 2)
    windows = ((pd.Timestamp("2026-12-24 09:25", tz=TZ),
                pd.Timestamp("2026-12-24 12:00", tz=TZ)),)
    assert data.live_day(provider, "NIFTY", DAY, session_windows=windows) is not None
