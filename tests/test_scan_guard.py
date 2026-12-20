import json

import pandas as pd

import scan_guard
from raking import config, holidays, notify


def run(monkeypatch, tmp_path, now, updated):
    (tmp_path / "live_state.json").write_text(json.dumps({"updated": updated}))
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(pd.Timestamp, "now", classmethod(lambda cls, tz=None: pd.Timestamp(now, tz=tz)))
    monkeypatch.setattr(holidays, "closed", lambda *a, **k: None)
    sent, ran = [], []
    monkeypatch.setattr(notify, "send", lambda m: sent.append(m) or True)
    monkeypatch.setattr(scan_guard.subprocess, "run", lambda *a, **k: ran.append(a[0]) or type("R", (), {"stdout": ""})())
    scan_guard.main()
    return sent, ran


def test_stale_alerts_and_restarts(monkeypatch, tmp_path):
    sent, ran = run(monkeypatch, tmp_path, "2026-12-21 11:00", "2026-12-21 10:40:00")
    assert sent and "STALLED" in sent[0] and any("workflow" in r for r in ran)


def test_fresh_or_closed_is_silent(monkeypatch, tmp_path):
    assert run(monkeypatch, tmp_path, "2026-12-21 11:00", "2026-12-21 10:57:00")[0] == []
    assert run(monkeypatch, tmp_path, "2026-12-21 16:30", "2026-12-21 10:00:00")[0] == []
    assert run(monkeypatch, tmp_path, "2026-12-20 11:00", "2026-12-20 09:00:00")[0] == []   # Sunday
