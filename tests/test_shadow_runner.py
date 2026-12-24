from datetime import datetime, timedelta
import json

import pytest

from raking import shadow, shadow_runner

HASH = "a" * 64
COST = "b" * 64


@pytest.fixture
def day(tmp_path, monkeypatch):
    journal = tmp_path / "shadow.jsonl"
    clock = [datetime(2026, 12, 21, 8, tzinfo=shadow.IST)]
    monkeypatch.setattr(shadow, "_now", lambda: clock[0])
    shadow.register_variant(journal, variant="trial", family="opening_range", spec_sha256=HASH)
    clock[0] = clock[0].replace(hour=16)
    return journal, clock, tmp_path / "source.json"


def source(day, expected=1, **overrides):
    _, clock, path = day
    now = clock[0]
    trade = {"shadow_trade_id": "c" * 64, "shadow_observed_at": now.replace(hour=12).isoformat(),
             "shadow_source": "observed_market_bars", "shadow_source_sha256": HASH,
             "shadow_net_pnl": {"0": None, "0.5": None, "1": None}, "shadow_cost_evidence_sha256": None}
    payload = {"schema_version": 1, "shadow_variant": "trial", "shadow_spec_sha256": HASH,
               "shadow_session": now.date().isoformat(), "shadow_report_observed_at": now.isoformat(),
               "shadow_expected_closed": expected, "shadow_observations": [trade]}
    path.write_text(json.dumps(payload | overrides))


def test_same_day_complete_source_and_replay(day):
    path, _, src = day
    source(day)
    first = shadow_runner.run_daily(path, "trial", src)
    assert first["journal_rows_appended"] == 3 and first["coverage"] == "complete"
    before = path.read_bytes()
    assert shadow_runner.run_daily(path, "trial", src)["journal_rows_appended"] == 0
    assert path.read_bytes() == before
    review = shadow.review_readiness(path, "trial")
    assert review["observed_sessions"] == 1 and review["closed_observations"] == 1
    assert "incomplete net evidence" in review["reasons"]


def test_partial_source_no_session_and_missing_input_unknown(day):
    path, _, src = day
    missing = shadow_runner.run_daily(path, "trial", None)
    assert missing["coverage"] == "unobserved" and missing["unobserved"] is None
    assert shadow_runner.run_daily(path, "trial", None)["journal_rows_appended"] == 0
    assert shadow.review_readiness(path, "trial")["observed_sessions"] == 0
    source(day, expected=2)
    partial = shadow_runner.run_daily(path, "trial", src)
    assert partial["coverage"] == "partial" and partial["unobserved"] == 1
    assert shadow.review_readiness(path, "trial")["observed_sessions"] == 0
    assert shadow.review_readiness(path, "trial")["closed_observations"] == 1


def test_actual_complete_zero_trade_report_is_a_session(day):
    path, _, src = day
    source(day, expected=0, shadow_observations=[])
    assert shadow_runner.run_daily(path, "trial", src)["observed"] == 0
    assert shadow.review_readiness(path, "trial")["observed_sessions"] == 1


def test_no_old_future_duplicate_unknown_fields_or_wrong_spec_writes(day):
    path, clock, src = day
    now = clock[0]
    before = path.read_bytes()
    for kwargs in [
        {"shadow_session": (now.date() - timedelta(days=1)).isoformat()},
        {"shadow_report_observed_at": (now + timedelta(hours=1)).isoformat()},
        {"shadow_spec_sha256": COST},
        {"unexpected": "private"},
        {"shadow_variant": "other"},
    ]:
        source(day, **kwargs)
        with pytest.raises(shadow.ShadowError):
            shadow_runner.run_daily(path, "trial", src)
        assert path.read_bytes() == before
    source(day)
    data = json.loads(src.read_text())
    data["shadow_expected_closed"] = 2
    data["shadow_observations"] *= 2
    src.write_text(json.dumps(data))
    with pytest.raises(shadow.ShadowError, match="Duplicate"):
        shadow_runner.run_daily(path, "trial", src)
    assert path.read_bytes() == before


def test_invalid_late_batch_never_partially_appends(day):
    path, _, src = day
    source(day)
    data = json.loads(src.read_text())
    second = data["shadow_observations"][0].copy()
    second["shadow_trade_id"] = "d" * 64
    second["shadow_cost_evidence_sha256"] = None
    second["shadow_net_pnl"] = {"0": 10, "0.5": 5, "1": 1}
    data["shadow_expected_closed"] = 2
    data["shadow_observations"].append(second)
    src.write_text(json.dumps(data))
    before = path.read_bytes()
    with pytest.raises(shadow.ShadowError, match="cost evidence"):
        shadow_runner.run_daily(path, "trial", src)
    assert path.read_bytes() == before


def test_runner_does_not_register_or_allow_incomplete_day_close(day):
    path, clock, src = day
    with pytest.raises(shadow.ShadowError):
        shadow_runner.run_daily(path, "unregistered", None)
    clock[0] = clock[0].replace(hour=13)
    source(day)
    before = path.read_bytes()
    with pytest.raises(shadow.ShadowError, match="day-close"):
        shadow_runner.run_daily(path, "trial", src)
    assert path.read_bytes() == before
