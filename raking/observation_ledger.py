"""Append-only, reason-coded option observation ledger for research runs.

This module records only observations whose signal, expiry, contract and event
have already passed the study's frozen eligibility rules. Selection-stage
exclusions belong in a separate stage audit and are never candle observations.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Iterable

from . import store

SCHEMA_VERSION = 1
OUTCOMES = frozenset({
    "observed_exact",
    "observed_fallback_5m",
    "no_bar_in_window",
    "api_error",
})
IDENTITY_FIELDS = (
    "study_id",
    "run_id",
    "symbol",
    "signal_day",
    "signal_time",
    "side",
    "expiry",
    "strike",
    "event_type",
    "requested_timestamp",
    "variant_id",
)


class ObservationLedgerError(RuntimeError):
    """Base class for ledger integrity errors."""


class ObservationConflict(ObservationLedgerError):
    """A stable observation identity was replayed with a different payload."""


class ObservationCorrupt(ObservationLedgerError):
    """A ledger line is malformed or fails its checksum."""


@dataclass(frozen=True)
class Observation:
    study_id: str
    run_id: str
    symbol: str
    signal_day: str
    signal_time: str
    side: str
    expiry: str
    strike: str
    event_type: str
    requested_timestamp: str
    variant_id: str
    outcome: str
    actual_timestamp: str | None = None
    fallback_minutes: int | None = None
    instrument_key_hash: str | None = None
    source: str | None = None
    error_type: str | None = None

    def __post_init__(self) -> None:
        for name in IDENTITY_FIELDS:
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be a non-empty string")
        if self.outcome not in OUTCOMES:
            raise ValueError(f"unsupported observation outcome: {self.outcome}")
        if self.outcome == "observed_exact":
            if self.actual_timestamp != self.requested_timestamp:
                raise ValueError("exact observations must match the requested timestamp")
            if self.fallback_minutes not in (None, 0):
                raise ValueError("exact observations cannot have fallback minutes")
        elif self.outcome == "observed_fallback_5m":
            if not self.actual_timestamp or self.actual_timestamp == self.requested_timestamp:
                raise ValueError("fallback observations require a distinct actual timestamp")
            if type(self.fallback_minutes) is not int or self.fallback_minutes <= 0:
                raise ValueError("fallback observations require positive fallback_minutes")
        elif self.outcome in ("no_bar_in_window", "api_error"):
            if self.actual_timestamp is not None:
                raise ValueError("unobserved outcomes cannot have actual_timestamp")
            if self.fallback_minutes is not None:
                raise ValueError("unobserved outcomes cannot have fallback_minutes")
        if self.outcome == "api_error" and not self.error_type:
            raise ValueError("api_error requires a sanitized error_type")
        if self.outcome != "api_error" and self.error_type is not None:
            raise ValueError("error_type is only valid for api_error")

    @property
    def event_id(self) -> str:
        """Return the deterministic hash of the observation identity fields."""
        identity = {name: getattr(self, name) for name in IDENTITY_FIELDS}
        raw = json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def payload(self) -> dict:
        """Return a serializable observation including schema and event identity."""
        result = asdict(self)
        result["schema_version"] = SCHEMA_VERSION
        result["event_id"] = self.event_id
        return result


def _canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def _envelope(record: dict) -> dict:
    return {"record": record, "sha256": hashlib.sha256(_canonical(record)).hexdigest()}


def _validate_record(record: dict, line_number: int) -> None:
    if record.get("schema_version") != SCHEMA_VERSION:
        raise ObservationCorrupt(f"unsupported schema version at ledger line {line_number}")
    expected_fields = {field.name for field in fields(Observation)}
    allowed_fields = expected_fields | {"schema_version", "event_id"}
    if set(record) != allowed_fields:
        raise ObservationCorrupt(f"missing or unknown fields at ledger line {line_number}")
    try:
        identity = {name: record[name] for name in IDENTITY_FIELDS}
        if any(not isinstance(value, str) or not value.strip() for value in identity.values()):
            raise ValueError("empty identity")
        expected_id = hashlib.sha256(_canonical(identity)).hexdigest()
    except (KeyError, TypeError, ValueError) as exc:
        raise ObservationCorrupt(f"invalid identity at ledger line {line_number}") from exc
    if record.get("event_id") != expected_id:
        raise ObservationCorrupt(f"event_id does not match identity at ledger line {line_number}")
    try:
        # Re-run every outcome-specific invariant when replaying a record.
        Observation(**{name: record[name] for name in expected_fields})
    except (TypeError, ValueError) as exc:
        raise ObservationCorrupt(f"invalid observation at ledger line {line_number}: {exc}") from exc

def read_observations(path: Path) -> list[dict]:
    """Read and verify the complete ledger; never silently skip corrupt lines."""
    path = Path(path)
    if not path.exists():
        return []
    records: list[dict] = []
    seen: dict[str, dict] = {}
    try:
        raw = path.read_bytes()
        if raw and not raw.endswith(b"\n"):
            raise ObservationCorrupt("observation ledger is missing its final newline")
        lines = raw.decode("utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise ObservationCorrupt(f"cannot read observation ledger: {type(exc).__name__}") from exc
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            raise ObservationCorrupt(f"blank line at {line_number}")
        try:
            envelope = json.loads(line)
            record = envelope["record"]
            checksum = envelope["sha256"]
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ObservationCorrupt(f"malformed ledger line {line_number}") from exc
        if not isinstance(record, dict) or checksum != hashlib.sha256(_canonical(record)).hexdigest():
            raise ObservationCorrupt(f"checksum mismatch at ledger line {line_number}")
        _validate_record(record, line_number)
        event_id = record["event_id"]
        if event_id in seen and seen[event_id] != record:
            raise ObservationConflict(f"conflicting duplicate event_id at ledger line {line_number}")
        if event_id not in seen:
            seen[event_id] = record
            records.append(record)
    return records


def append_observation(path: Path, observation: Observation) -> bool:
    """Append once under the shared process lock; return False for exact replay."""
    path = Path(path)
    record = observation.payload()
    path.parent.mkdir(parents=True, exist_ok=True)
    with store.locked(path):
        existing = read_observations(path)
        for old in existing:
            if old["event_id"] == observation.event_id:
                if old != record:
                    raise ObservationConflict(
                        f"observation {observation.event_id} already exists with a different payload"
                    )
                return False
        line = json.dumps(_envelope(record), sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")
            stream.flush()
            import os
            os.fsync(stream.fileno())
    return True


def summarize_observations(records: Iterable[dict]) -> dict:
    """Return per-event/variant denominators and reason counts, never pooled silently."""
    summary: dict[tuple[str, str], dict] = {}
    for record in records:
        key = (str(record["event_type"]), str(record["variant_id"]))
        bucket = summary.setdefault(key, {
            "expected": 0,
            "observed_exact": 0,
            "observed_fallback_5m": 0,
            "no_bar_in_window": 0,
            "api_error": 0,
        })
        bucket["expected"] += 1
        outcome = record["outcome"]
        if outcome not in OUTCOMES:
            raise ObservationCorrupt(f"unknown outcome in summary: {outcome}")
        bucket[outcome] += 1
    return {
        f"{event_type}:{variant_id}": counts
        for (event_type, variant_id), counts in sorted(summary.items())
    }
