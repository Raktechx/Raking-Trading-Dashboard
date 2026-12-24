"""Shadow journal never calls live strategy, broker or alert paths."""
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from raking import shadow

HASH = "a" * 64
COST = "b" * 64


@pytest.fixture
def journal(tmp_path, monkeypatch):
    path = tmp_path / "shadow.jsonl"
    clock = [datetime(2026, 12, 21, 8, tzinfo=shadow.IST)]
    monkeypatch.setattr(shadow, "_now", lambda: clock[0])
    assert shadow.register_variant(path, variant="or-study", family="opening_range", spec_sha256=HASH)
    return path, clock


def session(path, clock, **overrides):
    now = clock[0]
    kwargs = dict(variant="or-study", event="session", observed_at=now.isoformat(),
                  session=now.date().isoformat(), source="observed_session_report", source_sha256=HASH)
    return shadow.append_observed(path, **(kwargs | overrides))


def trade(path, clock, i, **overrides):
    now = clock[0]
    kwargs = dict(variant="or-study", event="closed_trade", observed_at=now.isoformat(),
                  session=now.date().isoformat(), source="observed_market_bars", source_sha256=HASH,
                  trade_id=f"{i:064x}", net_pnl={"0": 120, "0.5": 100, "1": 80},
                  cost_evidence_sha256=COST)
    return shadow.append_observed(path, **(kwargs | overrides))


def test_registration_and_session_replay_conflict(journal):
    path, clock = journal
    assert not shadow.register_variant(path, variant="or-study", family="opening_range", spec_sha256=HASH)
    with pytest.raises(shadow.ShadowError):
        shadow.register_variant(path, variant="or-study", family="opening_range", spec_sha256=COST)
    clock[0] = clock[0].replace(hour=16)
    assert session(path, clock)
    before = path.read_bytes()
    assert not session(path, clock)
    with pytest.raises(shadow.ShadowError):
        session(path, clock, source_sha256=COST)
    assert path.read_bytes() == before


def test_future_backfill_unregistered_and_weekend_blocked(journal):
    path, clock = journal
    clock[0] = clock[0].replace(hour=16)
    with pytest.raises(shadow.ShadowError):
        session(path, clock, observed_at=(clock[0] + timedelta(minutes=1)).isoformat())
    with pytest.raises(shadow.ShadowError):
        session(path, clock, variant="unregistered")
    clock[0] += timedelta(days=1)
    with pytest.raises(shadow.ShadowError):
        session(path, clock, observed_at=(clock[0] - timedelta(days=1)).isoformat(),
                session=(clock[0] - timedelta(days=1)).date().isoformat())
    clock[0] += timedelta(days=4)  # Saturday
    with pytest.raises(shadow.ShadowError):
        session(path, clock)


def test_after_open_registration_cannot_count_same_day(journal):
    path, clock = journal
    clock[0] = clock[0].replace(hour=10)
    assert shadow.register_variant(path, variant="late", family="swing", spec_sha256=HASH)
    clock[0] = clock[0].replace(hour=16)
    with pytest.raises(shadow.ShadowError, match="before the observed session"):
        session(path, clock, variant="late")


def test_insufficient_or_missing_net_evidence(journal):
    path, clock = journal
    clock[0] = clock[0].replace(hour=16)
    assert session(path, clock)
    assert trade(path, clock, 0, net_pnl={"0": None, "0.5": None, "1": None},
                 cost_evidence_sha256=None)
    report = shadow.review_readiness(path, "or-study")
    assert report["observed_sessions"] == 1 and report["closed_observations"] == 1
    assert not report["ready_for_independent_review"]
    assert "incomplete net evidence" in report["reasons"]
    assert report["promotion"] == "never_automatic"
    with pytest.raises(shadow.ShadowError):
        trade(path, clock, 1, cost_evidence_sha256=None)
    with pytest.raises(shadow.ShadowError):
        trade(path, clock, 1, net_pnl={"0": float("nan"), "0.5": None, "1": None})
    with pytest.raises(shadow.ShadowError, match="not improve"):
        trade(path, clock, 1, net_pnl={"0": 10, "0.5": 20, "1": 30})


def test_complete_prospective_coverage_screen_never_promotes(journal):
    path, clock = journal
    clock[0] = clock[0].replace(hour=16)
    for day in range(10):
        assert session(path, clock)
        assert trade(path, clock, day * 2)
        assert trade(path, clock, day * 2 + 1)
        if day < 9:
            clock[0] += timedelta(days=1)
            while clock[0].weekday() >= 5:
                clock[0] += timedelta(days=1)
    report = shadow.review_readiness(path, "or-study")
    assert report["observed_sessions"] == 10 and report["closed_observations"] == 20
    assert report["ready_for_independent_review"]
    assert report["promotion"] == "never_automatic"
    assert report["day_block_95_lower_net_per_session"] == {"0": 240, "0.5": 200, "1": 160}


def test_negative_lower_bound_blocks_review(journal):
    path, clock = journal
    clock[0] = clock[0].replace(hour=16)
    for day in range(10):
        assert session(path, clock)
        for i in range(2):
            assert trade(path, clock, day * 2 + i, net_pnl={"0": 10, "0.5": 0, "1": -1})
        if day < 9:
            clock[0] += timedelta(days=1)
            while clock[0].weekday() >= 5:
                clock[0] += timedelta(days=1)
    report = shadow.review_readiness(path, "or-study")
    assert not report["ready_for_independent_review"]
    assert "day-block 95% lower bound not positive at every slippage case" in report["reasons"]


def test_corrupt_and_busy_journal_fail_closed(journal):
    path, clock = journal
    clock[0] = clock[0].replace(hour=16)
    lock = Path(str(path) + ".lock")
    lock.mkdir()
    with pytest.raises(shadow.ShadowError, match="busy"):
        session(path, clock)
    lock.rmdir()
    path.write_bytes(path.read_bytes() + b"{")
    original = path.read_bytes()
    with pytest.raises(shadow.ShadowError, match="Incomplete"):
        session(path, clock)
    assert path.read_bytes() == original
