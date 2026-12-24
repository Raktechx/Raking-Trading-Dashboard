import copy
from datetime import datetime, timezone
import hashlib

import pytest

from raking import ledger_backup as backup
from raking.staging_snapshot import build_staging_snapshot, canonical_staging_json, StagingSnapshotError

NOW = datetime(2026, 12, 26, 4, 30, tzinfo=timezone.utc)
SHA = "a" * 40


def snapshot():
    row = {"id": "test", "index": "NIFTY", "group": "INDEX", "side": "CE", "day": "2026-12-22",
           "signal_time": "10:00", "result": "TP", "exit_time": "11:00",
           "option": "NIFTY 26000 CE", "expiry": "2026-12-31", "strike": 26000,
           "entry": 26000, "sl": 25980, "tp": 26040, "opt_entry": 100,
           "opt_sl": 90, "opt_tp": 120, "opt_exit": 120, "lot_size": 65, "opt_key": "not-a-real-secret"}
    return build_staging_snapshot({"test": row}, generated_at=NOW)


def rehash(record):
    record["sha256"] = hashlib.sha256(canonical_staging_json(
        {k: v for k, v in record.items() if k != "sha256"}).encode()).hexdigest()


def test_public_backup_roundtrip_and_reconcile(tmp_path):
    source = snapshot()
    out = backup.build_backup(source, captured_at=NOW, source_commit=SHA)
    assert set(out) == backup.FIELDS
    assert out["ledger"] == source["ledger"] and out["counts"] == source["counts"]
    assert out["reconciliation"] == source["reconciliation"]
    assert "signals" not in out and "health" not in out
    assert out["source_observed_at"] is None and out["counts"]["signals"] == 1
    assert out["counts"]["with_net"] == 1
    assert "opt_key" not in canonical_staging_json(out)
    path = tmp_path / "ledger-2026-12-26.json"
    backup.write_backup(path, out)
    assert backup.read_backup(path) == out
    with pytest.raises(FileExistsError):
        backup.write_backup(path, out)


@pytest.mark.parametrize("field", ["api_key", "raw_signal", "opt_key", "chat_id"])
def test_extra_fields_rejected_even_with_valid_checksum(field):
    out = backup.build_backup(snapshot(), captured_at=NOW, source_commit=SHA)
    next(iter(out["ledger"].values()))[field] = "not-a-real-secret"
    rehash(out)
    with pytest.raises(StagingSnapshotError):
        backup.validate_backup(out)


def test_tamper_counts_recomputed_hash_not_enough():
    out = backup.build_backup(snapshot(), captured_at=NOW, source_commit=SHA)
    out["counts"]["signals"] += 1
    rehash(out)
    with pytest.raises(StagingSnapshotError):
        backup.validate_backup(out)


def test_raw_source_fields_are_not_exported_and_invalid_snapshot_rejected():
    source = snapshot()
    corrupted = copy.deepcopy(source)
    corrupted["raw"] = {"anything": "data"}
    with pytest.raises(StagingSnapshotError):
        backup.build_backup(corrupted, captured_at=NOW, source_commit=SHA)
    out = backup.build_backup(source, captured_at=NOW, source_commit=SHA)
    next(iter(out["ledger"].values()))["symbol"] = "bearer example"
    rehash(out)
    with pytest.raises(StagingSnapshotError):
        backup.validate_backup(out)


def test_missing_or_bad_checksum_and_bad_time_rejected(tmp_path):
    out = backup.build_backup(snapshot(), captured_at=NOW, source_commit=SHA)
    out["sha256"] = "0" * 64
    with pytest.raises(StagingSnapshotError):
        backup.validate_backup(out)
    out["captured_at"] = "2026-12-26T04:30:00"
    rehash(out)
    with pytest.raises(StagingSnapshotError):
        backup.validate_backup(out)
    out = backup.build_backup(snapshot(), captured_at=NOW, source_commit=SHA)
    with pytest.raises(StagingSnapshotError):
        backup.write_backup(tmp_path / "ledger-2026-12-25.json", out)


def test_snapshot_not_mutated_by_backup_projection():
    source = snapshot()
    out = backup.build_backup(source, captured_at=NOW, source_commit=SHA)
    out["counts"]["signals"] = 7
    assert source["counts"]["signals"] == 1


def test_net_arithmetic_tampered_even_with_fresh_reconciliation_and_hash():
    out = backup.build_backup(snapshot(), captured_at=NOW, source_commit=SHA)
    next(iter(out["ledger"].values()))["net_pnl"] += 1
    out["counts"], out["reconciliation"] = backup._rollup(out["ledger"])
    rehash(out)
    with pytest.raises(StagingSnapshotError):
        backup.validate_backup(out)
