"""Foundation regression cases: paper/research only, no external I/O."""
from datetime import date
import hashlib
import json

import pytest

from raking import costs
from raking.observation_ledger import (
    Observation,
    ObservationConflict,
    ObservationCorrupt,
    append_observation,
    read_observations,
    summarize_observations,
)


@pytest.mark.parametrize(
    ("day", "rate"),
    [(date(2024, 9, 30), 0.0005), (date(2024, 10, 1), 0.0003503),
     (date(2026, 2, 28), 0.0003503), (date(2026, 3, 1), 0.000355299)],
)
def test_nse_exchange_rate_boundary(day, rate):
    assert costs.exch_opt_rate(day) == rate


@pytest.mark.parametrize("value", [True, False, "10", float("inf"), float("-inf"), -1])
def test_cost_input_validation(value):
    with pytest.raises(ValueError):
        costs.opt_charges(value, 10, 1, date(2026, 12, 24))


def test_history_unavailable_before_first_expiry_and_unknown_symbol():
    assert costs.lot_size("NIFTY", date(2025, 12, 31)) is None
    assert costs.lot_source("NIFTY", date(2025, 12, 31)) is None
    assert costs.lot_source("UNKNOWN", date(2026, 12, 24)) is None
    assert costs.lot_source("SENSEX", None) is None


def sample(**overrides):
    fields = dict(
        study_id="offline-test", run_id="run", symbol="X", signal_day="2026-12-22",
        signal_time="09:40", side="CE", expiry="2026-12-31", strike="100",
        event_type="entry", requested_timestamp="2026-12-22T09:40:00+05:30",
        variant_id="base", outcome="observed_exact",
        actual_timestamp="2026-12-22T09:40:00+05:30",
    )
    fields.update(overrides)
    return Observation(**fields)


def write_records(path, *records):
    lines = []
    for record in records:
        raw = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        lines.append(json.dumps({"record": record, "sha256": hashlib.sha256(raw.encode()).hexdigest()}))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.mark.parametrize("changes", [
    {"symbol": ""},
    {"outcome": "unrecognized"},
    {"fallback_minutes": 1},
    {"outcome": "no_bar_in_window", "actual_timestamp": None, "fallback_minutes": 1},
    {"error_type": "unexpected"},
])
def test_observation_invalid_fields(changes):
    with pytest.raises(ValueError):
        sample(**changes)


def test_ledger_missing_and_exact_duplicate(tmp_path):
    path = tmp_path / "observations.jsonl"
    assert read_observations(path) == []
    record = sample().payload()
    write_records(path, record, record)
    assert read_observations(path) == [record]
    assert append_observation(path, sample()) is False


def test_conflicting_ledger_duplicate_rejected(tmp_path):
    path = tmp_path / "observations.jsonl"
    write_records(path, sample().payload(), sample(source="changed").payload())
    with pytest.raises(ObservationConflict):
        read_observations(path)


@pytest.mark.parametrize("payload", ["\n", "not json\n", "{\"record\":{}}\n"])
def test_malformed_ledger_lines_rejected(tmp_path, payload):
    path = tmp_path / "observations.jsonl"
    path.write_text(payload, encoding="utf-8")
    with pytest.raises(ObservationCorrupt):
        read_observations(path)


def test_invalid_schema_and_unknown_field_rejected(tmp_path):
    path = tmp_path / "observations.jsonl"
    for invalid in [dict(sample().payload(), schema_version=-1), dict(sample().payload(), unknown=True)]:
        write_records(path, invalid)
        with pytest.raises(ObservationCorrupt):
            read_observations(path)


def test_unknown_summary_outcome_is_not_silently_counted():
    with pytest.raises(ObservationCorrupt):
        summarize_observations([dict(sample().payload(), outcome="unknown")])


def test_contract_valid_alternate_provider_fields_and_missing_identity():
    from raking.contracts import ContractDataError, contract_lot_size, option_contract_lot_size
    day, expiry = date(2026, 12, 24), date(2027, 1, 7)
    assert contract_lot_size("SENSEX", day, {"trading_symbol": "X", "lot_size": " 25 "}) == 25
    assert option_contract_lot_size("SENSEX", day, expiry, {
        "trading_symbol": "X", "expiry": "2027-01-07T00:00:00", "lot_size": "25"
    }) == 25
    with pytest.raises(ContractDataError):
        contract_lot_size("SENSEX", day, {"lot_size": 25})
    for record in [None, {"lot_size": 25}, {"trading_symbol": "X", "lot_size": 25},
                   {"trading_symbol": "X", "lot_size": 0, "expiry": expiry}]:
        with pytest.raises(ContractDataError):
            option_contract_lot_size("SENSEX", day, expiry, record)


def test_missing_expiry_distinguishes_empty_and_failed_selection():
    from raking.contracts import ContractDataError, validated_option_expiry
    day = date(2026, 12, 24)
    assert validated_option_expiry("SENSEX", day, [], None) is None
    with pytest.raises(ContractDataError):
        validated_option_expiry("SENSEX", day, [day], None)


def test_ledger_invalid_utf8_rejected(tmp_path):
    path = tmp_path / "observations.jsonl"
    path.write_bytes(b"\xff\n")
    with pytest.raises(ObservationCorrupt, match="cannot read observation ledger"):
        read_observations(path)
