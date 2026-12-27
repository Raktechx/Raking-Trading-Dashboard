"""One diagnostic-only expired-option task; never persist or print candles.

Run through the manually dispatched private-backtest-data workflow on reviewed
main, with its same-run storage proof. This is a diagnostic, not a repair or
an authorization to resume capture.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
import hashlib
import json
import os
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
ROOT = "backtest-data/v1/index_options"
MAX_PATTERN_BUCKETS = 8


def select_probe_task(store):
    """Select one deterministic, previously rejected expired daily window."""
    state = store.read_json(f"{ROOT}/manifest.json")
    batch = store.read_json(f"{ROOT}/batches/0000000/manifest.json")
    if (not state or state.get("schema") != 2
            or state.get("segment") != "index_options"
            or state.get("status") != "in_progress"
            or not batch or batch.get("schema") != 2
            or batch.get("segment") != "index_options"
            or batch.get("first_task_offset") != 0
            or not isinstance(batch.get("entries"), list)):
        raise ValueError("diagnostic checkpoint unavailable")
    for entry in batch["entries"]:
        if (not isinstance(entry, dict)
                or entry.get("status") != "unavailable"
                or entry.get("reason") != "invalid_daily_timestamp"
                or entry.get("rows") != 0):
            continue
        task = entry.get("task")
        if (not isinstance(task, dict)
                or hashlib.sha256(json.dumps(task, sort_keys=True, separators=(",", ":"),
                                             ensure_ascii=True, allow_nan=False).encode()).hexdigest() != entry.get("id")
                or task.get("segment") != "index_options"
                or task.get("source") != "upstox_expired_v2"
                or task.get("interval") != "day" or task.get("status") != "ready"):
            raise ValueError("diagnostic task invalid")
        start, end = date.fromisoformat(task["start"]), date.fromisoformat(task["end"])
        if not date(2019, 1, 1) <= start <= end <= date.fromisoformat(task["expiry"]):
            raise ValueError("diagnostic date window invalid")
        # Avoid multi-year responses and annual range fallback; only the final
        # 28 days of the existing rejected task. Do not alter its saved record.
        return dict(task, start=max(start, end - timedelta(days=27)).isoformat())
    raise ValueError("diagnostic task not found")


def timestamp_summary(rows, start, end):
    """Return only bounded numeric time-shape counters, never dates or prices."""
    patterns = Counter()
    dates = set()
    invalid = changed = outside = duplicate = valid = 0
    if not isinstance(rows, list):
        raise ValueError("diagnostic response shape")
    for row in rows:
        if (not isinstance(row, list) or len(row) not in (6, 7)
                or not isinstance(row[0], str)):
            invalid += 1
            continue
        try:
            stamp = datetime.fromisoformat(row[0])
            offset = stamp.utcoffset()
            if offset is None:
                raise ValueError("timezone")
            local = stamp.astimezone(IST)
        except (ValueError, OverflowError):
            invalid += 1
            continue
        valid += 1
        changed += int(stamp.date() != local.date())
        outside += int(not start <= local.date() <= end)
        duplicate += int(local.date() in dates)
        dates.add(local.date())
        # No raw timestamps, dates, contract keys, OHLC, volume or OI.
        off_seconds = int(offset.total_seconds())
        raw_seconds = stamp.hour * 3600 + stamp.minute * 60 + stamp.second
        local_seconds = local.hour * 3600 + local.minute * 60 + local.second
        patterns[(off_seconds, raw_seconds, local_seconds, bool(local.microsecond))] += 1
    lead = sorted(patterns.items(), key=lambda item: (-item[1], item[0]))[:MAX_PATTERN_BUCKETS]
    return {
        "row_count": len(rows), "valid_timestamp_count": valid,
        "invalid_timestamp_count": invalid, "date_changed_count": changed,
        "outside_requested_date_count": outside, "duplicate_local_date_count": duplicate,
        "patterns": [{"offset_seconds": k[0], "raw_clock_seconds": k[1],
                      "ist_clock_seconds": k[2], "fractional_seconds": k[3], "count": n}
                     for k, n in lead],
        "other_pattern_count": valid - sum(n for _, n in lead),
    }


def run_probe(store, provider_class, token):
    """Reuse provider validation/pacing, but override normalization for this probe."""
    store.require_marker(same_run=True)
    task = select_probe_task(store)

    class ProbeProvider(provider_class):
        summary = None

        def _normalize(self, rows, start, end, interval, *, admit_session_open=False):
            if interval != "day" or self.summary is not None:
                raise ValueError("diagnostic call limit")
            self.summary = timestamp_summary(rows, start, end)
            return []  # No candles ever leave the provider object.

    provider = ProbeProvider(token)
    provider.fetch(task)
    if provider.summary is None:
        raise ValueError("diagnostic response missing")
    store.require_marker(same_run=True)
    return provider.summary


def main():
    # PrivateStore also enforces these conditions, but never instantiate a
    # provider or store before checking the event and exact repository/ref.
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
        result = run_probe(store, Provider, token)
        print(json.dumps({"diagnostic": "expired_daily_timestamp", **result}, sort_keys=True))
        return 0
    except Exception:  # sanitized: no provider exception, URL, body or token
        print("FAIL: timestamp diagnostic unavailable")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
