"""#176: bounded, private-only historical data acquisition (no strategy code).

This entry point is invoked only by the reviewed manual Actions workflow.
Public logs contain fixed status labels and aggregate counts, never candles,
instrument identifiers from the provider, credentials, or response bodies.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
import hashlib
import json
import os
import re
import time
from zoneinfo import ZoneInfo

from .backtest_download_provider import Provider, ProviderError
from .backtest_private_store import PrivateStore, StoreError, check_diagnostic

SEGMENTS = ("stocks_daily", "index_spot", "index_options", "stock_options",
            "futures", "commodities", "stocks_5minute")
INDEPENDENT_RESEARCH_MODES = {
    "futures_research_independent": "futures",
    "commodities_research_independent": "commodities",
    "stocks_5minute_research_independent": "stocks_5minute",
}
START = date(2019, 1, 1)
FIELDS = ("timestamp", "open", "high", "low", "close", "volume", "oi")
ROOT = "backtest-data/v1"
PAGE = 100
SHARD_ROWS = 3000
MAX_TASKS = 100  # read-only verification slice and legacy default
MAX_CAPTURE_TASKS = 600  # bounded atomic v1 capture only
MAX_SECONDS = 1500
TZ = ZoneInfo("Asia/Kolkata")


class DownloadError(RuntimeError):
    """Sanitized failure; never includes provider response or credentials."""


def stable(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def as_day(value):
    return date.fromisoformat(str(value))


def state_path(segment):
    return f"{ROOT}/{segment}/manifest.json"


def task_path(segment, ident):
    return f"{ROOT}/{segment}/records/{ident}.json"


def validate_id(ident):
    if not isinstance(ident, str) or not re.fullmatch(r"[a-f0-9]{64}", ident):
        raise DownloadError("invalid task identifier")
    return ident


def validate_state(state, segment):
    if (not isinstance(state, dict) or state.get("schema") != 1
            or state.get("segment") != segment or state.get("start") != START.isoformat()
            or state.get("universe_path") != f"{ROOT}/{segment}/universe.json"
            or not re.fullmatch(r"[a-f0-9]{64}", str(state.get("universe_hash", "")))
            or not isinstance(state.get("completed_plans"), list)
            or state.get("status") not in ("in_progress", "complete", "complete_with_gaps")
            or not isinstance(state.get("end"), str) or as_day(state["end"]) < START):
        raise DownloadError("invalid segment checkpoint")
    for key in ("universe_count", "symbol_index", "page", "task_index", "tasks", "priced", "existing", "missing", "rows", "gap_windows"):
        v = state.get(key)
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise DownloadError("invalid checkpoint count")
    if (state["symbol_index"] > state["universe_count"] or state["priced"] + state["missing"] + state["existing"] != state["tasks"]
            or state["gap_windows"] > state["tasks"]
            or state["symbol_index"] != len(state["completed_plans"])):
        raise DownloadError("inconsistent checkpoint counts")
    count = 0
    for idx, plan in enumerate(state["completed_plans"]):
        if (not isinstance(plan, dict) or not isinstance(plan.get("prefix"), str)
                or not re.fullmatch(rf"{re.escape(ROOT)}/{segment}/plans/{idx:05d}-[A-Za-z0-9_-]+", plan["prefix"])
                or type(plan.get("pages")) is not int or plan["pages"] < 1
                or type(plan.get("tasks")) is not int or not 1 <= plan["tasks"] <= PAGE * plan["pages"]):
            raise DownloadError("invalid completed plan index")
        count += plan["tasks"]
    if count > state["tasks"]:
        raise DownloadError("completed plan totals exceed checkpoint")
    if state["status"] != "in_progress" and (state["symbol_index"] != state["universe_count"]
                                              or count != state["tasks"]):
        raise DownloadError("incomplete final manifest")
    return state


def gap_summary(task, rows):
    start, end = as_day(task["start"]), as_day(task["end"])
    stamps = [datetime.fromisoformat(str(r["timestamp"])) for r in rows]
    if any(t.tzinfo is None for t in stamps):
        raise DownloadError("naive candle timestamp")
    stamps = [t.astimezone(TZ) for t in stamps]
    if stamps != sorted(stamps) or len(stamps) != len(set(stamps)):
        raise DownloadError("unordered or duplicate candles")
    days = {t.date() for t in stamps}
    if any(d < start or d > end for d in days):
        raise DownloadError("candle outside requested window")
    missing = []
    day = start
    while day <= end:
        if day.weekday() < 5 and day not in days:
            missing.append(day.isoformat())
        day += timedelta(days=1)
    # These are *candidate* gaps; non-trading holidays, pre-listing periods,
    # expiry, zero turnover and exchange closures are not inferred.
    inside = 0
    if task.get("interval") in ("5minute", "5min", "5-minute", "5"):
        for a, b in zip(stamps, stamps[1:]):
            if a.date() == b.date() and (b-a).total_seconds() > 300:
                inside += 1
    return dict(first_date=min(days).isoformat() if days else None,
                last_date=max(days).isoformat() if days else None,
                weekday_without_candle=missing, intraday_gap_intervals=inside,
                gap_definition="Weekdays without candles are candidates, not confirmed missing sessions; intraday gaps count within observed days only.")


def verified_result(store, result, task, ident):
    """Reconcile a persisted task record with immutable private gz shards."""
    if (not isinstance(result, dict) or result.get("schema") != 1
            or result.get("id") != ident or result.get("task") != task
            or result.get("status") not in ("priced", "unavailable", "existing")
            or not isinstance(result.get("shards"), list)
            or isinstance(result.get("rows"), bool) or not isinstance(result.get("rows"), int)
            or result["rows"] < 0):
        raise DownloadError("invalid task manifest")
    if result["status"] == "priced":
        if not result["shards"] or result["rows"] <= 0:
            raise DownloadError("empty priced record")
        rows = 0
        for i, shard in enumerate(result["shards"]):
            path = f"{ROOT}/{task['segment']}/candles/{ident}-{i:04d}.csv.gz"
            if shard.get("path") != path or not store.verify_shard(path, shard):
                raise DownloadError("private shard verification failed")
            rows += shard["rows"]
        if rows != result["rows"]:
            raise DownloadError("manifest row mismatch")
    elif result["shards"] or result["rows"]:
        raise DownloadError("unavailable task contains data")
    return result


def capture_task(store, provider, task):
    """Idempotent task record; deterministic gzip shards verify on replay."""
    # Hash the actual task rather than trusting an unverified path from provider.
    ident = validate_id(stable(task))
    record_path = task_path(task["segment"], ident)
    existing = store.read_json(record_path)
    if existing is not None:
        return verified_result(store, existing, task, ident)
    rows = []
    reason = None
    if task.get("status") in ("unavailable", "existing"):
        reason = task.get("reason") or ("archive_bounds" if task.get("status") == "existing" else "provider_unavailable")
    else:
        try:
            rows = provider.fetch(task)
        except ProviderError as exc:
            if exc.fatal or exc.retryable:
                raise
            reason = exc.code
    status = "priced" if rows else "existing" if task.get("status") == "existing" else "unavailable"
    if not rows and reason is None:
        reason = "no_observed_candles"
    gaps = (dict(first_date=None, last_date=None, weekday_without_candle=[], intraday_gap_intervals=0,
                 gap_definition="Prior archive range bounds; internal gaps unaudited; no new rows downloaded.")
            if status == "existing" else
            dict(first_date=None, last_date=None, weekday_without_candle=[], intraday_gap_intervals=0,
                 gap_definition="Contract/expiry discovery range unavailable, not a candle-session gap.")
            if task.get("coverage_scope") in ("expiry_discovery", "contract_discovery")
            else gap_summary(task, rows))
    shards = []
    for i in range(0, len(rows), SHARD_ROWS):
        path = f"{ROOT}/{task['segment']}/candles/{ident}-{i//SHARD_ROWS:04d}.csv.gz"
        shard = store.write_shard(path, rows[i:i+SHARD_ROWS], FIELDS)
        shards.append(dict(shard, path=path))
    result = dict(schema=1, id=ident, task=task, status=status, reason=reason,
                  rows=len(rows), shards=shards, **gaps)
    # Verify actual bytes and totals before publishing a manifest entry.
    verified_result(store, result, task, ident)
    store.write_json(record_path, result, immutable=True)
    if store.read_json(record_path) != result:
        raise DownloadError("private task manifest readback failed")
    return result


def plan_prefix(segment, state):
    return f"{ROOT}/{segment}/plans/{state['symbol_index']:05d}-{state['generation']}"


def add_plan(store, provider, segment, state, universe, deadline):
    """Freeze one symbol's discovery plan before processing any of its tasks."""
    if time.monotonic() >= deadline:
        return False
    symbol = universe[state["symbol_index"]]
    # Interrupted discovery can leave isolated orphaned pages but never moves
    # the committed plan pointer. A fresh generation cannot overwrite those.
    generation = re.sub(r"[^a-zA-Z0-9_-]", "", os.environ.get("GITHUB_RUN_ID", "local")
                        + "-" + os.environ.get("GITHUB_RUN_ATTEMPT", "0"))
    generation += "-" + str(time.monotonic_ns())
    candidate = dict(state, generation=generation)
    prefix = plan_prefix(segment, candidate)
    page, chunk, count = 0, [], 0
    for task in provider.list_tasks(segment, START, as_day(state["end"]), universe=[symbol]):
        if time.monotonic() >= deadline:
            return False
        if task.get("segment") != segment:
            raise DownloadError("unexpected segment in plan")
        chunk.append(task)
        count += 1
        if len(chunk) == PAGE:
            store.write_json(f"{prefix}/{page:05d}.json", {"tasks": chunk}, immutable=True)
            page += 1
            chunk = []
    if chunk:
        store.write_json(f"{prefix}/{page:05d}.json", {"tasks": chunk}, immutable=True)
        page += 1
    if not count:
        raise DownloadError("empty discovery plan; no coverage verdict")
    state.update(generation=generation, pages=page, plan_tasks=count, page=0, task_index=0)
    store.write_json(state_path(segment), state)
    return True


def run_segment(store, provider, segment, *, max_tasks=MAX_TASKS, seconds=MAX_SECONDS, today=None):
    if segment not in SEGMENTS or not 1 <= max_tasks <= MAX_CAPTURE_TASKS or not 1 <= seconds <= MAX_SECONDS:
        raise DownloadError("invalid bounded segment request")
    store.require_marker(same_run=True)  # privacy + successful write proof before provider discovery
    for prior in SEGMENTS[:SEGMENTS.index(segment)]:
        p = store.read_json(state_path(prior))
        if p is None or validate_state(p, prior)["status"] not in ("complete", "complete_with_gaps"):
            raise DownloadError("previous segment not complete")
    path = state_path(segment)
    state = store.read_json(path)
    if state is None:
        end = today or datetime.now(TZ).date()
        universe_path = f"{ROOT}/{segment}/universe.json"
        prior_universe = store.read_json(universe_path)
        universe = prior_universe.get("universe") if prior_universe else provider.universe(segment)
        if not isinstance(universe, list) or not universe:
            raise DownloadError("universe unavailable; no coverage verdict")
        store.write_json(universe_path, {"universe": universe}, immutable=True)
        state = dict(schema=1, segment=segment, start=START.isoformat(), end=end.isoformat(),
                     universe_path=universe_path, universe_count=len(universe), universe_hash=stable(universe), completed_plans=[], symbol_index=0, generation=None, page=0,
                     task_index=0, tasks=0, priced=0, existing=0, missing=0, rows=0,
                     gap_windows=0, observed_first=None, observed_last=None,
                     status="in_progress")
        store.write_json(path, state)
    validate_state(state, segment)
    if state["status"] != "in_progress":
        return state
    universe_doc = store.read_json(state["universe_path"])
    universe = universe_doc.get("universe") if isinstance(universe_doc, dict) else None
    if not isinstance(universe, list) or len(universe) != state["universe_count"] or stable(universe) != state["universe_hash"]:
        raise DownloadError("private universe verification failed")
    deadline, processed = time.monotonic() + seconds, 0
    while state["symbol_index"] < state["universe_count"] and processed < max_tasks:
        if time.monotonic() >= deadline:
            break
        if not state.get("generation") and not add_plan(store, provider, segment, state, universe, deadline):
            break
        prefix = plan_prefix(segment, state)
        if state["page"] >= state["pages"]:
            state["completed_plans"].append(dict(prefix=prefix, pages=state["pages"], tasks=state["plan_tasks"]))
            state.update(symbol_index=state["symbol_index"]+1, generation=None, page=0, task_index=0)
            store.write_json(path, state)
            continue
        plan = store.read_json(f"{prefix}/{state['page']:05d}.json")
        if not isinstance(plan, dict) or not isinstance(plan.get("tasks"), list) or not 0 < len(plan["tasks"]) <= PAGE:
            raise DownloadError("missing or invalid private plan page")
        if state["task_index"] > len(plan["tasks"]):
            raise DownloadError("invalid plan cursor")
        if state["task_index"] == len(plan["tasks"]):
            state.update(page=state["page"]+1, task_index=0)
            store.write_json(path, state)
            continue
        task = plan["tasks"][state["task_index"]]
        if task.get("segment") != segment:
            raise DownloadError("invalid planned segment")
        r = capture_task(store, provider, task)
        state["tasks"] += 1
        state[r["status"] if r["status"] in ("priced", "existing") else "missing"] += 1
        state["rows"] += r["rows"]
        if r["status"] == "unavailable" or r["weekday_without_candle"] or r["intraday_gap_intervals"]:
            state["gap_windows"] += 1
        if r["first_date"]:
            state["observed_first"] = min(state["observed_first"] or r["first_date"], r["first_date"])
            state["observed_last"] = max(state["observed_last"] or r["last_date"], r["last_date"])
        state["task_index"] += 1
        store.write_json(path, state)
        processed += 1
    if state["symbol_index"] == state["universe_count"]:
        state["status"] = "complete_with_gaps" if state["gap_windows"] or not (state["priced"] or state["existing"]) else "complete"
        store.write_json(path, state)
    validate_state(state, segment)
    if store.read_json(path) != state:
        raise DownloadError("segment manifest readback failed")
    return state


def _audit_counts():
    return dict(tasks=0, priced=0, existing=0, missing=0, rows=0, gap_windows=0,
                observed_first=None, observed_last=None)


def _audit_day(value, start, end):
    if (type(value) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)
            or not start <= as_day(value) <= end):
        raise DownloadError("invalid audit date")
    return value


def _audit_result(counts, result, task):
    """Reconcile record metadata after immutable shard byte verification.

    Candidate gap lists remain metadata, not independently reconstructed market
    sessions. Existing archive windows still require separate archive audit.
    """
    status = result["status"]
    start, end = as_day(task["start"]), as_day(task["end"])
    planned = task.get("status")
    if (planned == "existing") != (status == "existing") or (
            planned == "unavailable" and status != "unavailable"):
        raise DownloadError("audit task status mismatch")
    gaps = result.get("weekday_without_candle")
    intraday = result.get("intraday_gap_intervals")
    if (not isinstance(gaps, list) or type(intraday) is not int or intraday < 0
            or any(not isinstance(day, str) for day in gaps)):
        raise DownloadError("invalid audit gap metadata")
    for day in gaps:
        _audit_day(day, start, end)
        if as_day(day).weekday() >= 5:
            raise DownloadError("invalid audit gap metadata")
    if gaps != sorted(set(gaps)) or (status == "existing" and (gaps or intraday)):
        raise DownloadError("invalid audit gap metadata")
    first, last = result.get("first_date"), result.get("last_date")
    if status == "priced":
        _audit_day(first, start, end)
        _audit_day(last, start, end)
        # verify_shard already compared these dates against immutable bytes.
        # Require them, rather than permitting silently absent shard metadata.
        shard_firsts, shard_lasts = [], []
        for shard in result["shards"]:
            shard_firsts.append(_audit_day(shard.get("first_date"), start, end))
            shard_lasts.append(_audit_day(shard.get("last_date"), start, end))
        if (first != min(shard_firsts) or last != max(shard_lasts)
                or any(a > b for a, b in zip(shard_firsts, shard_lasts))):
            raise DownloadError("audit record date mismatch")
    elif first is not None or last is not None:
        raise DownloadError("audit record date mismatch")
    counts["tasks"] += 1
    counts[status if status != "unavailable" else "missing"] += 1
    counts["rows"] += result["rows"]
    if status == "unavailable" or gaps or intraday:
        counts["gap_windows"] += 1
    if first is not None:
        counts["observed_first"] = min(counts["observed_first"] or first, first)
        counts["observed_last"] = max(counts["observed_last"] or last, last)


def reconcile_v1_verification_slices(slices):
    """Combine contiguous verified slices for one final v1 manifest.

    Caller supplies successful aggregate-only verify job outputs, in offset
    order. No requests, raw data, paths, credentials or repository mutation.
    """
    if not isinstance(slices, list) or not slices:
        raise DownloadError("audit slices missing")
    if any(not isinstance(item, dict) for item in slices):
        raise DownloadError("invalid audit slice")
    first = slices[0]
    expected, digest = first.get("manifest_summary"), first.get("manifest_sha256")
    if (not isinstance(expected, dict) or expected.get("status") not in
            ("complete", "complete_with_gaps") or
            not re.fullmatch(r"[a-f0-9]{64}", str(digest))):
        raise DownloadError("audit requires final manifest")
    n = expected.get("tasks")
    if type(n) is not int or n < 1:
        raise DownloadError("invalid audit task count")
    totals, offset = _audit_counts(), 0
    for i, item in enumerate(slices):
        if (item.get("status") != "verified_slice" or item.get("manifest_sha256") != digest
                or item.get("manifest_summary") != expected or item.get("segment") != expected.get("segment")
                or type(item.get("offset")) is not int or item["offset"] != offset
                or item.get("manifest_tasks") != n):
            raise DownloadError("audit slice mismatch")
        c = item.get("verified_summary")
        if not isinstance(c, dict) or set(c) != set(totals):
            raise DownloadError("invalid audit slice totals")
        for k in ("tasks", "priced", "existing", "missing", "rows", "gap_windows"):
            if type(c[k]) is not int or c[k] < 0:
                raise DownloadError("invalid audit slice totals")
            totals[k] += c[k]
        if (not 1 <= c["tasks"] <= MAX_TASKS or c["tasks"] != item.get("verified_tasks")
                or c["rows"] != item.get("verified_rows")
                or c["priced"] + c["existing"] + c["missing"] != c["tasks"]
                or not c["missing"] <= c["gap_windows"] <= c["tasks"]
                or c["rows"] < c["priced"]):
            raise DownloadError("invalid audit slice totals")
        a, b = c["observed_first"], c["observed_last"]
        if c["priced"]:
            _audit_day(a, as_day(expected["start"]), as_day(expected["end"]))
            _audit_day(b, as_day(expected["start"]), as_day(expected["end"]))
            if a > b:
                raise DownloadError("invalid audit slice dates")
            totals["observed_first"] = min(totals["observed_first"] or a, a)
            totals["observed_last"] = max(totals["observed_last"] or b, b)
        elif a is not None or b is not None or c["rows"]:
            raise DownloadError("invalid audit slice dates")
        offset += c["tasks"]
        if offset > n or item.get("next_offset") != (offset if offset < n else None):
            raise DownloadError("audit slice offset mismatch")
        if offset == n and i != len(slices) - 1:
            raise DownloadError("extra audit slice")
    if offset != n or any(expected.get(k) != v for k, v in totals.items()):
        raise DownloadError("audit aggregate mismatch")
    predicted = "complete_with_gaps" if totals["gap_windows"] or not (totals["priced"] or totals["existing"]) else "complete"
    if expected["status"] != predicted:
        raise DownloadError("audit aggregate status mismatch")
    return dict(status="verified_manifest_metadata", manifest_sha256=digest,
                segment=expected["segment"], **totals)


def verify_segment(store, segment, offset=0):
    """Read-only bounded audit of persisted task manifests and gzip shards.

    Validate a slice of <=MAX_TASKS completed task records, never discover
    or download new market data. Repeat using next_offset if necessary.
    """
    if segment not in SEGMENTS or type(offset) is not int or offset < 0:
        raise DownloadError("invalid manifest audit selection")
    store.require_marker(same_run=True)
    state = store.read_json(state_path(segment))
    if state is None:
        raise DownloadError("segment manifest unavailable")
    validate_state(state, segment)
    universe_doc = store.read_json(state["universe_path"])
    if (not isinstance(universe_doc, dict)
            or stable(universe_doc.get("universe")) != state["universe_hash"]):
        raise DownloadError("private universe verification failed")
    if offset > state["tasks"]:
        raise DownloadError("verification offset exceeds completed tasks")
    stop = min(state["tasks"], offset + MAX_TASKS)
    checked, count, rows = 0, 0, 0
    counts = _audit_counts()
    manifest_hash = stable(state)
    seen = set()
    plans = [dict(pl, committed=pl["tasks"]) for pl in state["completed_plans"]]
    if state.get("generation"):
        committed = state["page"] * PAGE + state["task_index"]
        if committed:
            plans.append(dict(prefix=plan_prefix(segment, state),
                              pages=state["pages"], tasks=state["plan_tasks"],
                              committed=min(state["plan_tasks"], committed)))
    for pl in plans:
        if count >= stop:
            break
        if count + pl["committed"] <= offset:
            count += pl["committed"]
            continue
        for page_num in range(pl["pages"]):
            if count >= stop:
                break
            page = store.read_json(f'{pl["prefix"]}/{page_num:05d}.json')
            tasks = page.get("tasks") if isinstance(page, dict) else None
            if not isinstance(tasks, list) or not 0 < len(tasks) <= PAGE:
                raise DownloadError("invalid private plan page")
            for task in tasks[:max(0, pl["committed"] - page_num * PAGE)]:
                if count >= stop:
                    break
                if count >= offset:
                    if task.get("segment") != segment:
                        raise DownloadError("manifest segment mismatch")
                    ident = stable(task)
                    r = verified_result(store, store.read_json(task_path(segment, ident)), task, ident)
                    if ident in seen:
                        raise DownloadError("duplicate audit task")
                    seen.add(ident)
                    _audit_result(counts, r, task)
                    rows += r["rows"]
                    checked += 1
                count += 1
    if checked != stop - offset:
        raise DownloadError("manifest audit coverage mismatch")
    # Re-read the checkpoint to reject mutation during this bounded slice.
    if stable(store.read_json(state_path(segment))) != manifest_hash:
        raise DownloadError("audit manifest changed")
    # Only fixed aggregate fields and a digest are emitted. Raw task IDs,
    # instruments, paths and candle rows never appear in the public summary.
    summary = dict(segment=segment, status=state["status"], start=state["start"],
                   end=state["end"], **{key: state[key] for key in counts})
    for value in (summary["observed_first"], summary["observed_last"]):
        if value is not None:
            _audit_day(value, START, as_day(state["end"]))
    result = dict(segment=segment, status="verified_slice", offset=offset,
                  verified_tasks=checked, verified_rows=rows,
                  next_offset=stop if stop < state["tasks"] else None,
                  manifest_tasks=state["tasks"], manifest_sha256=manifest_hash,
                  manifest_summary=summary, verified_summary=counts)
    if state["status"] != "in_progress" and offset == 0 and result["next_offset"] is None:
        reconcile_v1_verification_slices([result])
    return result


def public_summary(state):
    # Only aggregate coverage metadata is suitable for issue #172.
    return {k: state[k] for k in ("segment", "status", "start", "end", "observed_first", "observed_last",
                                  "tasks", "priced", "existing", "missing", "rows", "gap_windows")}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("check", "repair_index_options", "stock_options_while_index_paused", *SEGMENTS, *INDEPENDENT_RESEARCH_MODES))
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--offset", type=int, default=0)
    args = parser.parse_args(argv)
    # Reject local runs, pull requests, schedules and unreviewed branch runs
    # independent of Actions-side conditions; no API client before this check.
    if (os.environ.get("GITHUB_ACTIONS") != "true"
            or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or os.environ.get("GITHUB_REF") != "refs/heads/main"
            or os.environ.get("GITHUB_REPOSITORY", "").lower() != "raktechx/raking-trading-dashboard"):
        print("FAIL")
        return 1
    try:
        # v1 preserves legacy layout and audits, buffering only capture writes.
        # Later segments retain their reviewed schema2 capture/audit path.
        from . import backtest_download_batch as batched
        from . import backtest_download_v1_batch as buffered_v1
        from .backtest_batch_store import BatchStore
        from . import backtest_index_recovery as recovery
        repair = args.mode == recovery.MODE
        paused_index = args.mode == batched.PAUSED_INDEX_MODE
        independent = args.mode in INDEPENDENT_RESEARCH_MODES
        if independent and (args.verify_only or args.offset != 0):
            raise DownloadError("invalid independent capture segment")
        if paused_index and (args.verify_only or args.offset != 0):
            raise DownloadError("invalid paused index capture segment")
        high_volume = args.mode in batched.HIGH_VOLUME or paused_index or independent
        buffered = args.mode in SEGMENTS[:2] and not args.verify_only
        store_class = BatchStore if high_volume or buffered or repair else PrivateStore
        store = store_class(os.environ.get("DATA_REPO_TOKEN"))
        if args.mode == "check":
            store.safe_check()
            print("PASS")
            return 0
        store.require_marker(same_run=True)
        if repair:
            if args.offset != 0:
                raise DownloadError("index options timestamp recovery integrity failed")
            if args.verify_only:
                print(json.dumps(recovery.verify(store), sort_keys=True))
                return 0
        if args.verify_only:
            verify = batched.verify_segment if high_volume else verify_segment
            print(json.dumps(verify(store, args.mode, args.offset), sort_keys=True))
            return 0
        token = os.environ.get("UPSTOX_ANALYTICS_TOKEN") or os.environ.get("UPSTOX_ACCESS_TOKEN")
        if not token:
            print("FAIL: provider credential unavailable")
            return 1
        if repair:
            print(json.dumps(recovery.run(store, Provider(token)), sort_keys=True))
            return 0
        overlay = recovery.require_recovery(store) if args.mode == "index_options" else None
        provider = Provider(token)
        capture = batched.run_segment if high_volume else buffered_v1.run_segment
        if paused_index:
            status = capture(store, provider, "stock_options", paused_index=True)
        elif independent:
            status = capture(store, provider, INDEPENDENT_RESEARCH_MODES[args.mode], independent=True)
        else:
            status = capture(store, provider, args.mode)
        result = public_summary(status)
        if independent:
            result["capture_mode"] = "independent_research"
        if paused_index:
            result["index_options_status"] = "paused_in_progress"
        if overlay is not None:
            result["recovery_overlay"] = overlay
            result["effective_tasks"] = status["tasks"]
            result["effective_priced"] = status["priced"] + overlay["priced"]
            result["effective_missing"] = status["missing"] - overlay["priced"]
            result["effective_rows"] = status["rows"] + overlay["rows"]
        print(json.dumps(result, sort_keys=True))
        return 0
    except ProviderError as exc:
        # Never print exception messages, payloads, URLs or untrusted codes.
        # Only fixed sanitized labels allow the operator to distinguish
        # missing entitlement from a rate-limit retry or malformed evidence.
        category = {
            "upstox_plus_required": "provider Plus entitlement unavailable",
            "upstox_authentication_or_scope_failed": "provider authentication/scope unavailable",
            "upstox_key_missing": "provider credential unavailable",
            "upstox_rate_limited": "provider rate limited; retry later",
            "upstox_temporarily_unavailable": "provider temporarily unavailable",
            "upstox_network_error": "provider network unavailable",
            "upstox_bad_request": "provider request rejected",
        }.get(exc.code, "provider access or response unavailable")
        print("FAIL" if args.mode == "check" else f"FAIL: {category}")
        return 1
    except StoreError as exc:
        diagnostic = check_diagnostic(exc)
        if args.mode != "check" and diagnostic == "private storage verification failed":
            # Lookup fixed internal messages only, never echo arbitrary text.
            diagnostic = {
                "immutable private shard differs": "immutable shard differs",
                "immutable private manifest differs": "immutable manifest differs",
                "private file integrity mismatch": "private file integrity mismatch",
                "private write readback failed": "private checkpoint write readback failed",
                "invalid private file metadata": "invalid private file metadata",
                "invalid private file response": "invalid private file response",
                "private content exceeds limit": "private content size limit",
                "private checkpoint changed; reload before retry": "private checkpoint changed",
                "private immutable batch file differs": "immutable private batch file differs",
                "private v1 buffer exceeds batch bounds": "private v1 buffer size limit",
                "private v1 buffer readback failed": "private v1 buffer readback failed",
                "private branch changed; reload before retry": "private branch changed",
                "private storage safe check required": "private safety proof missing",
                "current workflow safe check required": "current safety proof missing",
            }.get(exc.args[0] if len(exc.args) == 1 and type(exc.args[0]) is str else "",
                  "private storage verification failed")
        print(f"FAIL: {diagnostic}")
        return 1
    except DownloadError as exc:
        # Static labels, never provider content, instrument, path, or exception text.
        category = {
            "invalid segment checkpoint": "invalid segment checkpoint",
            "invalid checkpoint count": "invalid checkpoint counts",
            "inconsistent checkpoint counts": "inconsistent checkpoint counts",
            "private universe verification failed": "private universe integrity failed",
            "missing or invalid private plan page": "invalid plan page",
            "invalid plan cursor": "invalid plan cursor",
            "empty discovery plan; no coverage verdict": "empty discovery plan",
            "empty discovery plan": "empty discovery plan",
            "unordered or duplicate candles": "unordered or duplicate candle timestamps",
            "candle outside requested window": "candle outside requested window",
            "naive candle timestamp": "candle timezone missing",
            "private shard verification failed": "private shard integrity failed",
            "audit aggregate mismatch": "private audit aggregate mismatch",
            "audit manifest changed": "private audit manifest changed",
            "private task manifest readback failed": "task manifest readback failed",
            "segment manifest readback failed": "segment manifest readback failed",
            "previous segment not complete": "previous segment incomplete",
            "paused index checkpoint mismatch": "paused index checkpoint mismatch",
            "invalid paused index capture segment": "invalid paused index capture segment",
            "invalid independent capture segment": "invalid independent capture segment",
            "independent prior checkpoint missing": "independent prior checkpoint missing",
            "independent checkpoint invalid": "independent checkpoint invalid",
            "independent checkpoint changed": "independent checkpoint changed",
            "batched checkpoint readback failed": "batched checkpoint readback failed",
            "private bundle checksum mismatch": "private bundle integrity failed",
            "index options timestamp recovery integrity failed": "index options recovery not verified or integrity failed",
        }.get(exc.args[0] if len(exc.args) == 1 and type(exc.args[0]) is str else "",
              "private checkpoint verification failed")
        print("FAIL" if args.mode == "check" else f"FAIL: {category}")
        return 1
    except Exception:
        print("FAIL")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
