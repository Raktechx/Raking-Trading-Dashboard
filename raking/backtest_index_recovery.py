"""One-time, private-only replay of the audited Dec 27 index-option failure.

The original schema2 chain and its denominator are immutable. Successful
repair rows live in a separately chained overlay with the same task ids.
No API calls or store mutation occur until the source prefix is reconciled.
"""
from __future__ import annotations

import copy
import csv
from datetime import date
import gzip
import hashlib
import io
import time

from . import backtest_download as v1
from . import backtest_download_batch as batched
from .backtest_batch_store import json_bytes, shard_bytes
from .backtest_download_provider import Provider

MODE = "repair_index_options"
SEGMENT = "index_options"
ROOT = f"{v1.ROOT}/{SEGMENT}/recovery-expired-day-v1"
CURSOR = f"{ROOT}/manifest.json"
BASE_TASKS = 400
BASE_BATCHES = 16
REJECTS = 372
BASE_HASH = "2424ca997abdda30f5b9afc4cfa39fc1537e3175c3b014c6f979eb09ddc0562f"
BASE_TIP = "2477bdcf81bc17caa102a8c83691c4b395963bbd702ccebb3568246c76d7be01"
BASE_UNIVERSE = "14dc52afc058c09b460e03705a0a6d7f912320857c2277634931a7094d668820"
BASE_PLAN = "52057626400-1-84338085908"
MAX_TASKS = 100


def fail():
    raise v1.DownloadError("index options timestamp recovery integrity failed")


def manifest_path(i):
    return f"{ROOT}/batches/{i:07d}/manifest.json"


def candidates(store, *, allow_advanced=False):
    """Reconcile original chain, exact 400-task frozen plan, and rejects."""
    state = batched.validate_state(store.read_json(batched.state_path(SEGMENT)), SEGMENT)
    if state["tasks"] < BASE_TASKS or state["batch_count"] < BASE_BATCHES or state["universe_hash"] != BASE_UNIVERSE:
        fail()
    if state["tasks"] == BASE_TASKS:
        if v1.stable(state) != BASE_HASH:
            fail()
    elif not allow_advanced:
        fail()
    universe = store.read_json(state["universe_path"])
    if not isinstance(universe, dict) or v1.stable(universe.get("universe")) != BASE_UNIVERSE:
        fail()
    planned = []
    prefix = f"{v1.ROOT}/{SEGMENT}/plans/00000-{BASE_PLAN}"
    for page in range((BASE_TASKS + v1.PAGE - 1) // v1.PAGE):
        p = store.read_json(f"{prefix}/{page:05d}.json")
        if not isinstance(p, dict) or not isinstance(p.get("tasks"), list):
            fail()
        planned.extend(p["tasks"])
    if len(planned) < BASE_TASKS:
        fail()
    planned = planned[:BASE_TASKS]
    original, selected, prev, offset = set(), [], None, 0
    for i in range(BASE_BATCHES):
        m = batched.verify_batch(store, SEGMENT, i, prev, offset)
        digest = v1.stable(m)
        for e in m["entries"]:
            t = e["task"]
            if (offset >= BASE_TASKS or e["id"] in original or t != planned[offset]
                    or e["status"] != "unavailable" or e["rows"] != 0):
                fail()
            original.add(e["id"])
            if e["reason"] == "invalid_daily_timestamp":
                if (t.get("source") != "upstox_expired_v2" or t.get("interval") != "day"
                        or t.get("status") != "ready" or not str(t.get("key","")).startswith("NSE_FO|")):
                    fail()
                selected.append(dict(id=e["id"], task=t, original_batch=i, original_hash=digest))
            elif e["reason"] not in ("no_observed_candles", "expired_expiries_not_discovered"):
                fail()
            offset += 1
        prev = digest
    if offset != BASE_TASKS or prev != BASE_TIP or len(selected) != REJECTS:
        fail()
    return selected


def initial(selected):
    return dict(schema=1, segment=SEGMENT, base_hash=BASE_HASH, base_tip=BASE_TIP,
                plan_hash=v1.stable(selected), target_count=len(selected), offset=0,
                batch_count=0, batch_tip=None, priced=0, missing=0, rows=0,
                original_tasks=BASE_TASKS, status="in_progress")


def valid_outcome(e):
    return ((e["status"] == "priced" and e["reason"] is None)
            or (e["status"] == "unavailable" and e["reason"] in
                ("no_observed_candles", "instrument_unavailable")))


def audit(store, selected, state):
    """Independently check overlay ordering, links, checksum and observed row units."""
    expected = initial(selected)
    if state is None:
        return expected
    n = state.get("batch_count") if isinstance(state, dict) else None
    if type(n) is not int or not 0 <= n <= len(selected):
        fail()
    for i in range(n):
        path = manifest_path(i)
        m = batched.verify_batch(store, SEGMENT, i, expected["batch_tip"],
                                 expected["offset"], manifest_path=path)
        targets = selected[expected["offset"]:expected["offset"]+m["task_count"]]
        if len(targets) != m["task_count"]:
            fail()
        byid = {}
        for e,t in zip(m["entries"],targets):
            if (e["id"] != t["id"] or e["task"] != t["task"]
                    or e.get("original_hash") != t["original_hash"]
                    or e.get("original_batch") != t["original_batch"]
                    or not valid_outcome(e)):
                fail()
            expected["priced" if e["status"] == "priced" else "missing"] += 1
            expected["rows"] += e["rows"]
            byid[e["id"]] = (e,[])
        # Verify the actual saved price/timestamp fields under the narrow
        # provider rules, not merely the CSV row count.
        for sh in m["shards"]:
            raw=store.read_bytes(sh["path"])
            if raw is None or len(raw)!=sh["bytes"] or hashlib.sha256(raw).hexdigest()!=sh["sha256"]:
                fail()
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
                body=f.read(32*1024*1024+1)
            if len(body)>32*1024*1024:
                fail()
            for r in csv.DictReader(io.StringIO(body.decode())):
                e, rows = byid[r["task_id"]]
                rows.append([r["timestamp"],float(r["open"]),float(r["high"]),
                             float(r["low"]),float(r["close"]),int(r["volume"]),
                             None if r["oi"]=="" else int(r["oi"])])
        for e,rows in byid.values():
            normalized=Provider._normalize(rows,date.fromisoformat(e["task"]["start"]),
                                           date.fromisoformat(e["task"]["end"]),"day",
                                           admit_session_open=True)
            if len(normalized)!=e["rows"]:
                fail()
            if any(a[0] != b["timestamp"] for a,b in zip(rows,normalized)):
                fail()
        expected["offset"] += len(targets)
        expected["batch_count"] += 1
        expected["batch_tip"] = v1.stable(m)
    if expected["offset"] == len(selected):
        expected["status"]="verified"
    if v1.stable(expected) != v1.stable(state):
        fail()
    return expected


def summary(state):
    """Aggregate numeric evidence only; original denominator is unchanged."""
    return {k:state[k] for k in ("segment","status","original_tasks","target_count",
                                 "offset","batch_count","priced","missing","rows")}


def verify(store):
    store.require_marker(same_run=True)
    selected=candidates(store,allow_advanced=True)
    saved=store.read_json(CURSOR)
    if saved is None:
        fail()
    return summary(audit(store,selected,saved))


def require_recovery(store):
    """Gate ordinary workflow on this migration for the actual frozen cohort."""
    result=verify(store)
    if result["status"]!="verified":
        fail()
    return result


def run(store, provider, *, max_tasks=MAX_TASKS, seconds=batched.MAX_SECONDS):
    """Fetch only the pinned rejects, bounded and resumable under same-run proof."""
    if not 1 <= max_tasks <= MAX_TASKS or not 1 <= seconds <= batched.MAX_SECONDS:
        fail()
    store.require_marker(same_run=True)
    selected=candidates(store)
    saved=store.read_json(CURSOR)
    state=audit(store,selected,saved)
    if state["status"]=="verified":
        return summary(state)
    deadline=time.monotonic()+seconds
    processed=0
    while processed<max_tasks and state["offset"]<len(selected):
        take=min(batched.BATCH_TASKS,max_tasks-processed)
        entries, rows = [], []
        for t in selected[state["offset"]:state["offset"]+take]:
            if time.monotonic()>=deadline:
                break
            e,r=batched.observe(provider,t["task"])
            if e["id"]!=t["id"] or not valid_outcome(e):
                fail()
            entries.append(dict(e,original_batch=t["original_batch"],original_hash=t["original_hash"]))
            rows.extend(r)
        if not entries:
            break
        i=state["batch_count"]
        path=manifest_path(i)
        prefix=path.rsplit("/",1)[0]
        files,shards={},[]
        for n in range(0,len(rows),batched.SHARD_ROWS):
            p=f"{prefix}/candles-{n//batched.SHARD_ROWS:04d}.csv.gz"
            blob,metadata=shard_bytes(rows[n:n+batched.SHARD_ROWS],batched.FIELDS)
            files[p]=blob
            shards.append(dict(metadata,path=p))
        m=dict(schema=2,segment=SEGMENT,batch=i,previous_hash=state["batch_tip"],
               first_task_offset=state["offset"],task_count=len(entries),
               rows=len(rows),entries=entries,shards=shards)
        new=copy.deepcopy(state)
        new["offset"]+=len(entries)
        new["batch_count"]+=1
        new["batch_tip"]=v1.stable(m)
        new["priced"]+=sum(e["status"]=="priced" for e in entries)
        new["missing"]+=sum(e["status"]=="unavailable" for e in entries)
        new["rows"]+=len(rows)
        if new["offset"]==len(selected):
            new["status"]="verified"
        files[path]=json_bytes(m)
        files[CURSOR]=json_bytes(new)
        store.commit_batch(files,cursor_path=CURSOR,expected_cursor=saved)
        saved=state=new
        processed+=len(entries)
    if saved is not None:
        current=store.read_json(CURSOR)
        if current is None or v1.stable(current)!=v1.stable(state):
            fail()
        audit(store,selected,current)
    return summary(state)
