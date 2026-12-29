"""Read-only priority planning for frozen stock-option discovery snapshots.

No network, credentials, writes, provider calls, or capture scheduling.
Only aggregate results leave this process. All timestamps/classifications are
research-planning labels, never executable prices or strategy signals.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
from statistics import median

ROOT = "backtest-data/v1/stock_options"
PAGE = 100
TOP = 50
LOOKBACK = 20
RECENT = 365
NEAR = 2


def stable(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def require(ok):
    if not ok:
        raise ValueError("invalid priority snapshot")


def positive(value):
    n = Decimal(str(value))
    require(n.is_finite() and n > 0)
    return n


def verified_file(path, expected):
    """Hash the exact supplied file, never trust a filename or URL."""
    require(bool(re.fullmatch(r"[0-9a-f]{64}", expected)))
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    require(h.hexdigest() == expected)


def read_reference(path, symbols, anchor):
    bars = defaultdict(dict)
    op = gzip.open if path.suffix == ".gz" else open
    with op(path, "rt", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        require(set(("sym", "date", "close", "volume")) <= set(reader.fieldnames or []))
        for row in reader:
            sym = row["sym"]
            if sym not in symbols:
                continue
            day = date.fromisoformat(row["date"])
            if day >= anchor:  # strict before anchor; no future bar leakage
                continue
            close, vol = positive(row["close"]), Decimal(row["volume"])
            require(vol.is_finite() and vol >= 0 and day not in bars[sym])
            bars[sym][day] = (close, vol)
    return bars


def rank_symbols(symbols, bars, anchor):
    scored = []
    tiers = {s: "liquidity_unknown" for s in symbols}
    for sym in symbols:
        observations = sorted((d, p, v) for d, (p, v) in bars.get(sym, {}).items()
                              if anchor - timedelta(days=45) <= d < anchor)
        if len(observations) < LOOKBACK or anchor - observations[-1][0] > timedelta(days=7):
            continue
        scored.append((median(p * v for _, p, v in observations[-LOOKBACK:]), sym))
    scored.sort(key=lambda item: (-item[0], item[1]))
    for i, (_, sym) in enumerate(scored):
        tiers[sym] = "top50_ranked" if i < TOP else "other_ranked"
    return tiers


def classify(tasks, tiers, bars, anchor):
    """Classify every immutable task, including discovery failures.

    A near bucket is based on the strike grid observed for that expiry, not
    assumed exchange strike increments. Reference is the last close strictly
    before min(expiry, anchor), max seven calendar days old.
    """
    grids = defaultdict(set)
    for task in tasks:
        if task.get("status") == "ready" and task.get("option_type") in ("CE", "PE"):
            grids[(task["symbol"], task["expiry"])].add(positive(task["strike"]))
    near_sets = {}
    for (symbol, expiry), strikes in grids.items():
        cutoff = min(anchor, date.fromisoformat(expiry))
        dates = [d for d in bars.get(symbol, {}) if cutoff - timedelta(days=7) <= d < cutoff]
        if not dates:
            continue
        px = bars[symbol][max(dates)][0]
        grid = sorted(strikes)
        center = min(range(len(grid)), key=lambda i: (abs(grid[i] - px), grid[i]))
        near_sets[(symbol, expiry)] = set(grid[max(center - NEAR, 0):center + NEAR + 1])
    records = []
    for t in tasks:
        tier = tiers[t["symbol"]]
        date_str = t.get("expiry")
        era = "expiry_unknown"
        if date_str:
            expiry = date.fromisoformat(date_str)
            era = ("listed_future" if expiry >= anchor else
                   "recent_expiry" if expiry >= anchor - timedelta(days=RECENT) else "older_expiry")
        if t["status"] != "ready":
            strike = "not_fetchable"
        elif (t["symbol"], date_str) not in near_sets:
            strike = "reference_unknown"
        else:
            strike = ("near_grid" if positive(t["strike"]) in near_sets[(t["symbol"], date_str)]
                      else "outside_near_grid")
        priority = (tier == "top50_ranked" and strike == "near_grid"
                    and era in ("listed_future", "recent_expiry"))
        records.append((tier, strike, era, "p1_candidate" if priority else "p2_or_unclassified"))
    return records


def snapshot(root, manifest_sha):
    manifest_path = root / ROOT / "manifest.json"
    verified_file(manifest_path, manifest_sha)

    def read(relative):
        p = root / relative
        require(p.resolve().is_relative_to(root.resolve()))
        return json.loads(p.read_text(encoding="utf-8"))

    m = read(ROOT + "/manifest.json")
    require(m["schema"] == 2 and m["segment"] == "stock_options"
            and m["universe_path"] == ROOT + "/universe.json"
            and m["status"] in ("in_progress", "complete", "complete_with_gaps"))
    u = read(m["universe_path"])["universe"]
    require(stable(u) == m["universe_hash"] and len(u) == m["universe_count"])
    symbols = [x["symbol"] for x in u]
    require(len(set(symbols)) == len(symbols))
    plans = list(m["completed_plans"])
    done = len(plans)
    require(done == m["symbol_index"] and done <= len(u))
    if m["generation"] is not None:
        require(done < len(u))
        plans.append(dict(prefix=f"{ROOT}/plans/{done:05d}-{m['generation']}",
                          pages=m["pages"], tasks=m["plan_tasks"]))
    tasks, seen = [], set()
    for i, plan in enumerate(plans):
        require(re.fullmatch(fr"{ROOT}/plans/{i:05d}-[A-Za-z0-9_-]+", plan["prefix"]) is not None
                and type(plan["pages"]) is int and plan["pages"] > 0)
        n = len(tasks)
        for page in range(plan["pages"]):
            ts = read(f"{plan['prefix']}/{page:05d}.json")["tasks"]
            require(isinstance(ts, list) and 0 < len(ts) <= PAGE
                    and (page == plan["pages"] - 1 or len(ts) == PAGE))
            for t in ts:
                require(t["segment"] == "stock_options" and t["symbol"] == symbols[i]
                        and t["status"] in ("ready", "unavailable", "existing")
                        and date.fromisoformat(t["start"]) <= date.fromisoformat(t["end"]))
                if t["status"] == "ready":
                    require(t.get("option_type") in ("CE", "PE") and bool(t.get("expiry")))
                    positive(t["strike"])
                    date.fromisoformat(t["expiry"])
                ident = stable(t)
                require(ident not in seen)
                seen.add(ident)
                tasks.append(t)
        require(len(tasks) - n == plan["tasks"])
    expected_processed = sum(p["tasks"] for p in plans[:done])
    if len(plans) > done:
        require(type(m["page"]) is int and 0 <= m["page"] <= plans[-1]["pages"]
                and type(m["task_index"]) is int and 0 <= m["task_index"] <= PAGE)
        consumed = m["page"] * PAGE + m["task_index"]
        # Cursor advances to the next page after draining a short final page.
        if m["page"] == plans[-1]["pages"]:
            require(m["task_index"] == 0)
            consumed = plans[-1]["tasks"]
        require(consumed <= plans[-1]["tasks"])
        expected_processed += consumed
    require(expected_processed == m["tasks"] <= len(tasks))
    results = []
    prev = None
    counts = Counter()
    for j in range(m["batch_count"]):
        batch = read(f"{ROOT}/batches/{j:07d}/manifest.json")
        entries = batch["entries"]
        require(batch["schema"] == 2 and batch["segment"] == "stock_options"
                and batch["batch"] == j and batch["previous_hash"] == prev
                and batch["first_task_offset"] == len(results)
                and batch["task_count"] == len(entries) and 1 <= len(entries) <= 25)
        for e in entries:
            t = tasks[len(results)]
            require(e["id"] == stable(t) and e["task"] == t
                    and e["status"] in ("priced", "unavailable", "existing")
                    and type(e["rows"]) is int and e["rows"] >= 0
                    and (e["status"] == "priced") == (e["rows"] > 0))
            if e["status"] == "priced":
                require(date.fromisoformat(t["start"]) <= date.fromisoformat(e["first_date"])
                        <= date.fromisoformat(e["last_date"]) <= date.fromisoformat(t["end"]))
            counts[e["status"]] += 1
            counts["rows"] += e["rows"]
            results.append(e)
        prev = stable(batch)
    require(prev == m["batch_tip"] and len(results) == m["tasks"]
            and (counts["priced"], counts["unavailable"], counts["existing"], counts["rows"])
            == (m["priced"], m["missing"], m["existing"], m["rows"]))
    verified_file(manifest_path, manifest_sha)
    return m, symbols, plans, tasks, results


def report(root, manifest_sha, archive, archive_sha, anchor):
    verified_file(archive, archive_sha)
    m, symbols, plans, tasks, results = snapshot(root, manifest_sha)
    require(anchor <= date.fromisoformat(m["end"]))
    bars = read_reference(archive, set(symbols), anchor)
    verified_file(archive, archive_sha)
    tiers = rank_symbols(symbols, bars, anchor)
    labels = classify(tasks, tiers, bars, anchor)
    counts = Counter()
    earliest = None
    latest = None
    p1_earliest = None
    p1_latest = None
    for i, (tier, strike, era, priority) in enumerate(labels):
        status = results[i]["status"] if i < len(results) else "pending"
        counts[(tier, strike, era, priority, status)] += 1
        if status == "priced":
            e = results[i]
            earliest = min(earliest or e["first_date"], e["first_date"])
            latest = max(latest or e["last_date"], e["last_date"])
            if priority == "p1_candidate":
                p1_earliest = min(p1_earliest or e["first_date"], e["first_date"])
                p1_latest = max(p1_latest or e["last_date"], e["last_date"])
    p1 = sum(n for k, n in counts.items() if k[3] == "p1_candidate")
    p1_done = sum(n for k, n in counts.items() if k[3] == "p1_candidate" and k[4] != "pending")
    p1_priced = sum(n for k, n in counts.items() if k[3] == "p1_candidate" and k[4] == "priced")
    unknown_plan_top = sum(tiers[s] == "top50_ranked" for s in symbols[len(plans):])
    return dict(anchor=anchor.isoformat(), universe=len(symbols), rank_tiers=dict(Counter(tiers.values())),
                plans_discovered=len(plans), plans_undiscovered=len(symbols)-len(plans),
                discovered_tasks=len(tasks), processed_tasks=len(results),
                total_denominator_known=len(plans)==len(symbols),
                p1_candidate_tasks_discovered=p1, p1_candidate_processed=p1_done,
                p1_candidate_priced=p1_priced, p1_top50_plans_undiscovered=unknown_plan_top,
                p1_observed_first=p1_earliest, p1_observed_last=p1_latest,
                observed_first=earliest, observed_last=latest,
                # Never mark P1 ready based only on manifest counts.
                research_ready=False, audit_level="manifest_only_shards_not_verified",
                cells=[dict(zip(("liquidity_tier","strike_bucket","expiry_era","priority","status","tasks"),
                                (*k,n))) for k,n in sorted(counts.items())])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--archive-sha256", required=True)
    parser.add_argument("--anchor", type=date.fromisoformat, required=True)
    args = parser.parse_args(argv)
    try:
        out = report(args.snapshot, args.manifest_sha256, args.archive, args.archive_sha256, args.anchor)
        print(json.dumps(out, sort_keys=True))
        return 0
    except (ValueError, TypeError, KeyError, IndexError, OSError, InvalidOperation, csv.Error):
        print("FAIL: priority snapshot or reference invalid")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
