"""Regression coverage for the unchanged central production calibration."""
from raking import config, quality
from raking.strategy import r05
from test_quality import _chain, _day


def test_unchanged_grade_boundaries_and_calibration():
    assert config.QUALITY_GRADES == (("A", 80), ("B", 65), ("C", 40), ("D", 0))
    assert [quality.grade(n) for n in (0, 39.9, 40, 64.9, 65, 79.9, 80, 100)] == [
        "D", "D", "C", "C", "B", "B", "A", "A"
    ]
    assert quality.GRADES is config.QUALITY_GRADES
    assert quality.WEIGHTS is config.QUALITY_WEIGHTS
    assert sum(config.QUALITY_WEIGHTS.values()) == 100
    assert config.STRATEGY["min_quality"] == 80
    assert config.STOCKS["min_score"] == 80
    assert config.STRATEGY["price_tick"] == 0.05
    assert config.STRATEGY["htf_ema_multiplier"] == 3
    assert config.STRATEGY["market_open"] == "09:15"
    for value in (0, 0.025, 2.375, 100.026, 123.456):
        assert r05(value) == round(round(float(value) / 0.05) * 0.05, 2)


def test_full_quality_score_matches_pre_refactor():
    day = _day()
    sig = {"side": "CE", "index": "NIFTY", "group": "INDEX", "_pos": 59,
           "volume_x": 2.0, "atm_oi_pct": 4.0, "writing_oi_pct": 3.0,
           "risk_pts": 1.0, "strike": 130}
    result = quality.score(sig, day, _chain(float(day.fut.iloc[-1]["close"])),
                           14.0, {"NIFTY": 1, "BANKNIFTY": 1})
    assert result == {"score": 69, "grade": "B", "score_parts": {
        "Trend strength": 7.5, "Breakout candle": 11.2, "Volume": 6.7,
        "OI build-up": 10.5, "PCR": 10.0, "Room to OI wall": 8.2,
        "Option IV": 5.0, "India VIX": 5.0, "Market alignment": 5.0},
        "score_notes": {"plus": ["strong breakout candle closing near its high",
                                 "heavy fresh OI build-up and writing",
                                 "PCR 1.30 rising in your favour"],
                        "minus": ["price stretched 15.0 ATR from VWAP"]}}


def test_missing_quality_inputs_match_pre_refactor():
    result = quality.score({"side": "PE", "index": "NIFTY", "_pos": 59}, _day(False))
    assert result == {"score": 46, "grade": "C", "score_parts": {
        "Trend strength": 7.5, "Breakout candle": 8.3, "Volume": 0.0,
        "OI build-up": 7.5, "PCR": 5.0, "Room to OI wall": 7.5,
        "Option IV": 5.0, "India VIX": 2.5, "Market alignment": 2.5},
        "score_notes": {"plus": [], "minus": ["price stretched 15.0 ATR from VWAP",
                                                 "volume only just above average"]}}
