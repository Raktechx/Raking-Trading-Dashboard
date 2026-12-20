import pytest

from raking import journal, live, notify, store

TODAY = "2026-12-21"


def test_corrupt_state_fails_loudly(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{broken", encoding="utf-8")
    with pytest.raises(store.StoreCorrupt):
        store.load(p)
    assert list(tmp_path.glob("s.bad-*"))


def test_missing_state_is_empty(tmp_path):
    assert store.load(tmp_path / "none.json") == {}


def test_retry_sends_failed_alert_once(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "signal_alert", lambda s: sent.append(s["k"]) or True)
    saved = {"a": {"k": "a", "day": TODAY, "sent_tg": False, "result": "OPEN", "tier": "Strong"},
             "b": {"k": "b", "day": TODAY, "sent_tg": None, "result": "OPEN", "tier": "Weak"},
             "c": {"k": "c", "sent_tg": True, "result": "OPEN"},
             "d": {"k": "d", "day": TODAY, "sent_tg": False, "result": "OPEN", "blocked": True}}
    assert live.retry_unsent(saved, today=TODAY) == 1
    assert sent == ["a"] and saved["a"]["sent_tg"] is True
    assert live.retry_unsent(saved, today=TODAY) == 0


def test_status_uses_recorded_delivery():
    base = {"index": "RELIANCE", "day": "2026-12-22", "tier": "Strong"}
    assert journal.status_of({**base, "sent_tg": True}) == "Sent"
    assert journal.status_of({**base, "sent_tg": False}) == "Not sent"


def test_non_object_state_is_corrupt(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(store.StoreCorrupt):
        store.load(p)


def test_failed_send_state_survives_restart_and_retries(tmp_path, monkeypatch):
    p = tmp_path / "s.json"
    saved = {"a": {"k": "a", "day": TODAY, "sent_tg": False, "result": "OPEN", "tier": "Strong"},
             "r": {"k": "r", "day": TODAY, "sent_tg": True, "result": "TP", "result_sent": False}}
    store.save(saved, p)
    again = store.load(p)                      # a new process reads the file
    monkeypatch.setattr(notify, "signal_alert", lambda s: True)
    monkeypatch.setattr(notify, "result_alert", lambda s: True)
    assert live.retry_unsent(again, today=TODAY) == 2
    assert again["a"]["sent_tg"] is True and again["r"]["result_sent"] is True


def test_failed_retry_stays_pending(monkeypatch):
    monkeypatch.setattr(notify, "signal_alert", lambda s: False)
    saved = {"a": {"k": "a", "day": TODAY, "sent_tg": False, "result": "OPEN", "tier": "Strong"}}
    assert live.retry_unsent(saved, today=TODAY) == 0 and saved["a"]["sent_tg"] is False


def test_old_signal_and_attempt_cap_not_retried(monkeypatch):
    calls = []
    monkeypatch.setattr(notify, "signal_alert", lambda s: calls.append(1) or False)
    saved = {"old": {"day": "2026-12-18", "sent_tg": False, "result": "OPEN"},
             "new": {"day": TODAY, "sent_tg": False, "result": "OPEN"}}
    for _ in range(5):
        live.retry_unsent(saved, today=TODAY)
    assert len(calls) == live.RETRY_MAX and saved["new"]["sig_tries"] == live.RETRY_MAX


def test_weak_tier_is_skipped_not_failed(monkeypatch):
    monkeypatch.setattr(notify, "signal_alert", lambda s: True)
    s = {"index": "RELIANCE", "day": TODAY, "tier": "Weak", "sent_tg": None}
    assert journal.status_of(s) == "Not sent"
    assert live.retry_unsent({"w": {**s, "result": "OPEN"}}, today=TODAY) == 0


def test_signal_and_result_retries_have_separate_budgets(monkeypatch):
    monkeypatch.setattr(notify, "signal_alert", lambda s: False)
    monkeypatch.setattr(notify, "result_alert", lambda s: True)
    saved = {"a": {"day": TODAY, "sent_tg": False, "result": "TP", "result_sent": False}}
    for _ in range(live.RETRY_MAX + 1):
        live.retry_unsent(saved, today=TODAY)
    assert saved["a"]["sig_tries"] == live.RETRY_MAX
    assert saved["a"]["result_sent"] is True and saved["a"]["res_tries"] == 1


def test_unreadable_bytes_are_corrupt(tmp_path):
    p = tmp_path / "s.json"
    p.write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(store.StoreCorrupt):
        store.load(p)
    assert list(tmp_path.glob("s.bad-*"))


def test_scan_saves_after_retry():
    import inspect
    src = inspect.getsource(live.scan)
    assert src.index("retry_unsent(saved") < src.index("store.save(saved, spath)")


def test_retry_state_persists_across_processes(tmp_path, monkeypatch):
    p = tmp_path / "s.json"
    store.save({"a": {"day": TODAY, "sent_tg": False, "result": "OPEN"}}, p)
    monkeypatch.setattr(notify, "signal_alert", lambda s: False)
    first = store.load(p)                       # process 1: retry fails, state is saved
    live.retry_unsent(first, today=TODAY)
    store.save(first, p)
    second = store.load(p)                      # process 2 sees the attempt count
    assert second["a"]["sig_tries"] == 1 and second["a"]["sent_tg"] is False
    monkeypatch.setattr(notify, "signal_alert", lambda s: True)
    live.retry_unsent(second, today=TODAY)
    store.save(second, p)
    assert store.load(p)["a"]["sent_tg"] is True
