"""Regression tests for the documented alert retry budget (no network)."""
import pytest

from raking import live

@pytest.fixture(autouse=True)
def delivery_retry_clock(monkeypatch):
    """Advance past the production cooldown on every delivery-clock read."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    now = datetime(2026, 12, 21, 10, tzinfo=ZoneInfo("Asia/Kolkata"))

    def tick():
        nonlocal now
        now += timedelta(seconds=live.RETRY_COOLDOWN_SECONDS + 1)
        return now

    monkeypatch.setattr(live, "now_ist", tick)



@pytest.mark.parametrize("kind,result,tries,state,sent", [
    ("signal", "OPEN", "sig_tries", "tg_state", "sent_tg"),
    ("result", "TP", "res_tries", "result_state", "result_sent"),
])
def test_retry_budget_is_three_after_initial_send(monkeypatch, kind, result, tries, state, sent):
    calls = []

    def fail(record):
        calls.append(record.copy())
        monkeypatch.setitem(live.notify.OUTCOME, "last", "unknown")
        return False

    monkeypatch.setattr(live.store, "save", lambda saved: None)
    monkeypatch.setattr(live.notify, "wants_signal_alert", lambda record: True)
    monkeypatch.setattr(live.notify, "signal_alert", fail)
    monkeypatch.setattr(live.notify, "result_alert", fail)
    record = {"day": "2026-12-22", "result": result}
    saved = {"id": record}

    # Initial delivery is separate from the retry budget.
    assert not live._deliver(saved, record, kind)
    assert len(calls) == 1
    for _ in range(live.RETRY_MAX + 2):
        assert live.retry_unsent(saved, today="2026-12-22") == 0
    assert len(calls) == 1 + live.RETRY_MAX
    assert record[tries] == live.RETRY_MAX
    assert record[state] == "unconfirmed"
    assert record[sent] is False


@pytest.mark.parametrize("kind,result,sent", [
    ("signal", "OPEN", "sent_tg"),
    ("result", "TP", "result_sent"),
])
def test_successful_delivery_never_retries(monkeypatch, kind, result, sent):
    calls = []

    def success(record):
        calls.append(record.copy())
        monkeypatch.setitem(live.notify.OUTCOME, "last", "ok")
        return True

    monkeypatch.setattr(live.store, "save", lambda saved: None)
    monkeypatch.setattr(live.notify, "wants_signal_alert", lambda record: True)
    monkeypatch.setattr(live.notify, "signal_alert", success)
    monkeypatch.setattr(live.notify, "result_alert", success)
    record = {"day": "2026-12-22", "result": result}
    saved = {"id": record}
    assert live._deliver(saved, record, kind)
    assert record[sent] is True
    assert live.retry_unsent(saved, today="2026-12-22") == 0
    assert len(calls) == 1
