import json
import multiprocessing
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor

import pytest

from raking.run_registry import (
    RegistryCorrupt, append_record, extract_report_metadata, hash_files, load_records, validate_record,
)


def record(run_id="123", attempt=1):
    return {
        "schema_version": 1,
        "study_name": "stockfinal",
        "run_id": run_id,
        "run_attempt": attempt,
        "code_sha": "a" * 40,
        "rules_config_hash": "b" * 64,
        "data_source": "Upstox API",
        "data_range": {"start": "2026-12-22", "end": "2026-12-22"},
        "coverage_counts": {
            "status": "report_counts_expected_denominator_unavailable",
            "expected": None, "observed": 22377, "missing": 8182,
        },
        "variants_tried": ["hold 1d 3R BE=False"],
        "started_at": "2026-12-22T03:00:00Z",
        "finished_at": "2026-12-22T08:30:00Z",
    }


def _append_in_child(path, run_id):
    append_record(path, record(run_id))


def test_append_is_ordered_and_rejects_duplicate_run_attempt(tmp_path):
    path = tmp_path / "runs.jsonl"
    append_record(path, record("one"))
    append_record(path, record("two"))
    assert [r["run_id"] for r in load_records(path)] == ["one", "two"]
    with pytest.raises(ValueError, match="already exists"):
        append_record(path, record("one"))
    assert len(load_records(path)) == 2


def test_new_attempt_is_distinct_identity(tmp_path):
    path = tmp_path / "runs.jsonl"
    append_record(path, record("one", 1))
    append_record(path, record("one", 2))
    assert [r["run_attempt"] for r in load_records(path)] == [1, 2]


def test_corrupt_or_truncated_registry_fails_closed(tmp_path):
    path = tmp_path / "runs.jsonl"
    path.write_text('{"run_id":"partial"', encoding="utf-8")
    with pytest.raises(RegistryCorrupt):
        append_record(path, record("next"))
    assert path.read_text(encoding="utf-8") == '{"run_id":"partial"'


def test_schema_rejects_unknown_fields_and_missing_coverage():
    bad = record()
    bad["secret"] = "must-not-be-accepted"
    with pytest.raises(ValueError, match="fields"):
        validate_record(bad)
    bad = record()
    bad["coverage_counts"] = {"status": "unknown"}
    with pytest.raises(ValueError, match="coverage_counts"):
        validate_record(bad)


def test_hash_files_is_order_independent_and_content_sensitive(tmp_path):
    a = tmp_path / "a.py"
    b = tmp_path / "b.py"
    a.write_text("a=1", encoding="utf-8")
    b.write_text("b=2", encoding="utf-8")
    assert hash_files([a, b]) == hash_files([b, a])
    first = hash_files([a, b])
    b.write_text("b=3", encoding="utf-8")
    assert hash_files([a, b]) != first


def test_jsonl_is_valid_and_records_are_schema_versioned(tmp_path):
    path = tmp_path / "runs.jsonl"
    append_record(path, record())
    line = path.read_text(encoding="utf-8").splitlines()[0]
    assert json.loads(line)["schema_version"] == 1


def test_concurrent_processes_append_without_lost_records(tmp_path):
    path = str(tmp_path / "runs.jsonl")
    context = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=6, mp_context=context) as pool:
        list(pool.map(_append_in_child, [path] * 12, [f"run-{i}" for i in range(12)]))
    records = load_records(path)
    assert len(records) == 12
    assert {item["run_id"] for item in records} == {f"run-{i}" for i in range(12)}



def test_missing_final_newline_fails_closed(tmp_path):
    path = tmp_path / "runs.jsonl"
    path.write_text(json.dumps(record()), encoding="utf-8")
    with pytest.raises(RegistryCorrupt, match="final newline"):
        append_record(path, record("next"))
    assert path.read_text(encoding="utf-8") == json.dumps(record())
    with pytest.raises(RegistryCorrupt, match="final newline"):
        load_records(path)


def test_report_metadata_extracts_stockfinal_variants_and_coverage(tmp_path):
    report = tmp_path / "stockfinal_research.txt"
    report.write_text(
        "REAL-price rows 22377 (Oct 2024 - today, missing candles 8182); MODEL rows 5285\n"
        "hold 1d 3R BE=False n 455 win 36% PF 1.29\n"
        "hold 2d 3R BE=False n 453 win 35% PF 1.29\n",
        encoding="utf-8",
    )
    variants, coverage = extract_report_metadata(report)
    assert variants == ["hold 1d 3R BE=False", "hold 2d 3R BE=False"]
    assert coverage == {
        "status": "report_counts_expected_denominator_unavailable",
        "expected": None, "observed": 22377, "missing": 8182,
    }


def test_report_metadata_does_not_invent_missing_counts(tmp_path):
    report = tmp_path / "other.txt"
    report.write_text("No coverage summary here.", encoding="utf-8")
    variants, coverage = extract_report_metadata(report)
    assert variants == []
    assert coverage == {
        "status": "report_not_available",
        "expected": None, "observed": None, "missing": None,
    }


def test_backtest_manifest_only_reads_report_after_success():
    workflow = Path(".github/workflows/backtest.yml").read_text(encoding="utf-8")
    assert "id: run_backtest" in workflow
    assert "set -o pipefail" in workflow
    assert "steps.run_backtest.outcome == 'success'" in workflow
