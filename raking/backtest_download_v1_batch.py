"""Atomic write buffering for the original v1 stocks/index spot files.

Preserve every v1 path, task ID, gzip/schema and cursor. Only publish complete
checkpoint states via the already-reviewed private Git Data transaction.
A failed batch leaves the last visible cursor intact; nothing is overwritten
except that cursor. No parallel provider requests or permission changes.
"""
from __future__ import annotations

import copy
import json

from . import backtest_download as v1
from .backtest_batch_store import MAX_BATCH_BYTES, MAX_FILES, json_bytes, shard_bytes
from .backtest_private_store import MAX_CONTENT, StoreError, _path, _shard_meta

# Conservative early flush thresholds leave room for the rest of the current
# task/plan before its cursor arrives. Hard bounds are independently enforced
# both here and by BatchStore.commit_batch.
TASKS_PER_FLUSH = 12
FILES_PER_FLUSH = 24
BYTES_PER_FLUSH = 4 * 1024 * 1024
# Reserve for the next bounded v1 transaction and its live metadata/readback
# checks. This is a conservative early-stop threshold, not a rate guarantee.
API_RESERVE = 750


class BufferedV1Store:
    def __init__(self, store, segment):
        if segment not in v1.SEGMENTS[:2]:
            raise v1.DownloadError("invalid v1 buffered segment")
        self.store = store
        self.segment = segment
        self.cursor = v1.state_path(segment)
        self.prefix = self.cursor.rsplit("/", 1)[0] + "/"
        store.require_marker(same_run=True)
        self.expected = store.read_json(self.cursor)
        if self.expected is None or self.expected.get("status") == "in_progress":
            store.require_api_budget(API_RESERVE)
        self.files: dict[str, bytes] = {}

    def require_marker(self, *, same_run=False):
        self.store.require_marker(same_run=same_run)

    def read_json(self, path):
        if path in self.files:
            return json.loads(self.files[path])
        if path == self.cursor:
            return copy.deepcopy(self.expected)
        return self.store.read_json(path)

    def _stage(self, path, data, *, immutable):
        path = _path(path)
        if (not path.startswith(self.prefix) or immutable == (path == self.cursor)
                or not isinstance(data, bytes) or len(data) > MAX_CONTENT):
            raise StoreError("invalid private v1 buffered file")
        previous = self.files.get(path)
        if immutable and previous is not None and previous != data:
            raise StoreError("immutable private v1 buffered file differs")
        count = len(self.files) + (path not in self.files)
        total = sum(map(len, self.files.values())) - len(previous or b"") + len(data)
        if count > MAX_FILES or total > MAX_BATCH_BYTES:
            raise StoreError("private v1 buffer exceeds batch bounds")
        self.files[path] = data

    def write_json(self, path, value, *, immutable=False):
        if not path.endswith(".json"):
            raise StoreError("invalid private v1 manifest path")
        self._stage(path, json_bytes(value), immutable=immutable)
        if path != self.cursor:
            return
        previous_tasks = self.expected["tasks"] if self.expected is not None else 0
        if (value["tasks"] - previous_tasks >= TASKS_PER_FLUSH
                or len(self.files) >= FILES_PER_FLUSH
                or sum(map(len, self.files.values())) >= BYTES_PER_FLUSH
                or value["status"] != "in_progress"):
            self.flush()

    def write_shard(self, path, rows, fields):
        if not path.endswith(".csv.gz"):
            raise StoreError("invalid private v1 shard path")
        data, metadata = shard_bytes(rows, fields)
        self._stage(path, data, immutable=True)
        return metadata

    def verify_shard(self, path, expected):
        if path not in self.files:
            return self.store.verify_shard(path, expected)
        actual = _shard_meta(self.files[path])
        if isinstance(expected, dict):
            return all(actual.get(k) == expected.get(k)
                       for k in ("sha256", "rows", "first_date", "last_date", "bytes")
                       if k in expected) and actual["sha256"] == expected.get("sha256")
        return actual["sha256"] == expected

    def flush(self):
        if not self.files:
            return
        if self.cursor not in self.files:
            raise StoreError("missing private v1 buffer cursor")
        target = json.loads(self.files[self.cursor])
        v1.validate_state(target, self.segment)
        # The transaction verifies existing immutable bytes, every new blob,
        # and the nonforced ref. A failed/ambiguous update is never retried
        # here; the next dispatch reloads the authoritative private cursor.
        self.store.require_api_budget(API_RESERVE)
        self.store.commit_batch(dict(self.files), cursor_path=self.cursor,
                                expected_cursor=self.expected)
        if self.store.read_json(self.cursor) != target:
            raise StoreError("private v1 buffer readback failed")
        self.expected = target
        self.files.clear()
        if target["status"] == "in_progress":
            self.store.require_api_budget(API_RESERVE)


def run_segment(store, provider, segment, *, max_tasks=v1.MAX_CAPTURE_TASKS,
                seconds=v1.MAX_SECONDS, today=None):
    buffered = BufferedV1Store(store, segment)
    state = v1.run_segment(buffered, provider, segment, max_tasks=max_tasks,
                           seconds=seconds, today=today)
    buffered.flush()
    if store.read_json(buffered.cursor) != state:
        raise v1.DownloadError("segment manifest readback failed")
    return state
