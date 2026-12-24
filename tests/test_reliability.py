import pytest

from raking import journal, live, notify, store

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


TODAY = "2026-12-21"


def test_corrupt_state_fails_loudly(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{broken", encoding="utf-8")
    with pytest.raises(store.StoreCorrupt):
        store.load(p)
    assert list(tmp_path.glob("s.bad-*"))


def test_missing_state_is_empty(tmp_path):
    assert store.load(tmp_path / "none.json") == {}


def test_retry_sends_failed_alert_once(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "STORE", tmp_path / "s.json")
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
    assert journal.status_of({**base, "sent_tg": False, "tg_state": "failed"}) == "Failed"
    assert journal.status_of({**base, "sent_tg": False, "tg_state": "unconfirmed"}) == "Unconfirmed"
    assert journal.status_of({**base, "tier": "Weak", "sent_tg": None}) == "Not sent"
    assert journal.status_of({**base, "tg_state": "pending"}) == "Unconfirmed"                   # first send crashed: never "Sent"
    assert journal.status_of({**base, "sent_tg": False, "tg_state": "pending"}) == "Unconfirmed"  # a retry crashed


def test_non_object_state_is_corrupt(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("[1, 2]", encoding="utf-8")
    with pytest.raises(store.StoreCorrupt):
        store.load(p)


def test_failed_send_state_survives_restart_and_retries(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "STORE", tmp_path / "live.json")
    p = tmp_path / "s.json"
    saved = {"a": {"k": "a", "day": TODAY, "sent_tg": False, "result": "OPEN", "tier": "Strong"},
             "r": {"k": "r", "day": TODAY, "sent_tg": True, "result": "TP", "result_sent": False}}
    store.save(saved, p)
    again = store.load(p)                      # a new process reads the file
    monkeypatch.setattr(notify, "signal_alert", lambda s: True)
    monkeypatch.setattr(notify, "result_alert", lambda s: True)
    assert live.retry_unsent(again, today=TODAY) == 2
    assert again["a"]["sent_tg"] is True and again["r"]["result_sent"] is True


def test_failed_retry_stays_pending(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "STORE", tmp_path / "s.json")
    monkeypatch.setattr(notify, "signal_alert", lambda s: False)
    saved = {"a": {"k": "a", "day": TODAY, "sent_tg": False, "result": "OPEN", "tier": "Strong"}}
    assert live.retry_unsent(saved, today=TODAY) == 0 and saved["a"]["sent_tg"] is False


def test_old_signal_and_attempt_cap_not_retried(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "STORE", tmp_path / "s.json")
    calls = []
    monkeypatch.setattr(notify, "signal_alert", lambda s: calls.append(1) or False)
    saved = {"old": {"day": "2026-12-18", "sent_tg": False, "result": "OPEN"},
             "new": {"day": TODAY, "sent_tg": False, "result": "OPEN"}}
    for _ in range(5):
        live.retry_unsent(saved, today=TODAY)
    assert len(calls) == live.RETRY_MAX and saved["new"]["sig_tries"] == live.RETRY_MAX


def test_weak_tier_is_skipped_not_failed(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "STORE", tmp_path / "s.json")
    monkeypatch.setattr(notify, "signal_alert", lambda s: True)
    s = {"index": "RELIANCE", "day": TODAY, "tier": "Weak", "sent_tg": None}
    assert journal.status_of(s) == "Not sent"
    assert live.retry_unsent({"w": {**s, "result": "OPEN"}}, today=TODAY) == 0


def test_signal_and_result_retries_have_separate_budgets(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "STORE", tmp_path / "s.json")
    monkeypatch.setattr(notify, "signal_alert", lambda s: False)
    monkeypatch.setattr(notify, "result_alert", lambda s: True)
    saved = {"a": {"day": TODAY, "sent_tg": False, "result": "OPEN"}}
    for _ in range(live.RETRY_MAX + 1):
        live.retry_unsent(saved, today=TODAY)
    assert saved["a"]["sig_tries"] == live.RETRY_MAX
    saved["a"].update(result="TP", result_sent=False)     # the trade closes: the result alert has its own budget
    live.retry_unsent(saved, today=TODAY)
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
    monkeypatch.setattr(store, "STORE", tmp_path / "other.json")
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


def test_write_ahead_pending_is_on_disk_before_send(tmp_path, monkeypatch):
    path = tmp_path / "s.json"
    monkeypatch.setattr(store, "STORE", path)
    seen = {}

    def fake(s):
        seen["on_disk"] = store.load(path)["a"]["tg_state"]    # what a crash right now would leave behind
        return True
    monkeypatch.setattr(notify, "signal_alert", fake)
    rec = {"day": TODAY, "tier": "Strong", "result": "OPEN"}
    assert live._deliver({"a": rec}, rec, "signal") is True
    assert seen["on_disk"] == "pending" and rec["tg_state"] == "sent" and rec["sent_tg"] is True


def test_outcome_states_and_repeat_marker(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "STORE", tmp_path / "s.json")
    texts = []
    monkeypatch.setattr(notify, "_creds", lambda: ("tok", "1"))

    class R:
        ok = True
        status_code = 200
    monkeypatch.setattr(notify.requests, "post", lambda url, json=None, timeout=0: texts.append(json["text"]) or R())
    notify.send("hello")
    assert notify.OUTCOME["last"] == "ok" and texts[-1] == "hello"
    with notify.repeating():
        notify.send("hello")
    assert texts[-1].startswith("\U0001f501") and notify.OUTCOME["last"] == "ok"

    def boom(*a, **k):
        raise notify.requests.RequestException("timeout")
    monkeypatch.setattr(notify.requests, "post", boom)
    assert notify.send("x") is False and notify.OUTCOME["last"] == "unknown"


def test_crash_left_pending_is_retried_as_repeat(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "STORE", tmp_path / "s.json")
    marks = []
    def fake(s):
        marks.append(notify._REPEAT["on"])
        return True
    monkeypatch.setattr(notify, "signal_alert", fake)
    saved = {"a": {"day": TODAY, "tier": "Strong", "result": "OPEN", "tg_state": "pending"}}   # process died mid-send
    assert live.retry_unsent(saved, today=TODAY) == 1
    assert marks == [True] and saved["a"]["tg_state"] == "sent"


def test_rejected_send_is_retried_without_repeat_marker(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "STORE", tmp_path / "s.json")
    marks = []
    monkeypatch.setattr(notify, "signal_alert", lambda s: marks.append(notify._REPEAT["on"]) or True)
    saved = {"a": {"day": TODAY, "tier": "Strong", "result": "OPEN", "sent_tg": False, "tg_state": "failed"}}
    live.retry_unsent(saved, today=TODAY)
    assert marks == [False]


def test_filters_page_splits_by_rules_version():
    import pandas as pd
    rows = []
    for i in range(3):
        for status, ver, pnl in (("Sent", "v2", 100.0), ("Blocked", "v2", -50.0), ("Blocked", "before versioning", -80.0)):
            rows.append(dict(seg="Index", day="2026-12-2%d" % i, time="", name="n", tier="", side="CE", entry=1, exit=1,
                             result="TP" if pnl > 0 else "SL", r=1.0 if pnl > 0 else -1.0, pnl=pnl, note="", status=status,
                             reason="Quality grade" if status == "Blocked" else "", detail="", rules=ver))
    page = journal.filters_page(pd.DataFrame(rows))
    assert "same rules version" in page and "v2" in page and "before versioning" in page and "thin" in page


def test_empty_side_is_thin_not_ok():
    import pandas as pd
    rows = [dict(seg="Index", day="2026-12-%02d" % (i % 28 + 1), time="", name="n", tier="", side="CE", entry=1, exit=1,
                 result="SL", r=-1.0, pnl=-50.0, note="", status="Blocked", reason="Quality grade", detail="", rules="v9")
            for i in range(50)]                       # 50 blocked, 0 sent
    page = journal.filters_page(pd.DataFrame(rows))
    row = page[page.index("<b>v9</b>"):]
    row = row[:row.index("</tr>")]
    assert "thin" in row and ">ok<" not in row


def _rows(n_days, per_day, status, r, ver):
    return [dict(seg="Index", day="2026-11-%02d" % (d + 1), time="", name="n", tier="", side="CE", entry=1, exit=1,
                 result="TP" if r > 0 else "SL", r=r, pnl=r * 100.0, note="", status=status,
                 reason="Quality grade" if status == "Blocked" else "", detail="", rules=ver)
            for d in range(n_days) for _ in range(per_day)]


def test_mixed_rules_label_and_bootstrap_range():
    import pandas as pd
    rows = _rows(20, 3, "Sent", 1.0, "before versioning") + _rows(20, 3, "Blocked", -1.0, "before versioning")
    page = journal.filters_page(pd.DataFrame(rows))
    assert "mixed rules, not comparable" in page and "mixed rules</span>" in page
    assert "+2.00R [" in page                       # difference with its range
    ci = journal._boot_diff(pd.DataFrame(_rows(20, 3, "Sent", 1.0, "v")), pd.DataFrame(_rows(20, 3, "Blocked", -1.0, "v")))
    assert ci is not None and ci[0] > 0


def test_evidence_label_needs_100_per_side_over_30_days():
    import pandas as pd
    few = pd.DataFrame(_rows(20, 6, "Sent", 1.0, "v1") + _rows(20, 6, "Blocked", -1.0, "v1"))      # 120 per side, 20 days
    assert ">evidence<" not in journal.filters_page(few) and "building" in journal.filters_page(few)
    many = pd.DataFrame(_rows(30, 4, "Sent", 1.0, "v1") + _rows(30, 4, "Blocked", -1.0, "v1"))      # 120 per side, 30 days
    assert ">evidence<" in journal.filters_page(many)


def test_delivery_problems_are_shown_separately_from_weak():
    import pandas as pd
    df = pd.DataFrame(_rows(3, 1, "Failed", 1.0, "v1") + _rows(2, 1, "Not sent", -1.0, "v1") + _rows(2, 1, "Sent", 1.0, "v1"))
    page = journal.trades_page(df)
    assert "Telegram not delivered" in page and "Weak, not sent" in page
    assert "Telegram not delivered" in journal.filters_page(df)
    assert "Skipped (5)" in page          # 3 failed + 2 Weak: the button count matches the rows shown


def test_total_sends_are_one_plus_retry_max(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "STORE", tmp_path / "s.json")
    calls = []
    monkeypatch.setattr(notify, "signal_alert", lambda s: calls.append(1) or False)
    monkeypatch.setattr(notify, "result_alert", lambda s: calls.append(2) or False)
    sig = {"day": TODAY, "tier": "Strong", "result": "OPEN"}
    saved = {"a": sig}
    live._deliver(saved, sig, "signal")                    # the first send
    for _ in range(live.RETRY_MAX + 3):                    # restarts between attempts: reload from disk each time
        saved = store.load(tmp_path / "s.json") if (tmp_path / "s.json").exists() else saved
        live.retry_unsent(saved, today=TODAY)
        store.save(saved, tmp_path / "s.json")
    assert calls.count(1) == 1 + live.RETRY_MAX
    res = {"day": TODAY, "result": "TP", "result_sent": False}
    saved = {"b": res}
    for _ in range(live.RETRY_MAX + 3):
        live.retry_unsent(saved, today=TODAY)
    assert calls.count(2) == live.RETRY_MAX



def _increment_state_in_process(path: str, count: int):
    from pathlib import Path
    from raking import store
    target = Path(path)
    for _ in range(count):
        with store.locked(target):
            data = store.load(target)
            data["count"] = data.get("count", 0) + 1
            store.save(data, target)


def test_state_read_modify_write_is_process_serialized(tmp_path):
    import multiprocessing

    path = tmp_path / "shared.json"
    store.save({"count": 0}, path)
    workers = [multiprocessing.Process(target=_increment_state_in_process, args=(str(path), 30))
               for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=15)
        assert not worker.is_alive()
        assert worker.exitcode == 0
    assert store.load(path)["count"] == 60
    assert not list(tmp_path.glob(".*.tmp"))


def test_failed_atomic_save_keeps_previous_state(tmp_path):
    path = tmp_path / "safe.json"
    store.save({"version": 1}, path)
    with pytest.raises(TypeError):
        store.save({"bad": object()}, path)
    assert store.load(path) == {"version": 1}
    assert not list(tmp_path.glob(".*.tmp"))



def test_fast_exits_uses_bounded_state_lock(monkeypatch, capsys):
    from contextlib import contextmanager

    @contextmanager
    def busy_lock(path=None, timeout=None):
        assert timeout == 0.25
        raise store.LockTimeout("busy")
        yield

    monkeypatch.setattr(store, "locked", busy_lock)
    assert live.fast_exits() == []
    assert "fast_exits skipped: state lock busy" in capsys.readouterr().err


def test_locked_timeout_is_bounded(tmp_path):
    import threading
    import time

    entered = threading.Event()
    release = threading.Event()

    def holder():
        with store.locked(tmp_path / "bounded.json"):
            entered.set()
            release.wait(2)

    worker = threading.Thread(target=holder)
    worker.start()
    assert entered.wait(1)
    started = time.monotonic()
    try:
        with pytest.raises(TimeoutError):
            with store.locked(tmp_path / "bounded.json", timeout=0.05):
                pass
        assert time.monotonic() - started < 0.5
    finally:
        release.set()
        worker.join(timeout=1)


def test_serialized_does_not_swallow_body_timeout(tmp_path):
    @store.serialized(path_resolver=lambda args, kwargs: tmp_path / "body.json",
                      timeout=0.25, on_timeout=lambda: [])
    def provider_call():
        raise TimeoutError("provider I/O")

    with pytest.raises(TimeoutError, match="provider I/O"):
        provider_call()


def test_state_lock_requires_fcntl(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "fcntl", None)
    with pytest.raises(RuntimeError, match="fcntl is required"):
        store.save({"count": 1}, tmp_path / "unsupported.json")
    assert not (tmp_path / "unsupported.json").exists()
def test_result_alert_delivery_status_is_separate_and_legacy_safe():
    base = {"result": "TP", "result_sent": False}
    assert journal.result_delivery_status({**base, "result_state": "sent"}) == "sent"
    assert journal.result_delivery_status({**base, "result_state": "pending"}) == "pending"
    assert journal.result_delivery_status({**base, "result_state": "failed"}) == "failed"
    assert journal.result_delivery_status({**base, "result_state": "unconfirmed"}) == "unconfirmed"
    assert journal.result_delivery_status(base) == "legacy-unknown"
    assert journal.result_delivery_status({"result": "OPEN"}) is None
    assert journal.result_delivery_status({"result": "SL", "result_sent": True}) == "sent"
