from __future__ import annotations

import hashlib
import json
import multiprocessing
from pathlib import Path

import pytest

from raking.observation_ledger import (
    Observation,
    ObservationConflict,
    ObservationCorrupt,
    append_observation,
    read_observations,
    summarize_observations,
)


def sample(**changes):
    values = {
        "study_id": "stockfinal-v1",
        "run_id": "run-123",
        "symbol": "ABC",
        "signal_day": "2026-12-22",
        "signal_time": "09:45",
        "side": "CE",
        "expiry": "2027-01-28",
        "strike": "1000",
        "event_type": "entry",
        "requested_timestamp": "2026-12-22T09:45:00+05:30",
        "variant_id": "hold1-3r-be0",
        "outcome": "observed_exact",
        "actual_timestamp": "2026-12-22T09:45:00+05:30",
        "fallback_minutes": 0,
        "instrument_key_hash": "sha256:abc",
        "source": "upstox-expired-options",
    }
    values.update(changes)
    return Observation(**values)


def test_stable_identity_and_variant_separation():
    first = sample()
    assert first.event_id == sample().event_id
    assert first.event_id != sample(variant_id="hold2-3r-be0").event_id
    assert first.event_id != sample(event_type="exit").event_id


def test_exact_fallback_and_unavailable_validation():
    assert sample().payload()["outcome"] == "observed_exact"
    fallback = sample(
        outcome="observed_fallback_5m",
        actual_timestamp="2026-12-22T09:40:00+05:30",
        fallback_minutes=5,
    )
    assert fallback.payload()["outcome"] == "observed_fallback_5m"
    with pytest.raises(ValueError):
        sample(outcome="observed_fallback_5m")
    with pytest.raises(ValueError):
        sample(outcome="api_error")


def test_append_is_idempotent_and_conflict_fails(tmp_path):
    path = tmp_path / "observations.jsonl"
    record = sample()
    assert append_observation(path, record) is True
    assert append_observation(path, record) is False
    with pytest.raises(ObservationConflict):
        append_observation(path, sample(source="different-source"))
    assert len(read_observations(path)) == 1


def test_checksum_corruption_fails_closed(tmp_path):
    path = tmp_path / "observations.jsonl"
    append_observation(path, sample())
    envelope = json.loads(path.read_text(encoding="utf-8"))
    envelope["record"]["source"] = "tampered"
    path.write_text(json.dumps(envelope) + "\n", encoding="utf-8")
    with pytest.raises(ObservationCorrupt):
        read_observations(path)



def _rewrite_record(path, mutate):
    envelope = json.loads(path.read_text(encoding="utf-8"))
    mutate(envelope["record"])
    canonical = json.dumps(
        envelope["record"], sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("utf-8")
    envelope["sha256"] = hashlib.sha256(canonical).hexdigest()
    path.write_text(json.dumps(envelope) + "\n", encoding="utf-8")


def test_recomputed_checksum_cannot_hide_wrong_event_identity(tmp_path):
    path = tmp_path / "observations.jsonl"
    append_observation(path, sample())
    _rewrite_record(path, lambda record: record.update(symbol="TAMPERED"))
    with pytest.raises(ObservationCorrupt, match="event_id does not match identity"):
        read_observations(path)


@pytest.mark.parametrize("changes", [
    {"actual_timestamp": "2026-12-22T09:40:00+05:30"},
    {"outcome": "observed_fallback_5m", "actual_timestamp": "2026-12-22T09:40:00+05:30", "fallback_minutes": True},
    {"outcome": "no_bar_in_window", "actual_timestamp": "2026-12-22T09:40:00+05:30", "fallback_minutes": None},
    {"outcome": "api_error", "actual_timestamp": None, "fallback_minutes": None, "error_type": None},
])
def test_replay_rejects_outcome_inconsistent_payload_even_with_valid_checksum(tmp_path, changes):
    path = tmp_path / "observations.jsonl"
    append_observation(path, sample())
    _rewrite_record(path, lambda record: record.update(changes))
    with pytest.raises(ObservationCorrupt, match="invalid observation"):
        read_observations(path)


def test_partial_line_fails_closed(tmp_path):
    path = tmp_path / "observations.jsonl"
    append_observation(path, sample())
    with path.open("a", encoding="utf-8") as stream:
        stream.write('{"record":')
    with pytest.raises(ObservationCorrupt):
        read_observations(path)


def test_valid_json_without_final_newline_fails_closed_before_append(tmp_path):
    path = tmp_path / "observations.jsonl"
    append_observation(path, sample())
    complete_record_without_delimiter = path.read_bytes().rstrip(b"\\n")
    path.write_bytes(complete_record_without_delimiter)

    next_record = sample(
        run_id="run-next",
        signal_time="09:46",
        requested_timestamp="2026-12-22T09:46:00+05:30",
        actual_timestamp="2026-12-22T09:46:00+05:30",
    )
    with pytest.raises(ObservationCorrupt, match="missing its final newline"):
        append_observation(path, next_record)
    assert path.read_bytes() == complete_record_without_delimiter


def _append_worker(path: str, worker_id: int):
    for index in range(10):
        row = sample(
            run_id=f"run-{worker_id}",
            signal_time=f"09:{40 + index:02d}",
            requested_timestamp=f"2026-12-22T09:{40 + index:02d}:00+05:30",
            actual_timestamp=f"2026-12-22T09:{40 + index:02d}:00+05:30",
        )
        append_observation(Path(path), row)


def test_two_processes_append_without_lost_rows(tmp_path):
    path = tmp_path / "concurrent.jsonl"
    workers = [multiprocessing.Process(target=_append_worker, args=(str(path), worker))
               for worker in (1, 2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=10)
        assert not worker.is_alive()
        assert worker.exitcode == 0
    assert len(read_observations(path)) == 20


def test_summary_keeps_event_and_variant_denominators_separate(tmp_path):
    path = tmp_path / "observations.jsonl"
    append_observation(path, sample())
    append_observation(path, sample(
        event_type="exit",
        requested_timestamp="2026-12-23T15:15:00+05:30",
        actual_timestamp="2026-12-23T15:10:00+05:30",
        outcome="observed_fallback_5m",
        fallback_minutes=5,
    ))
    summary = summarize_observations(read_observations(path))
    assert summary["entry:hold1-3r-be0"]["expected"] == 1
    assert summary["exit:hold1-3r-be0"]["observed_fallback_5m"] == 1
