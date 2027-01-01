"""#176 high-volume private capture. Original v1 stocks/index spot remain intact.

Bundle many provider windows in deterministic gzip files (task_id column),
publish batch + per-task manifest + cursor in one private Git transaction.
A failed or interrupted transaction never advances the visible cursor.
"""
from __future__ import annotations

import copy
import csv
from datetime import datetime, date, timedelta
import gzip
import hashlib
import io
import json
import os
import re
import time

from . import backtest_download as v1
from .backtest_download_provider import ProviderError
from .backtest_batch_store import json_bytes, shard_bytes

HIGH_VOLUME = v1.SEGMENTS[2:]
BATCH_TASKS = 25
MAX_TASKS = 600
MAX_SECONDS = 1500
SHARD_ROWS = 5000
FIELDS = ("task_id", *v1.FIELDS)


def state_path(segment):
    return v1.state_path(segment)


def batch_path(segment, index):
    return f"{v1.ROOT}/{segment}/batches/{index:07d}/manifest.json"


def validate_state(state, segment):
    """Validate batched schema and retain all v1 counter/plan invariants."""
    if not isinstance(state, dict) or state.get("schema") != 2:
        raise v1.DownloadError("invalid batched checkpoint")
    v1.validate_state(dict(state, schema=1), segment)
    n = state.get("batch_count")
    if type(n) is not int or n < 0 or n > state["tasks"]:
        raise v1.DownloadError("invalid batch count")
    tip = state.get("batch_tip")
    if (n == 0) != (tip is None):
        raise v1.DownloadError("invalid batch chain tip")
    if n:
        v1.validate_id(tip)
    return state


PAUSED_INDEX_MODE = "stock_options_while_index_paused"
PAUSED_INDEX_BLOB = "4238bb3b9653de023d5018e3504bf28b77340736"
PAUSED_INDEX_OVERLAY = "b3ebc29c21c47e00540f0fb79efbe21ed8c602c1"


def _pinned_checkpoint(store, path, expected):
    raw = store.read_bytes(path)
    if not isinstance(raw, bytes):
        raise v1.DownloadError("paused index checkpoint mismatch")
    digest = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw,
                          usedforsecurity=False).hexdigest()
    if digest != expected:
        raise v1.DownloadError("paused index checkpoint mismatch")
    try:
        return json.loads(raw)
    except (ValueError, UnicodeError):
        raise v1.DownloadError("paused index checkpoint mismatch") from None


def require_frozen_index(store):
    """One exact, explicitly paused SENSEX prefix; never declare it complete."""
    index = validate_state(_pinned_checkpoint(
        store, state_path("index_options"), PAUSED_INDEX_BLOB), "index_options")
    if (index["status"] != "in_progress" or index["symbol_index"] != 2
            or index["tasks"] != 43369 or index["batch_count"] != 1743):
        raise v1.DownloadError("paused index checkpoint mismatch")
    overlay = _pinned_checkpoint(
        store, f"{v1.ROOT}/index_options/recovery-expired-day-v1/manifest.json",
        PAUSED_INDEX_OVERLAY)
    if not isinstance(overlay, dict):
        raise v1.DownloadError("paused index checkpoint mismatch")


def prior_complete(store, segment, *, paused_index=False):
    if paused_index and segment != "stock_options":
        raise v1.DownloadError("invalid paused index capture segment")
    for prior in v1.SEGMENTS[:v1.SEGMENTS.index(segment)]:
        if paused_index and prior == "index_options":
            require_frozen_index(store)
            continue
        state = store.read_json(state_path(prior))
        if state is None:
            raise v1.DownloadError("previous segment not complete")
        check = v1.validate_state if prior not in HIGH_VOLUME else validate_state
        if check(state, prior)["status"] not in ("complete", "complete_with_gaps"):
            raise v1.DownloadError("previous segment not complete")


def independent_snapshot(store, segment):
    """Validate and freeze every non-target manifest for one independent run."""
    if segment not in v1.INDEPENDENT_RESEARCH_MODES.values():
        raise v1.DownloadError("invalid independent capture segment")
    frozen = {}
    for other in v1.SEGMENTS:
        if other == segment:
            continue
        path = state_path(other)
        raw = store.read_bytes(path)
        frozen[path] = raw
        if raw is None:
            if other not in v1.INDEPENDENT_RESEARCH_MODES.values():
                raise v1.DownloadError("independent prior checkpoint missing")
            continue
        if not isinstance(raw, bytes):
            raise v1.DownloadError("independent checkpoint invalid")
        try:
            state = json.loads(raw)
        except (ValueError, UnicodeError):
            raise v1.DownloadError("independent checkpoint invalid") from None
        check = v1.validate_state if other not in HIGH_VOLUME else validate_state
        state = check(state, other)
        if other in v1.SEGMENTS[:2] and state["status"] not in ("complete", "complete_with_gaps"):
            raise v1.DownloadError("previous segment not complete")
    overlay_path = f"{v1.ROOT}/index_options/recovery-expired-day-v1/manifest.json"
    overlay = _pinned_checkpoint(store, overlay_path, PAUSED_INDEX_OVERLAY)
    if not isinstance(overlay, dict) or overlay.get("status") != "verified":
        raise v1.DownloadError("independent checkpoint invalid")
    frozen[overlay_path] = store.read_bytes(overlay_path)
    # Ensure the exact overlay checked above did not change between reads.
    raw = frozen[overlay_path]
    if not isinstance(raw, bytes) or hashlib.sha1(
            b"blob " + str(len(raw)).encode() + b"\0" + raw,
            usedforsecurity=False).hexdigest() != PAUSED_INDEX_OVERLAY:
        raise v1.DownloadError("independent checkpoint changed")
    return frozen


def require_independent_unchanged(store, frozen):
    for path, expected in frozen.items():
        if store.read_bytes(path) != expected:
            raise v1.DownloadError("independent checkpoint changed")


def _ranges(dates):
    """Compact exact candidate weekday list into inclusive consecutive ranges."""
    result = []
    for s in dates:
        d = date.fromisoformat(s)
        if result and date.fromisoformat(result[-1][1]) + timedelta(days=1) == d:
            result[-1][1] = s
        else:
            result.append([s, s])
    return result


def observe(provider, task):
    """Fetch without writing; rejected metadata and missing rows remain explicit."""
    reason = None
    if task.get("status") in ("unavailable", "existing"):
        rows = []
        reason = task.get("reason") or "provider_unavailable"
    elif task.get("status") == "ready":
        try:
            rows = provider.fetch(task)
        except ProviderError as exc:
            if exc.fatal or exc.retryable:
                raise
            rows, reason = [], exc.code
    else:
        raise v1.DownloadError("unknown task state")
    status = "priced" if rows else "existing" if task.get("status") == "existing" else "unavailable"
    if not rows and reason is None:
        reason = "no_observed_candles"
    if status == "existing" or task.get("coverage_scope") in ("expiry_discovery", "contract_discovery"):
        gaps = dict(first_date=None, last_date=None, weekday_without_candle=[],
                    intraday_gap_intervals=0,
                    gap_definition="Existing archive or unavailable discovery bounds; not a candle-session gap.")
    else:
        gaps = v1.gap_summary(task, rows)
    days = gaps.pop("weekday_without_candle")
    gaps["weekday_without_candle_count"] = len(days)
    gaps["weekday_without_candle_ranges"] = _ranges(days)
    ident = v1.stable(task)
    entries = [dict(r, task_id=ident) for r in rows]
    return dict(id=ident, task=task, status=status, reason=reason,
                rows=len(rows), **gaps), entries


def tally(state, entries):
    for r in entries:
        state["tasks"] += 1
        state[r["status"] if r["status"] in ("priced", "existing") else "missing"] += 1
        state["rows"] += r["rows"]
        if r["status"] == "unavailable" or r["weekday_without_candle_count"] or r["intraday_gap_intervals"]:
            state["gap_windows"] += 1
        if r["first_date"]:
            state["observed_first"] = min(state["observed_first"] or r["first_date"], r["first_date"])
            state["observed_last"] = max(state["observed_last"] or r["last_date"], r["last_date"])


def publish_batch(store, state, tasks, entries, rows, *, page_length=None):
    """Publish one immutable batch atomically along with updated private cursor."""
    before = copy.deepcopy(state)
    segment, index = state["segment"], state["batch_count"]
    if not tasks or len(tasks) != len(entries) or len(tasks) > BATCH_TASKS:
        raise v1.DownloadError("invalid batch size")
    if any(t.get("segment") != segment for t in tasks):
        raise v1.DownloadError("unexpected batch segment")
    if any(e["task"] != t or e["id"] != v1.stable(t) for e,t in zip(entries,tasks)):
        raise v1.DownloadError("batch task identity mismatch")
    if len({e["id"] for e in entries}) != len(entries):
        raise v1.DownloadError("duplicate batch task")
    if sum(e["rows"] for e in entries) != len(rows):
        raise v1.DownloadError("batch row count mismatch")
    files, shards = {}, []
    prefix = batch_path(segment, index).rsplit("/",1)[0]
    for i in range(0, len(rows), SHARD_ROWS):
        shard = f"{prefix}/candles-{i//SHARD_ROWS:04d}.csv.gz"
        blob, metadata = shard_bytes(rows[i:i+SHARD_ROWS], FIELDS)
        files[shard] = blob
        shards.append(dict(metadata, path=shard))
    manifest = dict(schema=2, segment=segment, batch=index,
                    previous_hash=state["batch_tip"], first_task_offset=state["tasks"],
                    task_count=len(tasks), rows=len(rows), entries=entries, shards=shards)
    files[batch_path(segment,index)] = json_bytes(manifest)
    next_state=copy.deepcopy(state)
    tally(next_state, entries)
    next_state["task_index"] += len(tasks)
    if page_length is not None:
        if type(page_length) is not int or not 0 < page_length <= v1.PAGE or next_state["task_index"] > page_length:
            raise v1.DownloadError("invalid batch plan boundary")
        if next_state["task_index"] == page_length:
            # Advance atomically with the final batch instead of a second
            # cursor-only Git transaction. Older boundary cursors still resume.
            next_state.update(page=state["page"] + 1, task_index=0)
    next_state["batch_count"] += 1
    next_state["batch_tip"] = v1.stable(manifest)
    validate_state(next_state, segment)
    cursor = state_path(segment)
    files[cursor] = json_bytes(next_state)
    # Actual remote readback is required by BatchStore before returning success.
    # On failure the caller stops; next dispatch reloads the visible cursor.
    store.commit_batch(files, cursor_path=cursor, expected_cursor=before)
    state.clear()
    state.update(next_state)


def persist_cursor(store,state,before):
    """All mutable batched cursors use the same stale-parent-safe transaction."""
    path=state_path(state["segment"])
    store.commit_batch({path:json_bytes(state)},cursor_path=path,expected_cursor=before)


def discover_plan(store,provider,segment,state,universe,deadline):
    """Immutable paged discovery, then atomic activation of the plan pointer."""
    if time.monotonic()>=deadline:
        return False
    symbol=universe[state["symbol_index"]]
    suffix=re.sub(r"[^a-zA-Z0-9_-]","",os.environ.get("GITHUB_RUN_ID","local")+"-"+os.environ.get("GITHUB_RUN_ATTEMPT","0"))
    generation=suffix+"-"+str(time.monotonic_ns())
    before=copy.deepcopy(state)
    prefix=v1.plan_prefix(segment,dict(state,generation=generation))
    page,total,chunk=0,0,[]
    for task in provider.list_tasks(segment,v1.START,v1.as_day(state["end"]),universe=[symbol]):
        if time.monotonic()>=deadline:
            return False
        if task.get("segment")!=segment:
            raise v1.DownloadError("unexpected segment in plan")
        chunk.append(task);total+=1
        if len(chunk)==v1.PAGE:
            store.write_json(f"{prefix}/{page:05d}.json",{"tasks":chunk},immutable=True)
            page+=1;chunk=[]
    if chunk:
        store.write_json(f"{prefix}/{page:05d}.json",{"tasks":chunk},immutable=True)
        page+=1
    if not total:
        raise v1.DownloadError("empty discovery plan")
    state.update(generation=generation,pages=page,plan_tasks=total,page=0,task_index=0)
    persist_cursor(store,state,before)
    return True


def run_segment(store, provider, segment, *, max_tasks=MAX_TASKS, seconds=MAX_SECONDS, today=None, paused_index=False, independent=False):
    if segment not in HIGH_VOLUME or not 1 <= max_tasks <= MAX_TASKS or not 1 <= seconds <= MAX_SECONDS:
        raise v1.DownloadError("invalid high-volume segment")
    store.require_marker(same_run=True)
    if independent and paused_index:
        raise v1.DownloadError("invalid independent capture segment")
    frozen = independent_snapshot(store, segment) if independent else None
    if not independent:
        prior_complete(store, segment, paused_index=paused_index)
    path = state_path(segment)
    state = store.read_json(path)
    if state is None:
        end = today or datetime.now(v1.TZ).date()
        universe_path = f"{v1.ROOT}/{segment}/universe.json"
        existing = store.read_json(universe_path)
        universe = existing.get("universe") if existing else provider.universe(segment)
        if not isinstance(universe, list) or not universe:
            raise v1.DownloadError("universe unavailable")
        store.write_json(universe_path, {"universe": universe}, immutable=True)
        state = dict(schema=2, segment=segment, start=v1.START.isoformat(), end=end.isoformat(),
                     universe_path=universe_path, universe_count=len(universe), universe_hash=v1.stable(universe),
                     completed_plans=[], symbol_index=0, generation=None, page=0, task_index=0,
                     tasks=0, priced=0, existing=0, missing=0, rows=0, gap_windows=0,
                     observed_first=None, observed_last=None, status="in_progress",
                     batch_count=0,batch_tip=None)
        persist_cursor(store,state,None)
    validate_state(state,segment)
    if state["status"] != "in_progress":
        if frozen is not None:
            require_independent_unchanged(store, frozen)
        return state
    u = store.read_json(state["universe_path"])
    universe = u.get("universe") if isinstance(u,dict) else None
    if not isinstance(universe,list) or len(universe) != state["universe_count"] or v1.stable(universe) != state["universe_hash"]:
        raise v1.DownloadError("private universe verification failed")
    deadline, processed = time.monotonic()+seconds,0
    cached_page_path, cached_page = None, None
    while state["symbol_index"] < len(universe) and processed < max_tasks:
        if time.monotonic() >= deadline:
            break
        # In stock-first independent futures mode, stop before the first
        # index identity; normal futures capture can later resume this cursor.
        if independent and segment == "futures" and universe[state["symbol_index"]].get("kind") == "index":
            break
        if paused_index:
            require_frozen_index(store)
        if not state.get("generation") and not discover_plan(store,provider,segment,state,universe,deadline):
            break
        prefix = v1.plan_prefix(segment,state)
        if state["page"] >= state["pages"]:
            before=copy.deepcopy(state)
            state["completed_plans"].append(dict(prefix=prefix,pages=state["pages"],tasks=state["plan_tasks"]))
            state.update(symbol_index=state["symbol_index"]+1,generation=None,page=0,task_index=0)
            persist_cursor(store,state,before)
            continue
        page_path = f"{prefix}/{state['page']:05d}.json"
        if page_path != cached_page_path:
            # Discovery pages are immutable, and one writer owns this run.
            cached_page = store.read_json(page_path)
            cached_page_path = page_path
        planned = cached_page.get("tasks") if isinstance(cached_page,dict) else None
        if not isinstance(planned,list) or not 0 < len(planned) <= v1.PAGE or state["task_index"] > len(planned):
            raise v1.DownloadError("invalid private plan")
        cursor = state["task_index"]
        if cursor == len(planned):
            before=copy.deepcopy(state)
            state.update(page=state["page"]+1,task_index=0)
            persist_cursor(store,state,before)
            continue
        count = min(BATCH_TASKS,max_tasks-processed,len(planned)-cursor)
        selected, entries, rows = [],[],[]
        for task in planned[cursor:cursor+count]:
            if time.monotonic()>=deadline:
                break
            if task.get("segment")!=segment:
                raise v1.DownloadError("invalid plan segment")
            result,data=observe(provider,task)
            selected.append(task);entries.append(result);rows.extend(data)
        if not selected:
            break
        if paused_index:
            require_frozen_index(store)
        if frozen is not None:
            require_independent_unchanged(store, frozen)
        publish_batch(store,state,selected,entries,rows,page_length=len(planned))
        processed+=len(selected)
    if state["symbol_index"]==len(universe):
        before=copy.deepcopy(state)
        state["status"]="complete_with_gaps" if state["gap_windows"] or not(state["priced"] or state["existing"]) else "complete"
        validate_state(state,segment)
        persist_cursor(store,state,before)
    if store.read_json(path)!=state:
        raise v1.DownloadError("batched checkpoint readback failed")
    if paused_index:
        require_frozen_index(store)
    if frozen is not None:
        require_independent_unchanged(store, frozen)
    return state


def verify_batch(store, segment, index, previous_hash, start_offset, *, manifest_path=None):
    path = manifest_path or batch_path(segment,index)
    m=store.read_json(path)
    if (not isinstance(m,dict) or m.get("schema")!=2 or m.get("batch")!=index
            or m.get("segment")!=segment or m.get("previous_hash")!=previous_hash
            or m.get("first_task_offset")!=start_offset
            or not isinstance(m.get("entries"),list) or not 1<=len(m["entries"])<=BATCH_TASKS
            or m.get("task_count")!=len(m["entries"]) or not isinstance(m.get("shards"),list)):
        raise v1.DownloadError("invalid batch manifest")
    expected={}
    for e in m["entries"]:
        ident=v1.validate_id(e.get("id"))
        if (ident in expected or ident!=v1.stable(e.get("task"))
                or not isinstance(e.get("task"),dict) or e["task"].get("segment")!=segment
                or type(e.get("rows")) is not int or e["rows"]<0
                or e.get("status") not in ("priced","existing","unavailable")
                or (e["status"]=="priced")!=(e["rows"]>0)):
            raise v1.DownloadError("invalid per-task manifest")
        expected[ident]=dict(rows=e["rows"],first=e["first_date"],last=e["last_date"])
    actual={i:dict(rows=0,first=None,last=None) for i in expected}
    prefix=path.rsplit("/",1)[0]
    for i,shard in enumerate(m["shards"]):
        p=f"{prefix}/candles-{i:04d}.csv.gz"
        if shard.get("path")!=p:
            raise v1.DownloadError("invalid shard path")
        data=store.read_bytes(p)
        if data is None or hashlib.sha256(data).hexdigest()!=shard.get("sha256"):
            raise v1.DownloadError("private bundle checksum mismatch")
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
                raw=stream.read(32*1024*1024+1)
            if len(raw)>32*1024*1024:
                raise v1.DownloadError("private bundle too large")
            reader=csv.DictReader(io.StringIO(raw.decode()))
            if tuple(reader.fieldnames or ())!=FIELDS:
                raise v1.DownloadError("unexpected bundle schema")
            shard_count=0;first=last=None
            for r in reader:
                d=date.fromisoformat(r["timestamp"][:10]).isoformat()
                out=actual[r["task_id"]]
                out["rows"]+=1
                out["first"]=min(out["first"] or d,d)
                out["last"]=max(out["last"] or d,d)
                shard_count+=1;first=min(first or d,d);last=max(last or d,d)
            if (shard_count,first,last,len(data))!=(shard["rows"],shard["first_date"],shard["last_date"],shard["bytes"]):
                raise v1.DownloadError("bundle metadata mismatch")
        except (OSError,EOFError,UnicodeError,ValueError,KeyError,csv.Error):
            raise v1.DownloadError("invalid bundle") from None
    if expected!=actual or sum(r["rows"] for r in actual.values())!=m.get("rows"):
        raise v1.DownloadError("per-contract row/date mismatch")
    return m


def verify_segment(store,segment,offset=0):
    """For schema2, offset is a batch sequence index; audit <=100 tasks/run."""
    store.require_marker(same_run=True)
    state=validate_state(store.read_json(state_path(segment)),segment)
    universe=store.read_json(state["universe_path"])
    if (not isinstance(universe,dict) or not isinstance(universe.get("universe"),list)
            or len(universe["universe"])!=state["universe_count"] or v1.stable(universe["universe"])!=state["universe_hash"]):
        raise v1.DownloadError("private universe verification failed")
    if type(offset) is not int or not 0<=offset<=state["batch_count"]:
        raise v1.DownloadError("invalid batch audit offset")
    prev_hash,task_offset=None,0
    if offset:
        prev=store.read_json(batch_path(segment,offset-1))
        if not isinstance(prev,dict) or prev.get("batch")!=offset-1:
            raise v1.DownloadError("invalid previous batch")
        prev_hash=v1.stable(prev)
        task_offset=prev["first_task_offset"]+prev["task_count"]
    checked=rows=0
    budget=max(1,v1.MAX_TASKS//BATCH_TASKS)
    stop=min(state["batch_count"],offset+budget)
    for i in range(offset,stop):
        m=verify_batch(store,segment,i,prev_hash,task_offset)
        checked+=m["task_count"];rows+=m["rows"]
        task_offset+=m["task_count"];prev_hash=v1.stable(m)
    if stop==state["batch_count"] and (prev_hash!=state["batch_tip"] or task_offset!=state["tasks"]):
        raise v1.DownloadError("batch chain tip mismatch")
    return dict(segment=segment,status="verified_slice",offset=offset,
                verified_tasks=checked,verified_rows=rows,
                next_offset=stop if stop<state["batch_count"] else None,
                manifest_tasks=state["tasks"],offset_unit="batch")
