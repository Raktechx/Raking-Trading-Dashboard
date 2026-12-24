from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path

import pytest

from raking.phase2_market import IST, build_market_context, validate_market_context

NOW = datetime(2026, 12, 24, 10, 35, tzinfo=IST)


def write(root, filename, data):
    p = root / "data" / filename
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data))


def source(root):
    stamps = [datetime(2026, 12, 24, 9, 20, tzinfo=IST) + timedelta(minutes=i * 5) for i in range(15)]
    chart = {"bar_close": [x.strftime("%Y-%m-%d %H:%M") for x in stamps], "open": [100] * 15,
             "high": [104] * 15, "low": [98] * 15, "close": [102] * 15, "vwap": [101] * 15,
             "ema_f": [101] * 15, "ema_s": [100] * 15, "private": "never-publish-source"}
    live = {"updated": "2026-12-24 10:30:05", "checked_at": "2026-12-24 10:30:10",
            "market": "🟢 Market open", "status": {"NIFTY": "OK", "STOCKS": "OK (checked)"},
            "charts": {"NIFTY": chart}, "checks": {"NIFTY": {"time": "10:30", "or_width_atr": .43}},
            "top_stocks": [{"symbol": "ABC", "side": "CE", "ltp": 100, "day_pct": 2.0, "key": "secret"}]}
    write(root, "live_state.json", live)
    write(root, "stock_orb.json", {"day": "2026-12-24", "orb": {"ABC": [104, 98, "secret-key"], "DEF": [30, 20, "private"]}})
    write(root, "signals.json", {"x": {"index": "NIFTY", "group": "INDEX", "day": "2026-12-24", "signal_time": "09:40",
                                      "created_at": "2026-12-24 09:40:07", "vix_at": 13.5, "expiry": "2026-12-29",
                                      "instrument_key": "secret"}})
    return live


def test_projection_actual_values_and_historical_vix(tmp_path):
    source(tmp_path)
    view = build_market_context(tmp_path, now=NOW)
    validate_market_context(view, now=NOW)
    nifty, bank, sensex = view["indices"]
    assert nifty["price"] == 102 and nifty["price_basis"] == "future_5m_close"
    assert nifty["change_pct"] == 2 and nifty["change_basis"] == "future_session_open"
    assert nifty["vwap"] == 101 and nifty["vwap_position"] == "above" and nifty["trend"] == "bullish"
    assert nifty["or_high"] == 104 and nifty["or_low"] == 98 and nifty["or_width_atr"] == .43
    assert nifty["atr"] == 6 and nifty["atr_basis"] == "future_5m_tr14_simple"
    assert nifty["day_high"] == 104 and nifty["day_low"] == 98
    assert nifty["age_seconds"] == 300 and nifty["freshness"] == "current"
    assert bank["price"] is None and sensex["freshness"] == "unavailable"
    b = view["breadth"]
    assert b["universe_count"] == 2 and b["observed_count"] == 1 and b["advancers"] is None
    assert b["candidates"] == [{"symbol": "ABC", "side": "CE", "price": 100, "change_pct": 2}]
    assert view["sectors"]["status"] == "unavailable"
    assert view["events"]["expiry"][0]["date"] == "2026-12-29" and view["events"]["expiry"][0]["cycle"] is None
    assert view["vix"]["value"] == 13.5 and view["vix"]["freshness"] == "historical"
    assert "secret" not in json.dumps(view) and "never-publish-source" not in json.dumps(view)


def test_staleness_missing_gaps_and_future(tmp_path):
    raw = source(tmp_path)
    assert build_market_context(tmp_path, now=NOW + timedelta(minutes=10))["indices"][0]["freshness"] == "current"
    assert build_market_context(tmp_path, now=NOW + timedelta(minutes=10, seconds=1))["indices"][0]["freshness"] == "stale"
    assert build_market_context(tmp_path, now=NOW - timedelta(minutes=10))["indices"][0]["price"] is None
    raw["status"]["NIFTY"] = "Error private diagnostic"
    write(tmp_path, "live_state.json", raw)
    assert build_market_context(tmp_path, now=NOW)["indices"][0]["freshness"] == "stale"
    for values in raw["charts"]["NIFTY"].values():
        if isinstance(values, list):
            del values[4]
    write(tmp_path, "live_state.json", raw)
    result = build_market_context(tmp_path, now=NOW)["indices"][0]
    assert result["price"] == 102 and result["day_high"] is None and result["change_pct"] is None and result["atr"] is None
    raw["charts"]["NIFTY"]["close"][-1] = True
    write(tmp_path, "live_state.json", raw)
    assert build_market_context(tmp_path, now=NOW)["indices"][0]["price"] is None
    missing = build_market_context(tmp_path / "absent", now=NOW)
    assert missing["breadth"]["advancers"] is None and missing["vix"]["value"] is None
    assert all(r["freshness"] == "unavailable" for r in missing["indices"])


def test_b3_cache_known_events_no_fake_schedule(tmp_path):
    source(tmp_path)
    row = {"date": "2026-12-25", "holiday_type": "TRADING_HOLIDAY", "closed_exchanges": ["NSE", "BSE"],
           "open_exchanges": [], "description": "private text"}
    write(tmp_path, "cache/holidays.json", {"fetched": "2026-12-24", "data": [row]})
    view = build_market_context(tmp_path, now=NOW)
    assert view["events"]["holiday_status"] == "current"
    assert {r["exchange"] for r in view["events"]["holiday"]} == {"NSE", "BSE"}
    assert "private text" not in json.dumps(view)
    assert build_market_context(tmp_path, now=NOW + timedelta(days=1))["events"]["holiday_status"] == "stale"
    row["open_exchanges"] = [{"exchange": "NSE", "start_time": "unknown", "end_time": 2}]
    write(tmp_path, "cache/holidays.json", {"fetched": "2026-12-24", "data": [row]})
    assert build_market_context(tmp_path, now=NOW)["events"]["holiday_status"] == "unavailable"


@pytest.mark.parametrize("mutate", [
    lambda x: x["indices"][0].update({"secret": "value"}),
    lambda x: x["indices"][0].update({"trend": "bearish"}),
    lambda x: x["indices"][0].update({"price": float("nan")}),
    lambda x: x["indices"][0].update({"price_basis": "spot_quote"}),
    lambda x: x["breadth"].update({"advancers": 99}),
    lambda x: x["events"]["expiry"][0].update({"cycle": "weekly"}),
    lambda x: x["vix"].update({"freshness": "current"}),
])
def test_validator_rejects_fabricated_fields(tmp_path, mutate):
    source(tmp_path)
    context = deepcopy(build_market_context(tmp_path, now=NOW))
    mutate(context)
    with pytest.raises(ValueError, match="invalid market context"):
        validate_market_context(context, now=NOW)


def test_repo_sources_no_network():
    root = Path(__file__).resolve().parents[1]
    view = build_market_context(root, now=datetime(2026, 12, 24, 23, 59, tzinfo=IST))
    validate_market_context(view)
    assert [r["symbol"] for r in view["indices"]] == ["NIFTY", "BANKNIFTY", "SENSEX"]
    assert all(r["freshness"] != "current" for r in view["indices"])
    assert view["breadth"]["advancers"] is None
    json.dumps(view, allow_nan=False)


def test_raw_json_and_calendar_invalid_data(tmp_path):
    source(tmp_path)
    (tmp_path / "data/live_state.json").write_text('{"updated": 1, "updated": 2}')
    assert build_market_context(tmp_path, now=NOW)["indices"][0]["price"] is None
    write(tmp_path, "signals.json", {"x": {"index": "NIFTY", "group": "INDEX", "day": "2026-02-30",
                                          "signal_time": "09:40", "created_at": "2026-02-30 09:40:05", "vix_at": 13.5}})
    assert build_market_context(tmp_path, now=NOW)["vix"]["value"] is None
    with pytest.raises(ValueError):
        build_market_context(tmp_path, now=NOW.replace(tzinfo=None))
    with pytest.raises(ValueError):
        validate_market_context({}, now=NOW)


def test_observed_special_session_and_conflicting_vix(tmp_path):
    source(tmp_path)
    a = datetime(2026, 12, 25, 10, 0, tzinfo=IST).timestamp() * 1000
    b = datetime(2026, 12, 25, 11, 0, tzinfo=IST).timestamp() * 1000
    write(tmp_path, "cache/holidays.json", {"fetched": "2026-12-24", "data": [
        {"date": "2026-12-25", "holiday_type": "SPECIAL_TIMING", "closed_exchanges": [],
         "open_exchanges": [{"exchange": "NSE", "start_time": a, "end_time": b}]},
        {"date": "2026-12-25", "holiday_type": "SETTLEMENT_HOLIDAY", "closed_exchanges": ["BSE"], "open_exchanges": []},
    ]})
    raw = json.loads((tmp_path / "data/signals.json").read_text())
    raw["y"] = dict(raw["x"], vix_at=12.0)
    write(tmp_path, "signals.json", raw)
    view = build_market_context(tmp_path, now=NOW)
    assert len(view["events"]["holiday"]) == 1 and view["events"]["holiday"][0]["kind"] == "special_session"
    assert view["vix"]["reason"] == "conflicting_signal_vix"


def test_duplicate_candidate_and_chart_timestamp(tmp_path):
    raw = source(tmp_path)
    raw["top_stocks"].append(raw["top_stocks"][0].copy())
    raw["charts"]["NIFTY"]["bar_close"][1] = raw["charts"]["NIFTY"]["bar_close"][0]
    write(tmp_path, "live_state.json", raw)
    result = build_market_context(tmp_path, now=NOW)
    assert result["breadth"]["candidates"] == []
    assert result["indices"][0]["price"] is None
