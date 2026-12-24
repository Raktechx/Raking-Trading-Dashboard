"""No network is used: retry, fail-closed data handling and fallback provenance."""
import requests
import pytest

from raking import upstox
from raking.source_fallback import read_source


class Response:
    def __init__(self, status=200, payload=None, headers=None, text=""):
        self.status_code = status
        self._payload = {"data": {}} if payload is None else payload
        self.headers = headers or {}
        self.text = text

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def mocked_client(monkeypatch, outcomes):
    client = upstox.Upstox("fake-token")
    waits = []
    calls = []
    client.min_gap = 0
    iterator = iter(outcomes)

    def get(*args, **kwargs):
        calls.append(kwargs)
        item = next(iterator)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(client.s, "get", get)
    monkeypatch.setattr(upstox.time, "sleep", waits.append)
    return client, waits, calls


def test_transient_retry_after_cap_then_recovery(monkeypatch):
    client, waits, calls = mocked_client(monkeypatch, [
        requests.Timeout("private request detail"),
        Response(429, headers={"Retry-After": "99999"}),
        Response(503), Response(payload={"data": {"valid": 1}}),
    ])
    assert client._get("/read") == {"data": {"valid": 1}}
    assert waits == [1.5, 12, 6.0]
    assert len(calls) == 4


def test_retries_bounded_and_last_failure_no_sleep(monkeypatch):
    client, waits, calls = mocked_client(monkeypatch, [Response(500)] * 4)
    with pytest.raises(upstox.UpstoxError, match="HTTP 500"):
        client._get("/read", retries=100)
    assert waits == [1.5, 3, 6] and len(calls) == 4


@pytest.mark.parametrize("status", [400, 403, 404])
def test_permanent_error_does_not_leak_body_or_retry(monkeypatch, status):
    client, waits, calls = mocked_client(monkeypatch, [Response(status, text="secret diagnostic")])
    with pytest.raises(upstox.UpstoxError) as exc:
        client._get("/read")
    assert str(exc.value) == f"HTTP {status}"
    assert not waits and len(calls) == 1


def test_entitlement_and_auth_remain_fail_fast(monkeypatch):
    client, waits, calls = mocked_client(monkeypatch, [
        Response(400, text="UDAPI1149 private details"), Response(401)])
    with pytest.raises(upstox.PlusRequired):
        client._get("/read")
    with pytest.raises(upstox.UpstoxError, match="401"):
        client._get("/read")
    assert len(calls) == 2 and not waits


def test_malformed_json_and_network_errors_sanitized(monkeypatch):
    client, _, _ = mocked_client(monkeypatch, [
        Response(payload=ValueError("secret body")), requests.Timeout("secret URI")])
    with pytest.raises(upstox.UpstoxError, match="not valid JSON") as exc:
        client._get("/read")
    assert exc.value.__suppress_context__
    with pytest.raises(upstox.UpstoxError, match="network error") as exc:
        client._get("/read", retries=1)
    assert "secret" not in str(exc.value)


def test_stale_fallback_never_fresh_and_missing_does_not_raise():
    def broken():
        raise upstox.UpstoxError("private")
    fresh = read_source("provider", lambda: [1])
    assert fresh.available and not fresh.stale and fresh.fresh_data() == [1]
    stale = read_source("provider", broken, lambda: [2])
    assert stale.available and stale.stale and stale.source == "provider:cached"
    assert stale.data == [2] and stale.fresh_data() is None
    missing = read_source("provider", broken, broken)
    assert not missing.available and missing.stale and missing.fresh_data() is None


def test_bad_candles_fail_closed_and_duplicates_are_checked():
    row = ["2026-12-23T09:15:00+05:30", 10, 11, 9, 10, 100, 50]
    def payload(*rows):
        return {"data": {"candles": list(rows)}}
    valid = upstox.candles_df(payload(row, row))
    assert len(valid) == 1 and valid.iloc[0]["volume"] == 100
    with pytest.raises(upstox.UpstoxError, match="Conflicting duplicate"):
        upstox.candles_df(payload(row, [*row[:4], 11, *row[5:]]))
    with pytest.raises(upstox.UpstoxError, match="Invalid candle numeric"):
        upstox.candles_df(payload([*row[:5], "bad", 50]))
    with pytest.raises(upstox.UpstoxError, match="Invalid candle row"):
        upstox.candles_df(payload(row[:5]))
    assert upstox.candles_df(payload(row[:6])).iloc[0]["oi"] == 0


def test_retry_after_http_date_and_bad_values_are_bounded():
    from datetime import datetime, timezone, timedelta
    from email.utils import format_datetime
    later = format_datetime(datetime.now(timezone.utc) + timedelta(hours=1), usegmt=True)
    assert upstox.Upstox._retry_delay(0, Response(429, headers={"Retry-After": later})) == 12
    assert upstox.Upstox._retry_delay(1, Response(429, headers={"Retry-After": "NaN"})) == 3
    assert upstox.Upstox._retry_delay(1, Response(429, headers={"Retry-After": "invalid"})) == 3


def test_master_network_retry_uses_no_auth(monkeypatch, tmp_path):
    import gzip
    import json
    record = {"instrument_type": "FUT", "expiry": 1798675200000, "instrument_key": "sample"}
    response = Response()
    response.content = gzip.compress(json.dumps([record]).encode())
    client, waits, calls = mocked_client(monkeypatch, [Response(503), response])
    monkeypatch.setattr(upstox.config, "CACHE_DIR", tmp_path)
    assert client.master("NSE").iloc[0]["instrument_key"] == "sample"
    assert waits == [1.5] and len(calls) == 2
    assert all(call["headers"] is None for call in calls)


def test_total_retry_budget_stops_before_next_attempt(monkeypatch):
    client, waits, calls = mocked_client(monkeypatch, [Response(503), Response(503)])
    stamps = iter([0.0, 0.0, 0.0, 0.0, 0.1, 1.0])
    monkeypatch.setattr(upstox.time, "monotonic", lambda: next(stamps))
    with pytest.raises(upstox.UpstoxError):
        client._request("https://example.invalid", timeout=25, total_budget=1.0)
    assert len(calls) == 1 and not waits
    assert calls[0]["timeout"] <= 1
