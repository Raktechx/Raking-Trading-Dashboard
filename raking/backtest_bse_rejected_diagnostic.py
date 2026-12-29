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

BASE_BLOB = "3d18d7d4eec9b9f3aeee5ba5e34286e8e1d7d41d"
GENERATION = "52459503634-1-68197392111"
PLAN_PREFIX = f"{ROOT}/plans/00002-{GENERATION}"
PLAN_START = 38244
BASE_TASKS = 42769
BASE_BATCHES = 1719
MAX_PROBES = 16
MAX_DAYS = 28
KEY = re.compile(r"BSE_FO\|[A-Za-z0-9_-]{1,80}\|\d{2}-\d{2}-\d{4}\Z")

# Two spaced batches per available expiry-month cohort, one CE and one PE
# per batch (lower strike within first batch; higher within second).
# Only opaque content/task hashes and offsets are pinned; no contract metadata.
PINS = (
    (1531, "074b1737a858184e0d8462a1b04a89755a0330e7", 38244, 25, 0, "541f0f9748d85e5ffc65ef67b3fb8b0c568f21fc", 0, (
        (11, "CE", "8bcf62bb69b93d2b8f308d4e2ba2fd8d26a5e00710b80ccd5a3f8d4808448f63"),
        (7, "PE", "9edcb53b7dd8f771d2fd57c32fff8d45ee531d86eb10f3900429d45537376937"),
    )),
    (1565, "0ebd3aad72353781f013588133928d6861ce4c57", 39044, 25, 8, "ca4f51adeba7822bae2f4900fe16a4e075433175", 0, (
        (22, "CE", "db67f5b0a9f80a2119cc8019576ccb5a8c861b32995410a41ae6ea75162eb53c"),
        (24, "PE", "122508a7bd83981b366d4ab5ab7c9a07396ec15f6ffb85b48dbf3a9caf6791f0"),
    )),
    (1576, "09c26fe68889d46964372fc4d79fd958b2ba7631", 39319, 25, 10, "f62b044413317b6dc0aebd42b2289849b874b0a2", 1, (
        (7, "CE", "6847b5b8ab640387d39f66a3dbc1cd74ddad409e23b03c603ab0e51ef36e555c"),
        (20, "PE", "308d31220356f6d3c026c59ce258ca4f61453a7ab205c70d842ea797c308746c"),
    )),
    (1620, "86502dba3424ae64a68862ea874060a4ef2d4750", 40369, 25, 21, "d24235932d2ee11523512bf9757c9913a31503b5", 1, (
        (22, "CE", "c54bca7234673d4e9886f4d5dfc80f88d9cd7027e00d9127886d63a15a3290c3"),
        (17, "PE", "f97b289b7554a2057db9d7913bc546ea3ae74c13f49450288464a89f6603149e"),
    )),
    (1631, "8f8947bfe99c32772671f56247d1107d345327af", 40644, 25, 24, "b6ae883b42c71107eb484171e1d18f4f56dd8a3d", 2, (
        (24, "CE", "bcf6bc9ab873e6555860c011d33b2185c2b0b6d7899d0e9f3cf16475ef39713d"),
        (8, "PE", "46707ba5a175e9121852c90beeaf8a5eca791baebd0939754cd98327a8bd3839"),
    )),
    (1653, "56ee57a2a8bd6a3375de479d0a7d4cf276f38a95", 41169, 25, 29, "9eec5c28674382950d51ca100b748bab59f9cd36", 2, (
        (16, "CE", "677fedfc473d476932063fadb0d6c848a8ac079009cad220c862ad5492b770a7"),
        (10, "PE", "4739e04750220e5b4e30060f485ea22deb2f027c5755327d1e5401e36ece59f0"),
    )),
    (1675, "e3a4cc13fda1e5070c4ee5c0ade51858a8298129", 41694, 25, 34, "e956d3ecfb00b000db94e011d3321f4e6cfa3e8a", 3, (
        (6, "CE", "00c725572207214907534c2175b9310d082f46523c9ff708531e15fb07da4393"),
        (4, "PE", "ff844a8c624c67afb620a6a3e648f3ea7190945c08c0a89158abe5063c77436e"),
    )),
    (1718, "3b600705ee08d8ecc6ea4c01bb53b08359bb76c2", 42744, 25, 45, "af1ddf1aeb7595b6f6af906840a7fd2e04d59bad", 3, (
        (10, "CE", "100c6a5a5facecdd829992e4ed87a19ef77ebc68befbbd27cf8a592d68aee1d4"),
        (18, "PE", "96d1af2403940b11d6633096d98cbbece61f712e1ddd12b2fdab320eb73a6cf4"),
    )),
)


def select_probes(store):
    state = pinned_json(store, f"{ROOT}/manifest.json", BASE_BLOB)
    expected = {"schema": 2, "segment": "index_options", "status": "in_progress",
                "generation": GENERATION, "symbol_index": 2, "plan_tasks": 47269,
                "pages": 473, "page": 45, "task_index": 25,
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
