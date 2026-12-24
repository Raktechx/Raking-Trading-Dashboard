"""Weekly offline backup of the validated, public modeled paper ledger only.

This backup intentionally omits raw records, signals, health, keys and all
broker/alert data. It is not sufficient to reconstruct the live scanner store.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any

from .staging_snapshot import (
    COHORTS, GROUPS, LEDGER_FIELDS, StagingSnapshotError, _canonical_timestamp,
    _date_only, _decode, _hhmm, _int, _known, _number, _object, _rollup, _stamp,
    _text, build_from_files, canonical_staging_json, validate_staging_snapshot,
)

BACKUP_VERSION = 1
FIELDS = {"backup_version", "captured_at", "source_generated_at", "source_observed_at",
          "source_commit", "ledger", "counts", "reconciliation", "sha256"}
REASONS = {
    "not_closed", "cross_session_exit", "invalid_exit_time", "unknown_option_group",
    "candidate_not_entered", "invalid_swing_dates", "missing_or_invalid_swing_premium_qty",
    "invalid_calculation", "equity_cost_model_unavailable", "unsupported_slippage",
    "invalid_close_timestamp", "unknown_side", "unknown_symbol", "missing_or_invalid_premium_lot",
    "missing_or_invalid_option_risk", "expired_contract", "unknown_index_lot", "lot_mismatch",
    "invalid_cost_input",
}


def _sha(value: object) -> str:
    return hashlib.sha256(canonical_staging_json(value).encode("utf-8")).hexdigest()


def _fail(name: str) -> None:
    raise StagingSnapshotError(f"invalid ledger backup {name}")


def _validate_row(key: str, raw: object) -> None:
    row = _object(raw, LEDGER_FIELDS, "backup ledger row")
    _text(key, "backup ledger key", limit=128)
    if row["id"] != key:
        _fail("identity")
    _text(row["symbol"], "backup symbol")
    _known(row["group"], GROUPS, "backup group")
    _known(row["cohort"], COHORTS, "backup cohort")
    _known(row["status"], ("OPEN", "CLOSED", "PENDING", "UNKNOWN"), "backup status")
    _known(row["model"], ("option-paper-0.5pct-per-side", "equity-unverified-costs"), "backup model")
    equity = row["model"] == "equity-unverified-costs"
    _known(row["side"], ("LONG",) if equity else ("CE", "PE"), "backup side")
    _known(row["net_basis"], ("modeled_same_session_option_premium",), "backup net basis", nullable=True)
    _known(row["cost_coverage"], ("FULL", "MISSING", "NOT_APPLICABLE"), "backup cost coverage")
    _known(row["missing_reason"], REASONS, "backup missing reason", nullable=True)
    _date_only(row["day"], "backup day")
    for field in ("entry_day", "exit_day"):
        _date_only(row[field], field, optional=True)
    for field in ("signal_time", "exit_time"):
        _hhmm(row[field], field)
    _int(row["quantity"], "backup quantity", optional=True, minimum=1)
    for field in ("entry", "exit", "stop", "fees", "slippage", "mfe", "mae", "time_in_trade_minutes"):
        _number(row[field], field, minimum=0)
    for field in ("gross_pnl", "net_pnl", "net_r"):
        _number(row[field], field)
    _number(row["score"], "backup score", minimum=0, maximum=100)
    for field in ("grade", "strategy_id", "rules_version"):
        _text(row[field], field, optional=True)
    has_net = row["net_pnl"] is not None
    if (has_net != (row["cost_coverage"] == "FULL") or has_net != (row["net_basis"] is not None)
            or has_net != (row["missing_reason"] is None)):
        _fail("coverage")
    if not has_net and row["net_r"] is not None:
        _fail("net R availability")
    if has_net:
        if equity or row["status"] != "CLOSED" or row["entry_day"] != row["exit_day"] or not row["entry_day"]:
            _fail("net model or status")
        if any(row[field] is None for field in ("gross_pnl", "fees", "slippage", "quantity", "entry", "exit", "stop", "net_r")):
            _fail("net inputs")
        entry, exit_, stop, qty = (row[field] for field in ("entry", "exit", "stop", "quantity"))
        if not 0 <= stop < entry:
            _fail("risk")
        gross = (exit_ - entry) * qty
        slipped = (exit_ * 0.995 - entry * 1.005) * qty
        net = slipped - row["fees"]
        expected = {"gross_pnl": gross, "slippage": gross - slipped, "net_pnl": net,
                    "net_r": net / ((entry - stop) * qty)}
        if any(not math.isclose(row[field], value, rel_tol=1e-10, abs_tol=1e-6) for field, value in expected.items()):
            _fail("net arithmetic")


def validate_backup(backup: object) -> None:
    """Validate backup-only schema, arithmetic, totals, timestamps and checksum.

    This cannot re-prove omitted expiry/source fields; full staging validation
    takes place before export. The checksum detects corruption, not authenticity.
    """
    data = _object(backup, FIELDS, "backup fields")
    if type(data["backup_version"]) is not int or data["backup_version"] != BACKUP_VERSION:
        _fail("version")
    for field in ("captured_at", "source_generated_at"):
        _canonical_timestamp(data[field], field)
    _canonical_timestamp(data["source_observed_at"], "source_observed_at", optional=True)
    captured = datetime.fromisoformat(data["captured_at"])
    generated = datetime.fromisoformat(data["source_generated_at"])
    observed = data["source_observed_at"]
    if generated > captured or (observed is not None and datetime.fromisoformat(observed) > generated):
        _fail("timestamp ordering")
    if not isinstance(data["source_commit"], str) or not re.fullmatch(r"[0-9a-f]{40}", data["source_commit"]):
        _fail("source commit")
    ledger = data["ledger"]
    if not isinstance(ledger, dict):
        _fail("ledger")
    for key, row in ledger.items():
        _validate_row(key, row)
    counts, reconciliation = _rollup(ledger)
    if canonical_staging_json(counts) != canonical_staging_json(data["counts"]) or (
        canonical_staging_json(reconciliation) != canonical_staging_json(data["reconciliation"])
    ):
        _fail("reconciliation")
    checksum = data["sha256"]
    if not isinstance(checksum, str) or not re.fullmatch(r"[0-9a-f]{64}", checksum):
        _fail("checksum format")
    if checksum != _sha({k: v for k, v in data.items() if k != "sha256"}):
        _fail("checksum mismatch")


def build_backup(snapshot: object, *, captured_at: datetime, source_commit: str) -> dict[str, Any]:
    """Export only an already validated public ledger; no raw fields are copied."""
    validate_staging_snapshot(snapshot)
    assert isinstance(snapshot, dict)
    backup = {
        "backup_version": BACKUP_VERSION,
        "captured_at": _stamp(captured_at, "backup capture time"),
        "source_generated_at": snapshot["generated_at"],
        "source_observed_at": snapshot["source_observed_at"],
        "source_commit": source_commit,
        **{name: snapshot[name] for name in ("ledger", "counts", "reconciliation")},
    }
    backup["sha256"] = _sha(backup)
    validate_backup(backup)
    # Preserve independence of the backup data structure from its input snapshot.
    return json.loads(canonical_staging_json(backup))


def read_backup(path: Path) -> dict:
    """Read a dated backup only after verifying its schema, sums and checksum."""
    if path.is_symlink():
        _fail("symlink")
    backup = _decode(path.read_bytes())
    validate_backup(backup)
    if path.name != f'ledger-{backup["captured_at"][:10]}.json':
        _fail("filename date")
    return backup


def write_backup(path: Path, backup: dict) -> None:
    """Write a new immutable date file exclusively, then validate round trip."""
    validate_backup(backup)
    if path.name != f'ledger-{backup["captured_at"][:10]}.json':
        _fail("filename date")
    with path.open("x", encoding="utf-8") as handle:  # no overwrite, including symlinks
        handle.write(canonical_staging_json(backup) + "\n")
    if read_backup(path) != backup:
        _fail("round trip")


def main(argv: list[str] | None = None) -> int:
    """Export an offline backup or verify a pre-existing dated export."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--source-commit")
    args = parser.parse_args(argv)
    try:
        if args.verify:
            if args.output_dir or args.source_commit:
                parser.error("--verify cannot be combined with backup generation")
            read_backup(args.verify)
            print("Public ledger backup verified.")
            return 0
        if args.output_dir is None or not args.source_commit:
            parser.error("--output-dir and --source-commit are required for export")
        now = datetime.now(timezone.utc)
        root = args.root.resolve()
        # Build strict staging projection directly from this captured checkout.
        # Do not write regenerated dashboard artifacts or call market/alert APIs.
        snapshot = build_from_files(
            root / "data/signals.json", swing_path=root / "data/pullback_signals.json",
            legacy_snapshot_path=root / "docs/snapshot.json",
            generated_at=now,
        )
        backup = build_backup(snapshot, captured_at=now, source_commit=args.source_commit)
        path = args.output_dir / f"ledger-{now.date().isoformat()}.json"
        write_backup(path, backup)
        print(f"Public ledger backup verified: {backup['counts']['signals']} records.")
        return 0
    except (OSError, ValueError, TypeError, OverflowError, KeyError):
        parser.exit(1, "Public ledger backup failed validation; no publication attempted.\n")


if __name__ == "__main__":
    raise SystemExit(main())
