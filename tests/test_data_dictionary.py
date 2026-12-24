"""Fail when a public contract field is missing from the data dictionary."""
import csv
from datetime import datetime, timezone
from pathlib import Path
import re

from raking import index_check_evidence, ledger_backup, operations_health, paper_ledger, paper_signal, snapshot, staging_snapshot

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 26, 4, 30, tzinfo=timezone.utc)


def _documented_schemas():
    tables = {}
    active = None
    for line in (ROOT / "DATA_DICTIONARY.md").read_text(encoding="utf-8").splitlines():
        heading = re.fullmatch(r"### Schema: ([\w.]+)", line)
        if heading:
            active = heading[1]
            assert active not in tables, f"Duplicate schema section: {active}"
            tables[active] = set()
        elif line.startswith("#"):
            active = None
        elif active:
            field = re.match(r"\| `([\w_]+)` \| (.+) \|$", line)
            if field:
                assert field[1] not in tables[active], f"Duplicate field: {active}.{field[1]}"
                tables[active].add(field[1])
    return tables


def test_staging_and_backup_dictionary_matches_public_schema():
    tables = _documented_schemas()
    options = {"a": {"id": "a", "index": "NIFTY", "group": "INDEX", "side": "CE",
                     "day": "2026-12-23", "signal_time": "09:35", "exit_time": "10:00",
                     "result": "TP", "expiry": "2026-12-31", "opt_entry": 100,
                     "opt_exit": 120, "opt_sl": 90, "lot_size": 65,
                     "conditions": {"Trend": True}}}
    operations = operations_health.build_operations(now=NOW)
    checks = index_check_evidence.project_index_checks({
        "updated": "2026-12-23 10:00:00", "checked_at": "2026-12-23 10:00:00",
        "checks": {"NIFTY": {"time": "09:55", "CE": {"ATM long build-up": True}}}},
        generated_at=NOW)
    payload = staging_snapshot.build_staging_snapshot(options, generated_at=NOW, operations=operations, index_checks=checks)
    index = checks["indexes"]["NIFTY"]
    signal = payload["signals"]["a"]
    health = payload["health"]
    backup = ledger_backup.build_backup(payload, captured_at=NOW, source_commit="a" * 40)
    actual = {
        "staging.top": set(staging_snapshot.TOP_FIELDS),
        "staging.health": set(health),
        "staging.feed": set(next(iter(health["sources"].values()))),
        "staging.operations": set(operations),
        "staging.operations.scan": set(operations["scan"]),
        "staging.operations.run": set(next(iter(operations["runs"].values()))),
        "staging.index_checks": set(checks),
        "staging.index_checks.index": set(index),
        "staging.index_checks.condition": set(index["sides"]["CE"][0]),
        "staging.signal": set(paper_signal.PUBLIC_PAPER_SIGNAL_FIELDS),
        "staging.condition": set(signal["conditions"][0]),
        "staging.ledger": set(paper_ledger.PUBLIC_PAPER_LEDGER_FIELDS),
        "staging.counts": set(payload["counts"]),
        "staging.reconciliation": set(payload["reconciliation"][0]),
        "backup.top": set(ledger_backup.FIELDS),
    }
    assert set(payload) == actual["staging.top"]
    assert set(backup) == actual["backup.top"]
    for name, fields in actual.items():
        assert tables[name] == fields, name


def test_legacy_dictionary_matches_public_schema():
    tables = _documented_schemas()
    payload = snapshot.build_snapshot({}, rules_version="test", generated_at=NOW.isoformat(), sequence=0)
    actual = {
        "legacy.top": set(payload),
        "legacy.signal": set(snapshot.SIGNAL_FIELDS),
        "legacy.counts": set(payload["counts"]),
        "legacy.blocked": set(snapshot.BLOCKED_FIELDS),
        "legacy.swing": set(payload["swing"]),
        "legacy.swing_record": set(snapshot.SWING_FIELDS),
    }
    for name, fields in actual.items():
        assert tables[name] == fields, name


def test_research_dictionary_matches_committed_csv_headers():
    tables = _documented_schemas()
    for period in ("master", "weekly"):
        for family in ("options", "swing"):
            with (ROOT / "docs/research" / f"{period}-{family}.csv").open(encoding="utf-8", newline="") as source:
                fields = next(csv.reader(source))
            assert len(fields) == len(set(fields))
            assert tables[f"research.{family}"] == set(fields), (period, family)

    with (ROOT / "docs/research/index-quiet-days.csv").open(encoding="utf-8", newline="") as source:
        fields = next(csv.reader(source))
    assert len(fields) == len(set(fields))
    assert tables["research.quiet"] == set(fields)
