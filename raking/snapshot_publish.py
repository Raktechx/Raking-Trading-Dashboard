"""Single-writer publisher for the public dashboard snapshot.

Only the live-scan process should call this module. It reads the fixed signal
store and publishes the validated public projection while holding the store
transaction lock. Renderers are deliberately not imported here.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config, store
from .snapshot import SnapshotError, build_snapshot, validate_snapshot

IST = ZoneInfo(config.TZ)
CURRENT_RELATIVE_PATH = Path("docs") / "snapshot.json"
ARCHIVE_RELATIVE_PATH = Path("data") / "snapshots"
PREVIOUS_GOOD_RELATIVE_PATH = ARCHIVE_RELATIVE_PATH / "previous-good.json"
RETENTION_DAYS = 60


def _atomic_write(path: Path, payload: bytes) -> None:
    """Durably replace one file using a unique same-directory temporary file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        try:
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError:  # Some filesystems do not support directory fsync.
            pass
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def _read_current(path: Path) -> dict | None:
    """Validate the existing file before using it or replacing either pointer."""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise SnapshotError("snapshot is not an object")
        validate_snapshot(value)
        return value
    except FileNotFoundError:
        if not path.is_symlink():
            return None
        raise SnapshotError("snapshot pointer is a broken link; refusing to overwrite it")
    except (OSError, UnicodeDecodeError, ValueError, TypeError, OverflowError) as exc:
        raise SnapshotError(f"{path.name} is invalid; refusing to overwrite it") from exc


def _encode(snapshot: dict) -> bytes:
    """Canonical encoding for a previously validated public snapshot."""
    return (json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _generated(snapshot: dict) -> datetime:
    """Parse the immutable source timestamp in an already validated snapshot."""
    return datetime.fromisoformat(snapshot["generated_at"].replace("Z", "+00:00"))


def _check_pointer_order(current: dict | None, backup: dict | None, stamp: datetime) -> None:
    """Prevent a lost current pointer or rollback from silently reusing a sequence."""
    if current is None:
        if backup is not None:
            raise SnapshotError("current snapshot is missing but previous-good exists; refusing to restart sequence")
        return
    if stamp < _generated(current):
        raise SnapshotError("new timestamp precedes the current snapshot")
    if backup is None:
        return
    if _generated(backup) > _generated(current):
        raise SnapshotError("previous-good snapshot is newer than the current pointer")
    current_id = current["snapshot_id"].rsplit("|", 1)
    backup_id = backup["snapshot_id"].rsplit("|", 1)
    if current_id[0] == backup_id[0]:
        backup_seq, current_seq = int(backup_id[1]), int(current_id[1])
        if backup_seq > current_seq or (backup_seq == current_seq and backup != current):
            raise SnapshotError("previous-good sequence conflicts with current pointer")


def _read_swing_state(root: Path) -> dict | None:
    """Read the swing ledger as a public projection source; missing/corrupt means unavailable."""
    path = root / "data" / "pullback_signals.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(value, dict):
        return None
    return value


def _next_sequence(previous: dict | None, rules_version: str, snapshot_date: str) -> int:
    if previous is None:
        return 1
    identity = previous.get("snapshot_id")
    if not isinstance(identity, str):
        raise SnapshotError("existing dashboard snapshot has no valid identity")
    prefix = f"{rules_version}|{snapshot_date}|"
    if identity.startswith(prefix):
        suffix = identity[len(prefix):]
        if not suffix.isdigit():
            raise SnapshotError("existing dashboard snapshot sequence is invalid")
        return int(suffix) + 1
    return 1


def _prune_archives(directory: Path, today: date) -> None:
    """Keep the current date and preceding 59 calendar dates; ignore non-date files."""
    oldest = today - timedelta(days=RETENTION_DAYS - 1)
    if not directory.exists():
        return
    for candidate in directory.glob("*.json"):
        try:
            archived_day = date.fromisoformat(candidate.stem)
        except ValueError:
            continue
        if archived_day < oldest:
            candidate.unlink()


def publish_current_snapshot(
    *,
    generated_at: datetime | None = None,
    health: dict[str, str] | None = None,
    feeds: dict[str, str | None] | None = None,
    market_closed: bool = False,
    root: Path | None = None,
) -> dict:
    """Publish the current store as docs/snapshot.json; archive and prune at close.

    The caller is the live-scan job. Swing and renderer processes must not call
    this function. Corrupt pointers or a missing current pointer with a
    previous-good copy fail closed; normal first publication starts at one.
    """
    root = Path(root or config.ROOT)
    current_path = root / CURRENT_RELATIVE_PATH
    archive_dir = root / ARCHIVE_RELATIVE_PATH
    backup_path = root / PREVIOUS_GOOD_RELATIVE_PATH
    stamp = generated_at or datetime.now(tz=IST)
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise SnapshotError("generated_at must be timezone-aware")
    stamp = stamp.astimezone(IST)
    stamp_text = stamp.isoformat()
    snapshot_day = stamp.date()

    # The live scan is the sole writer. Hold the same transaction lock across
    # reading state, selecting the sequence, and publishing the snapshot.
    with store.locked():
        saved = store.load()
        previous = _read_current(current_path)
        backup = _read_current(backup_path)
        _check_pointer_order(previous, backup, stamp)
        sequence = _next_sequence(previous, config.RULES_VERSION, snapshot_day.isoformat())
        snapshot = build_snapshot(
            saved,
            rules_version=config.RULES_VERSION,
            generated_at=stamp_text,
            sequence=sequence,
            health=health,
            feeds=feeds,
            swing_state=_read_swing_state(root),
        )
        validate_snapshot(snapshot)
        encoded = _encode(snapshot)
        # Save only a previously published, validated current snapshot. If the
        # next current write fails, both readable pointers still identify that
        # prior publication (never an unpublished candidate). First publication
        # has no previous-good snapshot.
        if previous is not None:
            _atomic_write(backup_path, _encode(previous))
        _atomic_write(current_path, encoded)

        if market_closed:
            archive_path = archive_dir / f"{snapshot_day.isoformat()}.json"
            _atomic_write(archive_path, encoded)
            _prune_archives(archive_dir, snapshot_day)

    return snapshot
