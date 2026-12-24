"""Append-only, schema-versioned run manifests for reproducible paper research.

The live and manual research workflows store one JSONL manifest per Actions run
and archive it as an immutable artifact. Secrets and arbitrary environment values
are never collected.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from .store import locked

SCHEMA_VERSION = 1
REQUIRED_FIELDS = {
    "schema_version", "study_name", "run_id", "run_attempt", "code_sha",
    "rules_config_hash", "data_source", "data_range",
    "coverage_counts", "variants_tried", "started_at", "finished_at",
}


class RegistryCorrupt(RuntimeError):
    """A registry contains an invalid or truncated JSONL record."""


def hash_files(paths: list[str | Path]) -> str:
    """Hash named files deterministically; path names are included to avoid ambiguity."""
    digest = hashlib.sha256()
    for path in sorted((Path(p) for p in paths), key=lambda p: p.as_posix()):
        if not path.is_file():
            raise FileNotFoundError(path)
        name = path.as_posix().encode("utf-8")
        content = path.read_bytes()
        digest.update(len(name).to_bytes(8, "big"))
        digest.update(name)
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def validate_record(record: dict[str, Any]) -> None:
    """Reject records that do not conform to the run-registry schema."""
    if not isinstance(record, dict) or set(record) != REQUIRED_FIELDS:
        raise ValueError("run record fields do not match the schema")
    if record["schema_version"] != SCHEMA_VERSION:
        raise ValueError("unsupported run registry schema version")
    for field in ("study_name", "run_id", "code_sha", "rules_config_hash", "data_source",
                  "started_at", "finished_at"):
        if not isinstance(record[field], str) or not record[field].strip():
            raise ValueError(f"{field} must be a non-empty string")
    if not isinstance(record["run_attempt"], int) or record["run_attempt"] < 1:
        raise ValueError("run_attempt must be a positive integer")
    if not isinstance(record["data_range"], dict) or set(record["data_range"]) != {"start", "end"}:
        raise ValueError("data_range must contain start and end")
    if not all(isinstance(v, str) and v for v in record["data_range"].values()):
        raise ValueError("data_range values must be non-empty strings")
    coverage = record["coverage_counts"]
    if not isinstance(coverage, dict) or set(coverage) != {
        "status", "expected", "observed", "missing"
    }:
        raise ValueError("coverage_counts must explicitly describe status and counts")
    if not isinstance(coverage["status"], str) or not coverage["status"]:
        raise ValueError("coverage_counts.status must be non-empty")
    for key in ("expected", "observed", "missing"):
        value = coverage[key]
        if value is not None and (not isinstance(value, int) or value < 0):
            raise ValueError(f"coverage_counts.{key} must be a non-negative integer or null")
    if not isinstance(record["variants_tried"], list) or not all(
        isinstance(v, str) and v for v in record["variants_tried"]
    ):
        raise ValueError("variants_tried must be a list of non-empty strings")


def load_records(path: str | Path) -> list[dict[str, Any]]:
    """Read and validate every line; never silently reset a corrupt registry."""
    path = Path(path)
    if not path.exists():
        return []
    records = []
    seen = set()
    try:
        raw = path.read_bytes()
        if raw and not raw.endswith(b"\n"):
            raise RegistryCorrupt(f"{path} has no final newline")
        lines = raw.decode("utf-8").splitlines()
        for line_number, line in enumerate(lines, 1):
            if not line.strip():
                raise RegistryCorrupt(f"blank registry line at {line_number}")
            record = json.loads(line)
            validate_record(record)
            key = (record["run_id"], record["run_attempt"])
            if key in seen:
                raise RegistryCorrupt(f"duplicate run identity at line {line_number}")
            seen.add(key)
            records.append(record)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        if isinstance(exc, RegistryCorrupt):
            raise
        raise RegistryCorrupt(f"{path} is invalid: {exc}") from exc
    return records


def append_record(path: str | Path, record: dict[str, Any]) -> None:
    """Append exactly once under the store's process-safe lock and fsync the file."""
    validate_record(record)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with locked(path):
        existing = load_records(path)
        identity = (record["run_id"], record["run_attempt"])
        if any((item["run_id"], item["run_attempt"]) == identity for item in existing):
            raise ValueError(f"run {identity[0]} attempt {identity[1]} already exists")
        payload = (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            written = os.write(fd, payload)
            if written != len(payload):
                raise OSError("short write while appending run manifest")
            os.fsync(fd)
        finally:
            os.close(fd)


def extract_report_metadata(report_path: str | Path | None) -> tuple[list[str], dict[str, Any]]:
    """Extract only explicit variant and coverage summaries from a research report."""
    empty = {"status": "report_not_available", "expected": None, "observed": None, "missing": None}
    if not report_path or not Path(report_path).is_file():
        return [], empty
    report = Path(report_path).read_text(encoding="utf-8")
    variants = []
    for line in report.splitlines():
        candidate = line.strip()
        if candidate.startswith("hold ") and " n" in candidate:
            variants.append(candidate.split(" n", 1)[0])
    coverage = dict(empty)
    match = re.search(r"REAL-price rows\s+(\d+).*?missing candles\s+(\d+)", report)
    if match:
        coverage = {
            "status": "report_counts_expected_denominator_unavailable",
            "expected": None,
            "observed": int(match.group(1)),
            "missing": int(match.group(2)),
        }
    return variants, coverage


def _main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--study-name", required=True)
    parser.add_argument("--report-path")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--run-attempt", required=True, type=int)
    parser.add_argument("--code-sha", required=True)
    parser.add_argument("--rules-config-hash", required=True)
    parser.add_argument("--data-source", required=True)
    parser.add_argument("--data-start", required=True)
    parser.add_argument("--data-end", required=True)
    parser.add_argument("--started-at", required=True)
    parser.add_argument("--finished-at", required=True)
    args = parser.parse_args()
    variants, coverage = extract_report_metadata(args.report_path)
    if args.study_name == "live-scan" and not args.report_path:
        coverage["status"] = "not_collected_by_live_scan"
    record = {
        "schema_version": SCHEMA_VERSION,
        "study_name": args.study_name,
        "run_id": args.run_id,
        "run_attempt": args.run_attempt,
        "code_sha": args.code_sha,
        "rules_config_hash": args.rules_config_hash,
        "data_source": args.data_source,
        "data_range": {"start": args.data_start, "end": args.data_end},
        "coverage_counts": coverage,
        "variants_tried": variants,
        "started_at": args.started_at,
        "finished_at": args.finished_at,
    }
    append_record(args.output, record)


if __name__ == "__main__":
    _main()
