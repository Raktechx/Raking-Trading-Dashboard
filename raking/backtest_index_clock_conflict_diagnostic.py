"""Bounded diagnostic of new NSE expired-index daily timestamp rejects.

This mode never captures or repairs data. Only the two explicitly pinned
rejected windows from the paused index-options capture may be probed.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
import hashlib
import json
import os
import re

from .backtest_timestamp_diagnostic import IST, ROOT, timestamp_summary

BASE_BLOB = "dc4505dfbfad83ab7be8790c59b782fb53fef35b"
PROBES = (
    (105, "d53698f28e08d9b1aef509fdaee1a47f410ef951", "invalid_daily_timestamp"),
    (110, "984620d18cb8f2929c2dff379714c46a5108953c", "conflicting_daily_timestamp"),
)
MAX_ROWS = 500
KEY = re.compile(r"NSE_FO\|[A-Za-z0-9_-]{1,80}\|\d{2}-\d{2}-\d{4}\Z")


def pinned_json(store, path, expected):
    raw = store.read_bytes(path)
    if not isinstance(raw, bytes):
        raise ValueError("diagnostic checkpoint unavailable")
    # Git blob SHA is over the exact bytes, including newline and formatting.
    digest = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw, usedforsecurity=False).hexdigest()
    if digest != expected:
        raise ValueError("diagnostic checkpoint changed")
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError("invalid diagnostic checkpoint")
    return obj


def select_probes(store):
    state = pinned_json(store, f"{ROOT}/manifest.json", BASE_BLOB)
    if (state.get("schema") != 2 or state.get("segment") != "index_options"
            or state.get("status") != "in_progress" or state.get("tasks") != 2800
            or state.get("batch_count") != 112):
        raise ValueError("diagnostic checkpoint shape")
    probes = []
    for index, blob, reason in PROBES:
        batch = pinned_json(store, f"{ROOT}/batches/{index:07d}/manifest.json", blob)
        entries = batch.get("entries")
        if (batch.get("schema") != 2 or batch.get("segment") != "index_options"
                or batch.get("batch") != index or batch.get("first_task_offset") != index * 25
                or batch.get("task_count") != 25 or not isinstance(entries, list)
                or len(entries) != 25):
            raise ValueError("diagnostic batch shape")
        for entry in entries:
            if entry.get("reason") != reason:
                continue
            task = entry.get("task")
            if (entry.get("status") != "unavailable" or entry.get("rows") != 0
                    or not isinstance(task, dict)
                    or hashlib.sha256(json.dumps(task, sort_keys=True, separators=(",", ":"),
                                                ensure_ascii=True, allow_nan=False).encode()).hexdigest()
                    != entry.get("id")
                    or task.get("segment") != "index_options"
                    or task.get("source") != "upstox_expired_v2"
                    or task.get("interval") != "day" or task.get("status") != "ready"
                    or task.get("option_type") not in ("CE", "PE")
                    or not isinstance(task.get("key"), str) or not KEY.fullmatch(task["key"])):
                raise ValueError("diagnostic task invalid")
            start, end, expiry = (date.fromisoformat(task[k]) for k in ("start", "end", "expiry"))
            if not date(2019, 1, 1) <= start <= end <= expiry:
                raise ValueError("diagnostic range invalid")
            probes.append((reason, dict(task, start=max(start, end - timedelta(days=27)).isoformat())))
            break
        else:
            raise ValueError("diagnostic reject not found")
    if len(probes) != 2 or probes[0][1]["key"] == probes[1][1]["key"]:
        raise ValueError("diagnostic probe identity")
    return probes


def conflict_summary(rows, start, end):
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ValueError("diagnostic response bound")
    result = timestamp_summary(rows, start, end)
    dates = defaultdict(list)
    unsupported = 0
    for row in rows:
        if not isinstance(row, list) or len(row) not in (6, 7) or not isinstance(row[0], str):
            continue
        try:
            stamp = datetime.fromisoformat(row[0])
            if stamp.utcoffset() is None:
                continue
            local = stamp.astimezone(IST)
        except (ValueError, OverflowError):
            continue
        unsupported += int(local.time() not in (time(0), time(9, 15)))
        dates[local.date()].append((local, row[1:]))
    multi_clock = equal = unequal = same_clock_duplicates = 0
    for day_rows in dates.values():
        clocks = {stamp for stamp, _ in day_rows}
        same_clock_duplicates += len(day_rows) - len(clocks)
        if len(clocks) > 1:
            multi_clock += 1
            if all(values == day_rows[0][1] for _, values in day_rows):
                equal += 1
            else:
                unequal += 1
    result.update(unsupported_clock_row_count=unsupported,
                  distinct_clock_local_date_count=multi_clock,
                  distinct_clock_equal_values_date_count=equal,
                  distinct_clock_unequal_values_date_count=unequal,
                  same_clock_extra_row_count=same_clock_duplicates)
    return result


def run_probes(store, provider_class, token):
    store.require_marker(same_run=True)
    probes = select_probes(store)

    class ProbeProvider(provider_class):
        summary = None

        def _normalize(self, rows, start, end, interval, *, admit_session_open=False):
            if interval != "day" or self.summary is not None:
                raise ValueError("diagnostic call limit")
            self.summary = conflict_summary(rows, start, end)
            return []

    provider = ProbeProvider(token)
    results = []
    for reason, task in probes:
        store.require_marker(same_run=True)
        provider.summary = None
        provider.fetch(task)
        if provider.summary is None:
            raise ValueError("diagnostic response missing")
        results.append({"original_reject_class": reason, **provider.summary})
    store.require_marker(same_run=True)
    return results


def main():
    if (os.environ.get("GITHUB_ACTIONS") != "true"
            or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or os.environ.get("GITHUB_REF") != "refs/heads/main"
            or os.environ.get("GITHUB_REPOSITORY", "").lower()
            != "raktechx/raking-trading-dashboard"):
        print("FAIL: diagnostic workflow required")
        return 1
    try:
        from .backtest_private_store import PrivateStore
        from .backtest_download_provider import Provider
        token = os.environ.get("UPSTOX_ANALYTICS_TOKEN") or os.environ.get("UPSTOX_ACCESS_TOKEN")
        if not token:
            print("FAIL: provider credential unavailable")
            return 1
        store = PrivateStore(os.environ.get("DATA_REPO_TOKEN"))
        result = run_probes(store, Provider, token)
        print(json.dumps({"diagnostic": "expired_daily_clock_conflicts", "probes": result}, sort_keys=True))
        return 0
    except Exception:
        print("FAIL: clock conflict diagnostic unavailable")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
