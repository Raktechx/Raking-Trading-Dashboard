"""Delivery-only regressions; no real alerts, credentials or market APIs."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from raking import live, notify, store


@pytest.fixture
def clock(monkeypatch, tmp_path):
    now = [datetime(2026, 12, 22, 10, tzinfo=ZoneInfo("Asia/Kolkata"))]
    monkeypatch.setattr(store, "STORE", tmp_path / "signals.json")
    monkeypatch.setattr(live, "now_ist", lambda: now[0])
    return now


def record(ident="a", **kwargs):
    return dict(id=ident, day="2026-12-22", index="NIFTY", strategy_id="explicit-A",
                result="OPEN", **kwargs)


def test_confirmed_persisted_immediately_and_duplicate_refused(clock, monkeypatch):
    calls = []
    monkeypatch.setattr(notify, "signal_alert", lambda s: calls.append(s["id"]) or True)
    saved = {"a": record()}
    assert live._deliver(saved, saved["a"], "signal")
    fresh = store.load()
    assert fresh["a"]["sent_tg"] is True and fresh["a"]["tg_state"] == "sent"
    assert not live._deliver(fresh, fresh["a"], "signal")
    assert not live._deliver(fresh, record(), "signal")
    assert live.retry_unsent(fresh) == 0 and calls == ["a"]


def test_cooldown_persists_and_never_blocks_new_signal(clock, monkeypatch):
    calls = []
    monkeypatch.setattr(notify, "signal_alert", lambda s: calls.append(s["id"]) or False)
    saved = {"a": record(), "b": record("b")}
    assert not live._deliver(saved, saved["a"], "signal")
    assert not live._deliver(saved, saved["b"], "signal")
    saved = store.load()
    assert live.retry_unsent(saved) == 0
    assert calls == ["a", "b"] and "sig_tries" not in saved["a"]
    assert store.load()["a"]["signal_retry_deferred"] == "delivery cooldown"
    clock[0] += timedelta(seconds=live.RETRY_COOLDOWN_SECONDS)
    assert live.retry_unsent(saved) == 0
    assert calls == ["a", "b", "a"] and saved["a"]["sig_tries"] == 1
    assert "sig_tries" not in saved["b"]
    clock[0] += timedelta(seconds=live.RETRY_COOLDOWN_SECONDS)
    assert live.retry_unsent(saved) == 0
    # First retry failed persistently, but the oldest peer gets the next window.
    assert calls[-1] == "b"
    assert saved["a"]["sig_tries"] == saved["b"]["sig_tries"] == 1


def test_independent_strategy_and_result_retries(clock, monkeypatch):
    calls = []
    monkeypatch.setattr(notify, "signal_alert", lambda s: calls.append(("s", s["id"])) or False)
    monkeypatch.setattr(notify, "result_alert", lambda s: calls.append(("r", s["id"])) or True)
    a, b, c = record(), record("b"), record("c")
    b["strategy_id"] = "explicit-B"
    c.pop("strategy_id")
    for s in (a, b, c):
        s["sent_tg"] = False
    saved = {s["id"]: s for s in (a, b, c)}
    assert live.retry_unsent(saved) == 0
    assert calls == [("s", "a"), ("s", "b"), ("s", "c")]
    a.update(result="TP", result_sent=False)
    assert live.retry_unsent(saved) == 1
    assert calls[-1] == ("r", "a") and a["res_tries"] == 1


def test_formatter_exception_does_not_stop_other_alerts_or_leak(clock, monkeypatch, capsys):
    calls = []
    def send(s):
        if s["id"] == "a":
            raise ValueError("PRIVATE-TOKEN")
        calls.append(s["id"])
        return True
    monkeypatch.setattr(notify, "signal_alert", send)
    a, b = record(), record("b")
    a["sent_tg"] = b["sent_tg"] = False
    b["index"] = "BANKNIFTY"
    saved = {"a": a, "b": b}
    assert live.retry_unsent(saved) == 1
    assert calls == ["b"]
    assert store.load()["a"]["tg_state"] == "unconfirmed"
    assert "PRIVATE-TOKEN" not in capsys.readouterr().err


def test_prewrite_failure_never_sends(clock, monkeypatch):
    calls = []
    monkeypatch.setattr(notify, "signal_alert", lambda s: calls.append(s["id"]) or True)
    def fail(_):
        raise OSError("private")
    monkeypatch.setattr(store, "save", fail)
    a = record()
    assert not live._deliver({"a": a}, a, "signal")
    assert not calls and a["tg_state"] == "failed"


def test_closed_old_blocked_weak_and_malformed_budget_never_retry(clock, monkeypatch):
    calls = []
    monkeypatch.setattr(notify, "signal_alert", lambda s: calls.append(s["id"]) or True)
    saved = {i: record(i, sent_tg=False) for i in ("closed", "old", "blocked", "weak", "bad")}
    saved["closed"]["result"] = "TP"
    saved["old"]["day"] = "2026-12-21"
    saved["blocked"]["blocked"] = True
    saved["weak"]["tier"] = "Weak"
    saved["bad"]["sig_tries"] = "not-a-number"
    assert live.retry_unsent(saved) == 0
    assert calls == [] and saved["weak"]["sent_tg"] is None
    assert saved["weak"]["tg_state"] == "skipped"
