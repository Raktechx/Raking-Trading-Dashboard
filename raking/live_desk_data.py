"""Design D read-only presentation model. All market evidence is local and recorded."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime
import json
import math
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .index_check_evidence import INDEXES, SIDES
from .master_option_study import number, trade
from .paper_ledger import SLIPPAGE
from .paper_risk import daily_risk
from .staging_snapshot import validate_staging_snapshot

IST = ZoneInfo("Asia/Kolkata")
MAX_INPUT = 8_000_000
FEEDS = (*INDEXES, "STOCKS")
MAX_AGE = 180


def read_source(path: Path) -> dict:
    """Bounded read, returning only a mapping; no paths/exception text exposed."""
    try:
        if path.is_symlink() or not path.is_file():
            return {}
        with path.open("rb") as source:
            payload = source.read(MAX_INPUT + 1)
        if len(payload) > MAX_INPUT:
            return {}
        data = json.loads(payload)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def stamp(value: Any) -> datetime | None:
    try:
        d = datetime.fromisoformat(value)
        return d if d.utcoffset() is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def age(value: Any, now: datetime) -> int | None:
    parsed = stamp(value)
    seconds = int((now - parsed).total_seconds()) if parsed else -1
    return seconds if seconds >= 0 else None


def option_mark(raw: dict, row: dict, now: datetime) -> dict:
    """Recorded open option mark, with shared cost model for a hypothetical exit."""
    result: dict[str, Any] = {"mark": None, "mark_at": None, "points": None, "net": None, "minutes": None}
    mark = number(raw.get("ltp"))
    try:
        observed = datetime.strptime(f"{row['day']} {raw.get('ltp_time')}", "%Y-%m-%d %H:%M").replace(tzinfo=IST)
        entered = datetime.strptime(f"{row['day']} {row['signal_time']}", "%Y-%m-%d %H:%M").replace(tzinfo=IST)
    except (TypeError, ValueError):
        return result
    if mark is None or mark <= 0 or observed < entered or observed > now:
        return result
    entry = number(row["entry"])
    if entry is None or entry <= 0 or raw.get("opt_entry") != row["entry"] or raw.get("lot_size") != row["quantity"]:
        return result
    result.update(mark=mark, mark_at=observed.isoformat(), points=mark-entry,
                  minutes=int((observed-entered).total_seconds()//60))
    priced, _ = trade(dict(raw, result="TIME", opt_exit=mark, exit_time=raw["ltp_time"]), SLIPPAGE)
    if priced:
        result["net"] = priced["net"]
    return result


def _is_sent(raw: dict) -> bool:
    # Unlike legacy journal labels, absence of a recorded acknowledgment is not delivery.
    return (raw.get("tg_state") not in {"pending", "failed", "unconfirmed"}
            and raw.get("sent_tg") is not False
            and (raw.get("sent_tg") is True or raw.get("tg_state") == "sent"))


def _levels(signal: dict, row: dict) -> tuple:
    targets = signal["option_targets"] if row["group"] != "SWING" else signal["targets"]
    return row["entry"], row["stop"], targets[0] if len(targets) == 1 else None


def _open_row(row: dict, signal: dict, raw: dict, swing: dict, now: datetime) -> dict:
    entry, stop, target = _levels(signal, row)
    card = {"symbol": row["symbol"], "group": row["group"], "contract": signal["option_contract"] if row["group"] != "SWING" else row["symbol"],
            "side": row["side"], "grade": signal["grade"], "entry": entry, "stop": stop, "target": target,
            "targets": signal["option_targets"] if row["group"] != "SWING" else signal["targets"],
            "quantity": row["quantity"], "date": row["day"], "time": row["signal_time"], "strike": signal["option_strike"],
            "mark": None, "mark_at": None, "points": None, "net": None, "minutes": None, "holding_days": None}
    if row["group"] in ("INDEX", "STOCK"):
        card.update(option_mark(raw, row, now))
    else:
        # Swing 'last' is a daily recorded mark, not a streaming price. Costs are unverified.
        mark = number(swing.get("last"))
        days = swing.get("days")
        mark_day = swing.get("last_bar")
        if isinstance(mark_day, str) and row["entry_day"]:
            try:
                valid = date.fromisoformat(row["entry_day"]) <= date.fromisoformat(mark_day) <= now.astimezone(IST).date()
            except ValueError:
                valid = False
            if valid and mark is not None and mark > 0 and entry is not None and swing.get("entry") == entry:
                card.update(mark=mark, mark_at=mark_day, points=mark-entry)
        card["holding_days"] = days if type(days) is int and 0 <= days <= 1000 else None
    return card


def _near(snapshot: dict) -> list[dict]:
    evidence = snapshot["index_checks"]
    rows = []
    for index in INDEXES:
        item = evidence["indexes"][index] if evidence else None
        for side in SIDES:
            conditions = item["sides"][side] if item else []
            met = sum(c["met"] for c in conditions)
            rows.append({"index": index, "side": side, "known": len(conditions),
                         "met": met if conditions else None,
                         "missing": [c["name"] for c in conditions if not c["met"]],
                         "observed": evidence["observed_at"] if conditions else None,
                         "bar_time": item["bar_time_ist"] if conditions else None})
    return rows


def _totals(rows: list[dict]) -> dict:
    priced = [r["net_pnl"] for r in rows if r["status"] == "CLOSED" and r["cost_coverage"] == "FULL" and number(r["net_pnl"]) is not None]
    closed = sum(r["status"] == "CLOSED" for r in rows)
    unknown = sum(r["status"] == "UNKNOWN" for r in rows)
    total = math.fsum(priced) if len(priced) == closed and not unknown else None
    return {"closed": closed, "priced": len(priced), "net": total,
            "wins": sum(p > 0 for p in priced), "losses": sum(p < 0 for p in priced)}


def build_live_model(snapshot: dict, options: dict, swing: dict, phase: dict, *, now: datetime) -> dict:
    """One shared build model; no provider, scanner, alert or execution imports."""
    validate_staging_snapshot(snapshot)
    if now.utcoffset() is None:
        raise ValueError("timezone-aware build required")
    day = now.astimezone(IST).date().isoformat()
    health = snapshot["health"]
    obs = snapshot["source_observed_at"]
    scan, reported = health["last_scan_at"], health["reported_at"]
    freshness = age(scan, now)
    source_age = age(obs, now)
    scan_today = bool(stamp(scan) and stamp(scan).astimezone(IST).date().isoformat() == day)
    source_today = bool(stamp(obs) and stamp(obs).astimezone(IST).date().isoformat() == day)
    same_day = bool(stamp(reported) and stamp(reported).astimezone(IST).date().isoformat() == day)
    market = ("closed" if health["market_closed"] is True else "open" if health["market_closed"] is False else "unknown") if same_day else "unknown"
    feeds = [{"name": f, "status": health["sources"][f]["status"], "fallback": health["sources"][f]["stale_fallback"],
              "checked": health["sources"][f]["last_recorded_check"]} for f in FEEDS]
    # Last scan and matching source must both be fresh; a later health poll cannot make older data current.
    fresh = (market == "open" and source_today and scan_today and freshness is not None and freshness <= MAX_AGE
             and source_age is not None and source_age <= MAX_AGE and all(f["status"] == "ok" and not f["fallback"]
             and (a := age(f["checked"], now)) is not None and a <= MAX_AGE for f in feeds))
    rows = sorted(snapshot["ledger"].values(), key=lambda r: (r["day"] or "", r["signal_time"] or "", r["id"]), reverse=True)
    opened, active = [], []
    sw_open = {(x.get("sym"), x.get("signal")): x for x in swing.get("open", []) if isinstance(x, dict)} if isinstance(swing.get("open"), list) else {}
    for row in rows:
        if row["status"] != "OPEN" or row["cohort"] != "unblocked-recorded" or row["group"] not in ("INDEX", "STOCK", "SWING"):
            continue
        sig = snapshot["signals"][row["id"]]
        raw = options.get(row["id"], {})
        raw = raw if isinstance(raw, dict) and raw.get("id") == row["id"] else {}
        raw_swing = dict(sw_open.get((row["symbol"], row["day"]), {}), last_bar=swing.get("last_bar"))
        card = _open_row(row, sig, raw, raw_swing, now)
        opened.append(card)
        if row["group"] in ("INDEX", "STOCK") and row["day"] == day and _is_sent(raw) and raw.get("result") == "OPEN" and raw.get("blocked") is not True:
            active.append(card)
    # A current publication/health poll alone is not a scan of today's session.
    # Keep same-day closed results only with an actual same-day scan and source.
    closed_observed = (market == "closed" and source_today and scan_today
                       and freshness is not None and source_age is not None and age(reported, now) is not None)
    today_state = ("current" if fresh else "closed-observed" if closed_observed else
                   "no-session-evidence" if market == "closed" and not scan_today else "unavailable")
    today_observed = today_state in ("current", "closed-observed")
    # Data from the same explicitly validated source snapshot. Do not turn missing coverage into zero.
    risk = daily_risk(snapshot["ledger"], day)
    cohorts = {r["cohort"]: r for r in risk["cohorts"]}
    eligible = [r for r in rows if r["group"] in ("INDEX", "STOCK") and r["cohort"] == "unblocked-recorded" and r["exit_day"] == day and r["status"] == "CLOSED"]
    today = _totals(eligible)
    daily = cohorts["options-unblocked"]
    today.update(net=daily["modeled_daily_net"] if today_observed else None,
                 trades=daily["modeled_entries_on_day"] if today_observed else None,
                 closed=today["closed"] if today_observed else None,
                 wins=today["wins"] if today_observed and today["priced"] == today["closed"] and daily["modeled_daily_net"] is not None else None,
                 losses=today["losses"] if today_observed and today["priced"] == today["closed"] and daily["modeled_daily_net"] is not None else None)
    if not today_observed:
        today["priced"] = None
    # Preserve review evidence. Separate blocked records and cohorts from sent/unblocked paper outcomes.
    journal = phase.get("packages", {}).get("journal", {})
    by_day = defaultdict(list)
    for r in rows:
        if r["group"] in ("INDEX", "STOCK") and r["cohort"] == "unblocked-recorded" and r["status"] == "CLOSED" and r["exit_day"]:
            by_day[r["exit_day"]].append(r)
    days = [{"day": key, **_totals(value)} for key, value in sorted(by_day.items(), reverse=True)]
    weeks = defaultdict(list)
    for key, rs in by_day.items():
        year, week, _ = date.fromisoformat(key).isocalendar()
        weeks[f"{year}-W{week:02}"].extend(rs)
    weekly = [{"week": key, **_totals(value)} for key, value in sorted(weeks.items(), reverse=True)]
    reasons = Counter(snapshot["signals"][r["id"]]["block_reason"] or "Reason unavailable"
                      for r in rows if r["cohort"] == "blocked-counterfactual")
    return {"day": day, "source": obs, "scan": scan, "reported": reported, "market": market,
            "fresh": fresh, "feeds": feeds, "active": active, "open": opened,
            "today": today, "today_state": today_state, "near": _near(snapshot), "days": days, "weekly": weekly, "discipline": journal.get("mistakes", []),
            "reports": snapshot["reconciliation"], "filters": [{"reason": k, "count": n} for k, n in reasons.most_common()],
            "trades": [{k: r[k] for k in ("symbol", "group", "cohort", "day", "status", "entry", "exit", "exit_day", "exit_time", "net_pnl", "cost_coverage", "grade")} for r in rows],
            "stage_sha": snapshot["content_sha256"], "phase_sha": phase["content_sha256"]}
