"""Fixed-sample BSE expired index-option clock diagnostic, not capture.

Only the 16 already-rejected, pinned tasks below may be queried. The original
task identity and frozen plan must match before provider construction.
No raw market data, contract keys, dates or candle values are logged or saved.
"""
from __future__ import annotations

from datetime import date, timedelta
import json
import os
import re

from .backtest_download import stable
from .backtest_download_provider import ProviderError
from .backtest_index_clock_conflict_diagnostic import conflict_summary, pinned_json
from .backtest_timestamp_diagnostic import ROOT

BASE_BLOB = "4238bb3b9653de023d5018e3504bf28b77340736"
GENERATION = "52459503634-1-68197392111"
PLAN_PREFIX = f"{ROOT}/plans/00002-{GENERATION}"
PLAN_START = 38244
BASE_TASKS = 43369
BASE_BATCHES = 1743
MAX_PROBES = 16
MAX_DAYS = 28
KEY = re.compile(r"BSE_FO\|[A-Za-z0-9_-]{1,80}\|\d{2}-\d{2}-\d{4}\Z")

# Two spaced batches per cohort (early/late January and February 2025
# expiry labels), one CE and one PE per batch; lower/higher strikes alternated.
# Only opaque content/task hashes and offsets are pinned; no contract metadata.
PINS = (
    (1719, "5323b69efc59a7b7b0cabde4444bf33b3cdf4187", 42769, 25, 45, "af1ddf1aeb7595b6f6af906840a7fd2e04d59bad", 0, (
        (3, "CE", "04fe8d6a5809e2da431e3b8aaeffc7f70ea8975dbe5bfd7f1596901192ea9974"),
        (10, "PE", "78d6228fe80a835b2ff4fa0aa2dabd46e0af470b16915b61ef9747bc23cc6e41"),
    )),
    (1722, "6d9006b4d9cb67d138069ca98d1fb416eca2fa38", 42844, 25, 46, "b7e844f72bd54441f25af2ab8b8e4b2f7d79f18f", 0, (
        (16, "CE", "3339c9d396facb525a9449e229442c2adc1181bed4d53eb0276cb41997f3c97e"),
        (22, "PE", "522e495ebf2583eed66ba34e48468de518afde91148edc350d66a7ad7fdd0096"),
    )),
    (1726, "0fa9cbafe23e333321d8206e735da700d755b259", 42944, 25, 47, "f83a7108fc0c8ef93175178a91f0faf60174b1df", 1, (
        (16, "CE", "f4da29d377e2767c599c9eed0511d9cfcf16ceb8a0a6389260d197b94913d8b4"),
        (15, "PE", "1b9abae85c5d7cef0717f566871d39180a150ce5fc421e635e43a0f5ce01eab2"),
    )),
    (1729, "6f74725a8526ac78634a6295e31f44493f232a43", 43019, 25, 47, "f83a7108fc0c8ef93175178a91f0faf60174b1df", 1, (
        (16, "CE", "1b5c4458bf14306be77601cd9519b296044937a4bd051a19706209660236839b"),
        (3, "PE", "abca8de4387afb9bea06bc508d20b521949308907c09e2186d307479b4cbac2f"),
    )),
    (1731, "45d433dc16348fbb56de105f3ec9170ed4329c8b", 43069, 25, 48, "56300f13d49bb956ede8d1837c4c598ef9c52952", 2, (
        (3, "CE", "e798b850b71fa4192583d5a568a77668dbd09ac0f2a3192b8482dcd0aa3c7264"),
        (20, "PE", "afa2fcce55a2f2144d4a47152022aa8ae185630d31322f8a0f80211a7d981882"),
    )),
    (1734, "0fea7373e05e7d7fd95aaf1443a79182a1bf67c4", 43144, 25, 49, "1b04a19ff8f18cc1f2be640f92258580417edf58", 2, (
        (18, "CE", "e997fda4dcb60fcfde64b38592559152688a56b077ec41ddef692a6c867c6684"),
        (15, "PE", "99c83f1dfec5ee8bd5599cf4e989a1cccd3e3e3fa69b06d177a0e9765e5dbe30"),
    )),
    (1738, "b7a4697d329f14878f8c70f7569e3a7b2026e859", 43244, 25, 50, "52723c16ee58f736cc7cdd7e66d1cf240daf5686", 3, (
        (7, "CE", "726bc73d121659683514492c99c789ec67b5424da3894265600ceec9d4cef9a1"),
        (22, "PE", "2935c783dea4aeaef25e77ebf59c380d68a2e512ad7a227c2f229d73cb597072"),
    )),
    (1742, "0b27d06c963f157949786223f4f6b435d1deb6e8", 43344, 25, 51, "9ec88948a8fe5bb8d8b00bbdd82af4e9612d12fe", 3, (
        (13, "CE", "cbaf71b0294fd665650ec0f65fcb438300ddb79717a5c0625f4ed0728a42204f"),
        (21, "PE", "e7db87033e92c0aff744a0a4ce0298702719423cb1f512f5666a901323eb9f12"),
    )),
)


def select_probes(store):
    state = pinned_json(store, f"{ROOT}/manifest.json", BASE_BLOB)
    expected = {"schema": 2, "segment": "index_options", "status": "in_progress",
                "generation": GENERATION, "symbol_index": 2, "plan_tasks": 47269,
                "pages": 473, "page": 51, "task_index": 25,
                "tasks": BASE_TASKS, "batch_count": BASE_BATCHES}
    if any(state.get(k) != v for k, v in expected.items()):
        raise ValueError("diagnostic checkpoint shape")
    probes, keys, ids = [], set(), set()
    for number, blob, offset, count, page, plan_blob, cohort, selections in PINS:
        batch = pinned_json(store, f"{ROOT}/batches/{number:07d}/manifest.json", blob)
        plan = pinned_json(store, f"{PLAN_PREFIX}/{page:05d}.json", plan_blob)
        entries, planned = batch.get("entries"), plan.get("tasks")
        relative = offset - PLAN_START
        if (batch.get("schema") != 2 or batch.get("segment") != "index_options"
                or batch.get("batch") != number or not 0 <= number < BASE_BATCHES
                or batch.get("first_task_offset") != offset
                or batch.get("task_count") != count or not 1 <= count <= 25
                or not isinstance(entries, list) or len(entries) != count
                or not isinstance(planned, list) or len(planned) != 100
                or relative < 0 or relative // 100 != page
                or relative % 100 + count > 100 or offset + count > BASE_TASKS):
            raise ValueError("diagnostic batch/plan shape")
        for index, side, ident in selections:
            if not 0 <= index < count:
                raise ValueError("diagnostic selection invalid")
            entry = entries[index]
            if not isinstance(entry, dict):
                raise ValueError("diagnostic entry invalid")
            task = entry.get("task")
            if (entry.get("status") != "unavailable" or entry.get("rows") != 0
                    or entry.get("reason") != "invalid_daily_timestamp"
                    or not isinstance(task, dict) or entry.get("id") != ident
                    or stable(task) != ident or stable(planned[relative % 100 + index]) != ident
                    or task != planned[relative % 100 + index]
                    or task.get("segment") != "index_options" or task.get("symbol") != "SENSEX"
                    or task.get("source") != "upstox_expired_v2"
                    or task.get("interval") != "day" or task.get("status") != "ready"
                    or side not in ("CE", "PE") or task.get("option_type") != side
                    or not isinstance(task.get("key"), str) or not KEY.fullmatch(task["key"])
                    or task["key"] in keys or ident in ids):
                raise ValueError("diagnostic task invalid")
            start, end, expiry = (date.fromisoformat(task[k]) for k in ("start", "end", "expiry"))
            if (not date(2019, 1, 1) <= start <= end <= expiry
                    or task["key"].rsplit("|", 1)[1] != expiry.strftime("%d-%m-%Y")):
                raise ValueError("diagnostic range invalid")
            keys.add(task["key"])
            ids.add(ident)
            # Diagnostic only: final 28 days; never backfill an original window.
            probes.append((cohort, side, dict(task, start=max(start, end - timedelta(days=MAX_DAYS - 1)).isoformat())))
    if (len(probes) != MAX_PROBES
            or {(cohort, side) for cohort, side, _ in probes} !=
            {(cohort, side) for cohort in range(4) for side in ("CE", "PE")}):
        raise ValueError("diagnostic sample invalid")
    return probes


def uniform_session_open(summary):
    """Clock-only evidence gate; does not validate candle prices or coverage."""
    return (summary["row_count"] > 0
            and summary["valid_timestamp_count"] == summary["row_count"]
            and not any(summary[k] for k in (
                "invalid_timestamp_count", "outside_requested_date_count",
                "duplicate_local_date_count", "distinct_clock_local_date_count",
                "same_clock_extra_row_count", "other_pattern_count"))
            and all(p["ist_clock_seconds"] == 33300 and not p["fractional_seconds"]
                    for p in summary["patterns"])
            and sum(p["count"] for p in summary["patterns"]) == summary["row_count"])


def run_probes(store, provider_class, token):
    store.require_marker(same_run=True)
    probes = select_probes(store)

    class ProbeProvider(provider_class):
        observed = None
        logical_calls = 0

        def _api_data(self, path, params=None):
            if (not path.startswith("/v2/expired-instruments/historical-candle/BSE_FO%7C")
                    or params is not None or self.logical_calls >= MAX_PROBES):
                raise ValueError("diagnostic endpoint/call bound")
            self.logical_calls += 1
            return super()._api_data(path, params=params)

        def _normalize(self, rows, start, end, interval, *, admit_session_open=False):
            if (interval != "day" or admit_session_open or self.observed is not None
                    or not 0 <= (end - start).days < MAX_DAYS):
                raise ValueError("diagnostic call limit")
            self.observed = conflict_summary(rows, start, end)
            return []

    provider = ProbeProvider(token)
    results = []
    for cohort, side, task in probes:
        store.require_marker(same_run=True)
        provider.observed = None
        before = provider.logical_calls
        try:
            provider.fetch(task)
        except ProviderError as exc:
            if exc.fatal or exc.retryable or exc.code != "instrument_unavailable":
                raise
            if provider.logical_calls != before + 1:
                raise ValueError("diagnostic call mismatch")
            results.append({"cohort": cohort + 1, "side": side,
                            "status": "instrument_unavailable", "uniform_session_open": False})
            continue
        if provider.observed is None or provider.logical_calls != before + 1:
            raise ValueError("diagnostic response missing")
        results.append({"cohort": cohort + 1, "side": side,
                        "status": "empty" if not provider.observed["row_count"] else "response",
                        "uniform_session_open": uniform_session_open(provider.observed),
                        **provider.observed})
    store.require_marker(same_run=True)
    # A changed checkpoint invalidates the entire result instead of silently
    # sampling a moving population; no writer or cursor mutation here.
    pinned_json(store, f"{ROOT}/manifest.json", BASE_BLOB)
    return {"planned_probes": MAX_PROBES, "logical_gets": provider.logical_calls,
            "probes": results,
            "nonempty_responses": sum(r["status"] == "response" for r in results),
            "empty_responses": sum(r["status"] == "empty" for r in results),
            "instrument_unavailable": sum(r["status"] == "instrument_unavailable" for r in results),
            "uniform_session_open_probes": sum(r["uniform_session_open"] for r in results),
            "sample_clock_gate_pass": len(results) == MAX_PROBES and all(r["uniform_session_open"] for r in results)}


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
        print(json.dumps({"diagnostic": "bse_rejected_daily_sample_v1", **result}, sort_keys=True))
        return 0
    except Exception:
        print("FAIL: bounded BSE rejected-window diagnostic unavailable")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
