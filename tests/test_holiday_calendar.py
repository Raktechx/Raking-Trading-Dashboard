"""No real network, alerts, credentials or live trading state in calendar tests."""
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
import requests

from raking import holidays, live, store
from raking.snapshot_source import health_and_feeds

IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture
def context(monkeypatch, tmp_path):
    today = datetime.now(IST).date()
    day = datetime(today.year, 6, 15, 10, tzinfo=IST)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    monkeypatch.setattr(holidays, "CACHE", tmp_path / "holidays.json")
    calls = []

    def respond(rows):
        def get(*args, **kwargs):
            calls.append(1)
            return SimpleNamespace(ok=True, json=lambda: {"status": "success", "data": rows})
        monkeypatch.setattr(holidays.requests, "get", get)

    return today, day, calls, respond


def row(day, closed=None, sessions=None, kind="TRADING_HOLIDAY"):
    return {"date": day.date().isoformat(), "description": "Calendar restriction",
            "holiday_type": kind, "closed_exchanges": closed or [], "open_exchanges": sessions or []}


def timing(day, exchange, start, end):
    return {"exchange": exchange, "start_time": int(day.replace(hour=start).timestamp() * 1000),
            "end_time": int(day.replace(hour=end).timestamp() * 1000)}


def test_full_closure_only_restricts_named_exchange(context):
    _, d, calls, respond = context
    respond([row(d, ["BSE"])])
    assert holidays.closed("BSE", d) == "Calendar restriction"
    assert holidays.calendar_status("NSE", d).state == "open"
    assert len(calls) == 1


def test_half_day_and_special_timing_local_and_utc(context):
    _, d, _, respond = context
    respond([row(d, sessions=[timing(d, "BSE", 9, 12), timing(d, "NSE", 9, 15)], kind="SPECIAL_TIMING")])
    assert holidays.closed("BSE", d) is None
    assert holidays.closed("BSE", d.replace(hour=13))
    assert holidays.closed("NSE", d.replace(hour=13)) is None
    assert holidays.closed("BSE", d.replace(hour=13).astimezone(timezone.utc))
    assert holidays.closed("BSE", d.replace(hour=13, tzinfo=None))


def test_multiple_sessions_and_settlement_holiday(context):
    _, d, _, respond = context
    respond([row(d, sessions=[timing(d, "NSE", 9, 10), timing(d, "NSE", 13, 15)]),
             row(d, ["NSE"], kind="SETTLEMENT_HOLIDAY")])
    assert holidays.closed("NSE", d.replace(hour=11))
    assert holidays.closed("NSE", d.replace(hour=14)) is None


def test_stale_known_closure_unknown_elsewhere_and_no_corrupt_cache(context, monkeypatch):
    today, d, _, _ = context
    data = [row(d, ["BSE"])]
    # Use an earlier day in the same year; this test uses a fixed clock if January 1.
    if today.month == today.day == 1:
        pytest.skip("same-year stale record unavailable on Jan 1")
    holidays._cache_write(today - timedelta(days=1), data)
    def fail(*args, **kwargs):
        raise requests.Timeout()
    monkeypatch.setattr(holidays.requests, "get", fail)
    assert holidays.calendar_status("BSE", d).state == "closed"
    unknown = holidays.calendar_status("NSE", d)
    assert (unknown.state, unknown.source) == ("unknown", "stale")
    assert holidays.closed("NSE", d) is None
    assert json.loads(holidays.CACHE.read_text())["data"] == data


def test_bad_response_and_empty_success_are_distinct(context):
    _, d, calls, respond = context
    respond([row(d, sessions=[{"exchange": "BSE", "start_time": 4, "end_time": 3}])])
    assert holidays.calendar_status("BSE", d).state == "unknown"
    assert not holidays.CACHE.exists()
    respond([])
    assert holidays.calendar_status("BSE", d).state == "open"
    assert holidays.calendar_status("BSE", d).state == "open"
    assert len(calls) == 2


def test_weekend_does_not_expand_session(context):
    _, d, calls, respond = context
    saturday = d + timedelta(days=(5 - d.weekday()) % 7)
    respond([row(saturday, sessions=[timing(saturday, "BSE", 9, 12)])])
    assert holidays.closed("BSE", saturday)
    assert not calls


def test_bse_closed_scan_skip_and_demo_unchanged(monkeypatch):
    called = []
    monkeypatch.setattr(holidays, "closed", lambda exch, now: "holiday" if exch == "BSE" else None)
    monkeypatch.setattr(live.data, "live_day", lambda api, idx, today: called.append(idx) or object())
    monkeypatch.setattr(live.demo, "live_day", lambda idx, today: called.append("demo") or object())
    status, days = {}, {}
    today = datetime.now(IST).date()
    live._load(None, "SENSEX", today, False, status, days)
    assert status["SENSEX"] == holidays.EXCHANGE_CLOSED_STATUS and not called and not days
    live._load(None, "NIFTY", today, False, status, days)
    live._load(None, "SENSEX", today, True, status, days)
    assert called == ["NIFTY", "demo"]


def test_bse_closed_status_is_not_healthy():
    now = datetime(2026, 12, 24, 10, tzinfo=IST)
    health, _ = health_and_feeds({"checked_at": now.isoformat(), "status": {
        "NIFTY": "OK", "SENSEX": holidays.EXCHANGE_CLOSED_STATUS}}, now=now)
    assert health["NIFTY"] == "ok" and health["SENSEX"] == "market_closed"


def test_fast_exit_ignores_bse_closed_quotes(monkeypatch):
    now = datetime(2026, 12, 24, 10, tzinfo=IST)
    monkeypatch.setattr(live, "now_ist", lambda: now)
    monkeypatch.setattr(live, "market_open", lambda *_: True)
    monkeypatch.setattr(holidays, "closed", lambda exch, *_: "Closed" if exch == "BSE" else None)
    s = {"index": "SENSEX", "result": "OPEN", "opt_entry": 10, "opt_sl": 9, "opt_key": "x"}
    monkeypatch.setattr(store, "load", lambda: {"s": s})
    monkeypatch.setattr(store, "today_signals", lambda *a, **kw: [s])
    api = SimpleNamespace(quotes=lambda *_: pytest.fail("Closed exchange must not be quoted"))
    assert live.fast_exits(api, False) == []
    assert s["result"] == "OPEN"


def test_session_window_intersects_delayed_and_early_session(context):
    _, d, _, _ = context
    rows = [row(d, sessions=[timing(d, "BSE", 10, 13)], kind="SPECIAL_TIMING")]
    # timing() preserves day minute, which is zero for the fixture.
    assert holidays.session_windows("BSE", d, rows) == ((d.replace(hour=10), d.replace(hour=13)),)
    wider = [row(d, sessions=[timing(d, "BSE", 8, 17)])]
    assert holidays.session_windows("BSE", d, wider) == ((d.replace(hour=9, minute=15), d.replace(hour=15, minute=30)),)


def test_session_window_regular_closed_unknown_and_stale(context):
    _, d, _, _ = context
    regular = ((d.replace(hour=9, minute=15), d.replace(hour=15, minute=30)),)
    assert holidays.session_windows("NSE", d, []) == regular
    assert holidays.session_windows("NSE", d, [row(d, ["NSE"])]) == ()
    assert holidays.session_windows("NSE", d, [], "stale") is None
    assert holidays.session_windows("NSE", d, [], "unavailable") is None
    assert holidays.session_windows("NSE", d, [row(d, ["NSE"])], "stale") == ()
    assert holidays.session_windows("NSE", d, [row(d, sessions=[timing(d, "NSE", 8, 9)])]) == ()
    saturday = d + timedelta(days=(5 - d.weekday()) % 7)
    assert holidays.session_windows("NSE", saturday, []) == ()


def test_session_window_multiple_ranges_and_calendar_wrapper(context):
    _, d, calls, respond = context
    data = [row(d, sessions=[timing(d, "BSE", 8, 11), timing(d, "BSE", 13, 17)])]
    expected = ((d.replace(hour=9, minute=15), d.replace(hour=11)),
                (d.replace(hour=13), d.replace(hour=15, minute=30)))
    respond(data)
    assert holidays.calendar_sessions("BSE", d.astimezone(timezone.utc)) == expected
    assert holidays.calendar_sessions("BSE", d) == expected
    assert len(calls) == 1


def test_calendar_map_loads_once(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    now = datetime.now(ZoneInfo("Asia/Kolkata")).replace(hour=10, minute=0)
    # Pick a weekday in the same year so a real network lookup is never needed.
    while now.weekday() >= 5:
        from datetime import timedelta
        now -= timedelta(days=1)
    calls = []
    monkeypatch.setattr(holidays, "_load", lambda day: calls.append(day) or ([], "fresh"))
    result = holidays.calendar_sessions_map(("NSE", "BSE"), now)
    assert len(calls) == 1
    assert result["NSE"] == result["BSE"] and result["NSE"] is not None


def test_load_uses_known_window_without_second_calendar_request(monkeypatch):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    now = datetime(2026, 12, 24, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(live, "now_ist", lambda: now)
    monkeypatch.setattr(holidays, "closed", lambda *args: pytest.fail("duplicate calendar lookup"))
    calls = []
    monkeypatch.setattr(live.data, "live_day", lambda *args, **kwargs: calls.append(kwargs) or object())
    status, days = {}, {}
    windows = ((now - timedelta(minutes=15), now + timedelta(hours=3)),)
    live._load(None, "SENSEX", now.date(), False, status, days,
               session_windows=windows, calendar_checked=True)
    assert calls == [{"session_windows": windows}] and "SENSEX" in days
    live._load(None, "NIFTY", now.date(), False, status, days,
               session_windows=(), calendar_checked=True)
    assert status["NIFTY"] == holidays.EXCHANGE_CLOSED_STATUS
    assert len(calls) == 1
