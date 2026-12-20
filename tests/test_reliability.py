import pytest

from raking import journal, live, notify, store


def test_corrupt_state_fails_loudly(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{broken", encoding="utf-8")
    with pytest.raises(store.StoreCorrupt):
        store.load(p)
    assert (tmp_path / "s.bad").exists()


def test_missing_state_is_empty(tmp_path):
    assert store.load(tmp_path / "none.json") == {}


def test_retry_sends_failed_alert_once(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "signal_alert", lambda s: sent.append(s["k"]) or True)
    saved = {"a": {"k": "a", "sent_tg": False, "result": "OPEN", "tier": "Strong"},
             "b": {"k": "b", "sent_tg": False, "result": "OPEN", "tier": "Weak"},
             "c": {"k": "c", "sent_tg": True, "result": "OPEN"},
             "d": {"k": "d", "sent_tg": False, "result": "OPEN", "blocked": True}}
    assert live.retry_unsent(saved) == 1
    assert sent == ["a"] and saved["a"]["sent_tg"] is True
    assert live.retry_unsent(saved) == 0


def test_status_uses_recorded_delivery():
    base = {"index": "RELIANCE", "day": "2026-12-22", "tier": "Strong"}
    assert journal.status_of({**base, "sent_tg": True}) == "Sent"
    assert journal.status_of({**base, "sent_tg": False}) == "Not sent"
