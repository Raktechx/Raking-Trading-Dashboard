"""Offline fixtures only: no API calls, no credentials and no real data."""
from datetime import date
import gzip
import json

import pytest

from raking.backtest_download_provider import (
    COMMODITIES, INDEX_KEYS, Provider, ProviderError,
)

NOW = date(2026, 12, 26)


@pytest.fixture
def provider(tmp_path):
    equity_archive = tmp_path / "equity.csv.gz"
    index_archive = tmp_path / "index.csv.gz"
    with gzip.open(equity_archive, "wt") as stream:
        stream.write("date,sym\n2021-01-01,NIFTY50\n2026-12-18,NIFTY50\n"
                     "2021-01-01,ABC\n2026-12-18,ABC\n"
                     "2021-01-01,XYZ\n2026-12-18,XYZ\n")
    with gzip.open(index_archive, "wt") as stream:
        stream.write("ts,name\n2022-01-03 09:15,NIFTY\n2026-12-04 15:25,NIFTY\n")
    p = Provider("fake-token-only", archive_path=equity_archive,
                 index_archive_path=index_archive, today=NOW)
    p._masters["NSE"] = [
        {"segment": "NSE_EQ", "instrument_type": "EQ",
         "instrument_key": "NSE_EQ|INE123456789", "trading_symbol": "ABC", "name": "ABC"},
        {"segment": "NSE_EQ", "instrument_type": "EQ",
         "instrument_key": "NSE_EQ|INE123456780", "trading_symbol": "NEW", "name": "NEW"},
        {"segment": "NSE_FO", "instrument_type": "FUT", "underlying_type": "EQUITY",
         "instrument_key": "NSE_FO|111", "underlying_symbol": "ABC",
         "underlying_key": "NSE_EQ|INE123456789", "trading_symbol": "ABC FUT",
         "expiry": "2027-01-28", "lot_size": 100, "tick_size": 0.05},
        {"segment": "NSE_FO", "instrument_type": "FUT", "underlying_type": "EQUITY",
         "instrument_key": "NSE_FO|222", "underlying_symbol": "NEW",
         "underlying_key": "NSE_EQ|INE123456780", "trading_symbol": "NEW FUT",
         "expiry": "2027-01-28", "lot_size": 100},
    ]
    p._masters["BSE"] = []
    p._masters["MCX"] = []
    return p


def test_current_fo_and_archived_universe_no_historical_survivorship_claim(provider):
    identities = provider.universe("stocks_daily")
    assert [r["symbol"] for r in identities] == ["ABC", "NEW", "XYZ"]
    assert identities[0]["universe_basis"] == "current_fo_and_archive"
    assert identities[2]["key"] is None
    tasks = list(provider.list_tasks("stocks_daily", "2019-01-01", NOW))
    abc = [r for r in tasks if r["symbol"] == "ABC"]
    ready = [r for r in abc if r["status"] == "ready"]
    existing = [r for r in abc if r["status"] == "existing"]
    assert [(r["start"], r["end"]) for r in ready] == [
        ("2019-01-01", "2020-12-31"),
        ("2026-12-19", "2026-12-26"),
    ]
    assert [(r["start"], r["end"]) for r in existing] == [
        ("2021-01-01", "2026-12-18"),
    ]
    xyz = [r for r in tasks if r["symbol"] == "XYZ"]
    assert {r["status"] for r in xyz} == {"unavailable", "existing"}
    assert all(r["reason"] == "symbol_not_in_current_equity_master"
               for r in xyz if r["status"] == "unavailable")
    assert len({r["id"] for r in tasks}) == len(tasks)
    assert tasks == list(provider.list_tasks("stocks_daily", "2019-01-01", NOW))


def test_index_minute_floor_archive_tail_and_separate_daily(provider):
    nifty = provider.universe("index_spot")[0]
    tasks = list(provider.list_tasks("index_spot", "2019-01-01", NOW, universe=[nifty]))
    minute = [r for r in tasks if r["interval"] == "5minute"]
    assert any(r["status"] == "unavailable" and r["end"] == "2021-12-31"
               and r["reason"] == "provider_minutes_start_2022" for r in minute)
    assert [(r["start"], r["end"]) for r in minute if r["status"] == "existing"] == [
        ("2022-01-03", "2026-12-04"),
    ]
    assert all(r["end"] < "2022-01-03" or r["start"] > "2026-12-04"
               for r in minute if r["status"] == "ready")
    assert [(r["start"], r["end"]) for r in tasks
            if r["interval"] == "day" and r["status"] == "existing"] == [
        ("2021-01-01", "2026-12-18"),
    ]


def test_minute_chunks_bound_and_ids_stable(provider):
    tasks = list(provider.list_tasks("stocks_5minute", "2026-01-01", "2026-03-10",
                                    universe=[provider.universe("stocks_5minute")[0]]))
    assert len(tasks) == 3
    assert tasks[0]["end"] == "2026-01-28"
    assert tasks[1]["start"] == "2026-01-29"
    assert tasks[-1]["end"] == "2026-03-10"
    assert all(r["bid_ask_available"] is False for r in tasks)


def expired_row():
    return {
        "segment": "NSE_FO", "instrument_type": "CE", "expiry": "2026-10-29",
        "instrument_key": "NSE_FO|12345|29-10-2026", "underlying_key": INDEX_KEYS["NIFTY"],
        "trading_symbol": "NIFTY 20000 CE 29 OCT 26", "lot_size": 65,
        "strike_price": 20000, "tick_size": 0.05,
    }


def test_expiry_discovery_actual_floor_and_metadata(provider, monkeypatch):
    calls = []
    def data(path, params=None):
        calls.append((path, params))
        if path.endswith("expiries"):
            return ["2026-10-29"]
        assert path.endswith("option/contract")
        return [expired_row()]
    monkeypatch.setattr(provider, "_api_data", data)
    tasks = list(provider.list_tasks("index_options", "2019-01-01", NOW,
                                    universe=[provider.universe("index_options")[0]]))
    gaps = [r for r in tasks if r["coverage_scope"] == "expiry_discovery"]
    assert len(gaps) == 1 and gaps[0]["end"] == "2026-10-28"
    assert gaps[0]["earliest_discovered_expiry"] == "2026-10-29"
    ready = [r for r in tasks if r["status"] == "ready"]
    assert len(ready) == 1  # full requested range for discovered contract
    assert ready[0]["start"] == "2019-01-01"
    assert ready[-1]["end"] == "2026-10-29"
    assert ready[0]["lot_size"] == 65 and ready[0]["strike"] == 20000
    assert ready[0]["option_type"] == "CE" and ready[0]["source"] == "upstox_expired_v2"
    assert len(calls) == 2


def test_bad_contract_metadata_is_explicit_unavailable(provider, monkeypatch):
    row = expired_row()
    row["instrument_key"] = "NSE_FO|12345|28-10-2026"
    monkeypatch.setattr(provider, "_api_data", lambda path, params=None:
                        ["2026-10-29"] if path.endswith("expiries") else [row])
    tasks = list(provider.list_tasks("index_options", "2019-01-01", NOW,
                                    universe=[provider.universe("index_options")[0]]))
    assert all(r["status"] != "ready" for r in tasks)
    assert any(r["reason"] == "contract_metadata_invalid" and r["rejected_contract_count"] == 1
               for r in tasks)


def test_plus_and_transient_errors_stop_discovery(provider, monkeypatch):
    for code, retryable in [("upstox_plus_required", False), ("upstox_rate_limited", True)]:
        def error(*args, **kwargs):
            raise ProviderError(code, retryable=retryable)
        monkeypatch.setattr(provider, "_api_data", error)
        with pytest.raises(ProviderError) as caught:
            list(provider.list_tasks("index_options", "2019-01-01", NOW,
                                     universe=[provider.universe("index_options")[0]]))
        assert caught.value.code == code and caught.value.fatal
        assert caught.value.retryable == retryable


def test_commodity_expired_unavailable_and_crude_research_included(provider, monkeypatch):
    def no_api(*args, **kwargs):
        pytest.fail("expired MCX discovery must not call provider")
    monkeypatch.setattr(provider, "_api_data", no_api)
    assert {"CRUDEOIL", "CRUDEOILM"}.issubset(COMMODITIES)
    identities = [r for r in provider.universe("commodities")
                  if r["symbol"] in ("CRUDEOIL", "CRUDEOILM")]
    tasks = list(provider.list_tasks("commodities", "2019-01-01", NOW,
                                    universe=identities))
    assert all(r["status"] == "unavailable" for r in tasks)
    assert any(r["reason"] == "upstox_expired_mcx_not_supported" for r in tasks)



def test_current_crude_contracts_are_distinct_and_read_only(provider, monkeypatch):
    def no_expired_api(*args, **kwargs):
        pytest.fail("MCX expiry discovery must not call unavailable expired API")
    monkeypatch.setattr(provider, "_api_data", no_expired_api)
    # Synthetic metadata only. Mini may share a base underlying symbol but its
    # distinct product/contract key must not leak into the base contract plan.
    base = {"segment": "MCX_FO", "instrument_type": "FUT",
            "expiry": "2027-01-19", "underlying_symbol": "CRUDEOIL",
            "lot_size": 100, "tick_size": 1.0}
    provider._masters["MCX"] = [
        dict(base, instrument_key="MCX_FO|501", trading_symbol="CRUDEOIL FUT 19 JAN 27"),
        dict(base, instrument_key="MCX_FO|502", trading_symbol="CRUDEOILM FUT 19 JAN 27", lot_size=10),
        dict(base, instrument_key="MCX_FO|503", trading_symbol="CRUDEOILLITE FUT 19 JAN 27", lot_size=1),
        dict(base, instrument_key="MCX_FO|504", trading_symbol="CRUDEOIL 7500 CE 19 JAN 27", instrument_type="CE"),
    ]
    identities = [r for r in provider.universe("commodities")
                  if r["symbol"] in ("CRUDEOIL", "CRUDEOILM")]
    tasks = list(provider.list_tasks("commodities", "2026-12-20", NOW,
                                    universe=identities))
    ready = [r for r in tasks if r["status"] == "ready"]
    assert {(r["symbol"], r["key"]) for r in ready} == {
        ("CRUDEOIL", "MCX_FO|501"), ("CRUDEOILM", "MCX_FO|502"),
    }
    assert {r["interval"] for r in ready} == {"day", "5minute"}
    assert all(r["source"] == "upstox_listed_v3" for r in ready)
    assert all(r["option_type"] is None and r["bid_ask_available"] is False for r in ready)
    assert any(r["reason"] == "upstox_expired_mcx_not_supported" for r in tasks)


def test_batch_duplicate_underlying_skipped_and_expiry_catalog_reused(provider, monkeypatch):
    calls = []
    def data(path, params=None):
        calls.append((path, params))
        if path.endswith("expiries"):
            return ["2026-10-29", "2026-10-29"]
        assert path.endswith("option/contract")
        return [expired_row(), expired_row()]
    monkeypatch.setattr(provider, "_api_data", data)
    identity = provider.universe("index_options")[0]
    tasks = list(provider.list_tasks("index_options", "2019-01-01", NOW,
                                    universe=[identity, dict(identity)]))
    assert len({r["id"] for r in tasks}) == len(tasks)
    assert len([r for r in tasks if r["status"] == "ready"]) == 1
    assert len(calls) == 2  # one discovery and one contract catalog
    assert tasks == list(provider.list_tasks("index_options", "2019-01-01", NOW,
                                            universe=[identity]))
    assert len(calls) == 2  # same run, cached successful catalogs only


def test_batch_conflicting_identity_rejected(provider):
    identity = provider.universe("stocks_daily")[0]
    with pytest.raises(ProviderError, match="conflicting_universe_identity"):
        list(provider.list_tasks("stocks_daily", "2019-01-01", NOW,
                                 universe=[identity, dict(identity, key="NSE_EQ|INE987654321")]))


def test_listed_master_index_built_once_for_batch(provider, monkeypatch):
    original = provider._master
    calls = []
    def master(exchange):
        calls.append(exchange)
        return original(exchange)
    monkeypatch.setattr(provider, "_master", master)
    identities = provider.universe("futures")
    equities = [r for r in identities if r["kind"] == "equity"]
    monkeypatch.setattr(provider, "_get_expiries", lambda _: [])
    calls.clear()
    tasks = list(provider.list_tasks("futures", "2019-01-01", NOW, universe=equities))
    assert calls == ["NSE"]  # indexed once, not scanned for each equity
    ready = [r for r in tasks if r["status"] == "ready"]
    assert {r["symbol"] for r in ready} == {"ABC", "NEW"}
    assert all(r["start"] == "2019-01-01" and r["end"] == NOW.isoformat()
               for r in ready)  # do not truncate the known contract range


def test_fetch_uses_discovered_expired_key_no_fabricated_oi(provider, monkeypatch):
    def data(path, params=None):
        if path.endswith("expiries"):
            return ["2026-10-29"]
        if path.endswith("/contract"):
            return [expired_row()]
        assert "/NSE_FO%7C12345%7C29-10-2026/day/" in path
        return {"candles": [
            ["2026-10-29T00:00:00+05:30", 4, 6, 3, 5, 200],
            ["2026-10-28T00:00:00+05:30", 5, 6, 4, 4, 100, 0],
            ["2026-10-29T00:00:00+05:30", 4, 6, 3, 5, 200],
        ]}
    monkeypatch.setattr(provider, "_api_data", data)
    tasks = list(provider.list_tasks("index_options", "2026-10-28", "2026-10-29",
                                    universe=[provider.universe("index_options")[0]]))
    task = next(r for r in tasks if r["status"] == "ready")
    rows = provider.fetch(task)
    assert len(rows) == 2
    assert rows[0]["timestamp"].startswith("2026-10-28")
    assert rows[0]["oi"] == 0
    assert rows[-1]["oi"] is None


@pytest.mark.parametrize("rows,expected", [
    ([["2026-10-29T00:00:00", 5, 6, 4, 4, 100]], "invalid_candle_timestamp"),
    ([["2026-10-30T00:00:00+05:30", 5, 6, 4, 4, 100]], "candle_outside_requested_range"),
    ([["2026-10-29T00:00:00+05:30", 5, 3, 4, 4, 100]], "invalid_candle_ohlc"),
    ([["2026-10-29T00:00:00+05:30", 5, 6, 4, 4, -1]], "invalid_numeric_value"),
    ([["2026-10-29T00:00:00+05:30", 5, 6, 4, 4, 1],
      ["2026-10-29T00:00:00+05:30", 5, 6, 4, 5, 1]], "conflicting_duplicate_candle"),
])
def test_malformed_candles_fail_explicitly(rows, expected):
    with pytest.raises(ProviderError) as caught:
        Provider._normalize(rows, date(2026, 10, 29), date(2026, 10, 29), "day")
    assert caught.value.code == expected


class Response:
    def __init__(self, status, data=b"", headers=None):
        self.status_code = status
        self.data = data
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_content(self, _):
        yield self.data


class Session:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return next(self.responses)


def test_no_redirects_no_secret_in_errors_no_auth_to_master():
    sess = Session([Response(403, b'fake-token-only: internal detail'),
                    Response(200, gzip.compress(json.dumps([{"fixture": 1}]).encode()))])
    provider = Provider("fake-token-only", session=sess, today=NOW,
                        sleep=lambda _: None, monotonic=lambda: 0)
    with pytest.raises(ProviderError) as caught:
        provider._api_data("/v2/expired-instruments/expiries")
    assert str(caught.value) == "upstox_authentication_or_scope_failed"
    assert provider._master("NSE") == [{"fixture": 1}]
    assert all(call[1]["allow_redirects"] is False for call in sess.calls)
    assert "Authorization" not in sess.calls[1][1]["headers"]
    assert sess.calls[0][1]["headers"]["Authorization"] == "Bearer fake-token-only"


def test_rate_limit_long_retry_after_fails_without_early_retries():
    sess = Session([Response(429, headers={"Retry-After": "300"})])
    provider = Provider("fixture", session=sess, today=NOW,
                        sleep=lambda _: None, monotonic=lambda: 0)
    with pytest.raises(ProviderError) as caught:
        provider._api_data("/v2/expired-instruments/expiries")
    assert caught.value.retryable and caught.value.fatal
    assert len(sess.calls) == 1


def test_full_daily_range_falls_back_only_on_explicit_range_rejection(provider, monkeypatch):
    calls = []
    def fake(path, params=None):
        calls.append(path)
        if len(calls) == 1:
            raise ProviderError("provider_date_range_rejected", fatal=False)
        return {"candles": []}
    monkeypatch.setattr(provider, "_api_data", fake)
    task = next(r for r in provider.list_tasks("stocks_daily", "2019-01-01", NOW)
                if r["symbol"] == "ABC" and r["status"] == "ready")
    assert provider.fetch(task) == []
    assert len(calls) == 3
    assert calls[0].endswith("/2020-12-31/2019-01-01")
    assert calls[1].endswith("/2019-12-31/2019-01-01")
    assert calls[2].endswith("/2020-12-31/2020-01-01")


def test_fast_candidate_counts_retries_and_obeys_pacing():
    clock = [0.0]
    sleeps = []
    def sleep(delay):
        sleeps.append(delay)
        clock[0] += delay
    payload = json.dumps({"status":"success","data":[]}).encode()
    sess = Session([Response(200, payload), Response(500), Response(200, payload)])
    p = Provider("fixture", session=sess, today=NOW, sleep=sleep,
                 monotonic=lambda: clock[0], fast_capture=True)
    p._api_data("/v2/expired-instruments/expiries")
    p._api_data("/v2/expired-instruments/expiries")
    assert len(sess.calls) == p._request_attempts == 3
    assert sleeps == pytest.approx([1.05, 2.0])
    assert p._request_spacing == 1.05


@pytest.mark.parametrize("retry_after", ["0", "300", "bad"])
def test_fast_429_stops_and_reverts_no_blind_retry(retry_after):
    sess = Session([Response(429, headers={"Retry-After": retry_after})])
    p = Provider("fixture", session=sess, today=NOW, sleep=lambda _: None,
                 monotonic=lambda: 0, fast_capture=True)
    for _ in range(2):
        with pytest.raises(ProviderError, match="upstox_rate_limited") as caught:
            p._api_data("/v2/expired-instruments/expiries")
        assert caught.value.retryable and caught.value.fatal
    assert len(sess.calls) == 1
    assert p._request_spacing == 1.2


def test_fast_candidate_attempt_cap_and_default_unchanged():
    sess = Session([])
    p = Provider("fixture", session=sess, today=NOW, fast_capture=True)
    p._request_attempts = 1700
    with pytest.raises(ProviderError, match="upstox_rate_limited"):
        p._api_data("/v2/expired-instruments/expiries")
    assert not sess.calls
    assert Provider("fixture", today=NOW)._request_spacing == 1.2


def test_fast_candidate_consecutive_processes_rolling_rate_bound():
    from collections import deque
    clock=[0.0]
    sent=[]
    payload=json.dumps({"status":"success","data":[]}).encode()
    class TimedSession:
        def get(self,url,**kwargs):
            sent.append(clock[0])
            return Response(200,payload)
    def sleep(delay):
        clock[0]+=delay
    for _ in range(2):  # conservative zero-idle boundary, independent counters
        p=Provider("fixture",session=TimedSession(),today=NOW,sleep=sleep,
                   monotonic=lambda:clock[0],fast_capture=True)
        for _ in range(1700):
            p._api_data("/v2/expired-instruments/expiries")
    rolling=deque()
    peak=0
    for t in sent:
        while rolling and t-rolling[0]>=1800:
            rolling.popleft()
        rolling.append(t)
        peak=max(peak,len(rolling))
    assert len(sent)==3400 and peak<=1716  # even a zero-time process restart
    assert peak<2000


@pytest.mark.parametrize("status",[401,403])
def test_fast_auth_denial_does_not_retry(status):
    sess=Session([Response(status,b"private-token-not-logged")])
    p=Provider("fixture",session=sess,today=NOW,fast_capture=True)
    with pytest.raises(ProviderError,match="upstox_authentication_or_scope_failed"):
        p._api_data("/v2/expired-instruments/expiries")
    assert len(sess.calls)==1
