"""Read-only paper journal and bounded underlying-bar review (Phase 2 D)."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .staging_snapshot import validate_staging_snapshot

IST = ZoneInfo("Asia/Kolkata")
INDEXES = ("NIFTY", "BANKNIFTY", "SENSEX")
CODES = ("late_exit", "wrong_grade", "ignored_stop")
MAX_FILE = 8_000_000
# Exact policy for a recorded version, not today's rule applied retroactively.
POLICY = {"2026-12-21a": {"exit_time": "15:15", "grade": "A"}, "2026-12-31a": {"exit_time": "15:15", "grade": "A"}}


def _read_chart(root: Path) -> dict:
    path = root / "data/live_state.json"
    try:
        if path.is_symlink() or path.stat().st_size > MAX_FILE:
            return {}
        raw = json.loads(path.read_bytes())
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def _chart(raw: object, *, now: datetime) -> list[dict]:
    """Project only real recorded five-minute underlying OHLC; reject malformed series."""
    cols = ("bar_close", "open", "high", "low", "close")
    if not isinstance(raw, dict) or any(not isinstance(raw.get(k), list) for k in cols):
        return []
    n = len(raw["bar_close"])
    if not 0 < n <= 500 or any(len(raw[k]) != n for k in cols):
        return []
    bars = []
    previous = None
    try:
        for stamp, o, h, low, c in zip(*(raw[k] for k in cols), strict=True):
            t = datetime.strptime(stamp, "%Y-%m-%d %H:%M").replace(tzinfo=IST)
            if (t.strftime("%Y-%m-%d %H:%M") != stamp or t > now or t.minute % 5
                    or not ("09:15" <= t.strftime("%H:%M") <= "15:30")
                    or (previous is not None and t <= previous)):
                return []
            if any(type(x) not in (int, float) or not math.isfinite(x) or x <= 0 for x in (o, h, low, c)):
                return []
            if low > min(o, c) or h < max(o, c):
                return []
            bars.append({"bar_time": t.isoformat(), "open": o, "high": h, "low": low, "close": c})
            previous = t
    except (TypeError, ValueError, OverflowError):
        return []
    return bars


def _mistakes(row: Mapping) -> tuple[list[str], list[str]]:
    """Flag only directly recorded policy inconsistencies; no behavioral inference."""
    if row["group"] not in ("INDEX", "STOCK") or row["cohort"] != "unblocked-recorded":
        return [], []
    policy = POLICY.get(row["rules_version"])
    if policy is None:
        return [], []
    flagged, evaluated = [], []
    if row["grade"] in ("A", "B", "C"):
        evaluated.append("wrong_grade")
        if row["grade"] != policy["grade"]:
            flagged.append("wrong_grade")
    if row["status"] == "CLOSED" and row["entry_day"] == row["exit_day"] and row["exit_time"]:
        evaluated.append("late_exit")
        if row["exit_time"] > policy["exit_time"]:
            flagged.append("late_exit")
    # A modeled exit beyond a stop does not establish an ignored stop:
    # gaps, slippage and missing intra-trade premium path cannot distinguish it.
    return flagged, evaluated


def build_journal(snapshot: Mapping, root: Path, *, now: datetime) -> dict[str, Any]:
    """Return exact ledger fields, defensible rule checks and recorded review bars."""
    if now.utcoffset() is None:
        raise ValueError("timezone-aware build time required")
    validate_staging_snapshot(snapshot)
    ledger = snapshot["ledger"]
    signals = snapshot["signals"]
    fields = ("id", "symbol", "group", "cohort", "status", "day", "entry_day", "signal_time",
              "exit_day", "exit_time", "entry", "exit", "stop", "mfe", "mae", "time_in_trade_minutes",
              "fees", "slippage", "net_pnl", "net_r", "cost_coverage", "missing_reason", "model", "grade", "rules_version")
    trades = []
    for row in sorted(ledger.values(), key=lambda r: (r["day"] or "", r["signal_time"] or "", r["id"]), reverse=True):
        flagged, evaluated = _mistakes(row)
        result = {k: row[k] for k in fields}
        result.update(exit_reason=signals[row["id"]]["recorded_result"] if row["status"] == "CLOSED" else None,
                      mistakes=flagged, mistake_evaluated=evaluated,
                      mistake_assessment="recorded rule checks only" if evaluated else "not assessable")
        trades.append(result)
    counts = [{"code": code, "count": sum(code in r["mistakes"] for r in trades),
               "evaluable": sum(code in r["mistake_evaluated"] for r in trades)} for code in CODES]
    raw = _read_chart(root)
    charts = raw.get("charts")
    charts = charts if isinstance(charts, dict) else {}
    bars = {index: _chart(charts.get(index), now=now) for index in INDEXES}
    source_days = sorted({b["bar_time"][:10] for series in bars.values() for b in series}, reverse=True)
    today = now.astimezone(IST).date().isoformat()
    # Last actually recorded prior ledger session, not yesterday guessed as a trading day.
    prior_days = sorted({r["entry_day"] for r in trades if r["entry_day"] and r["entry_day"] < today}, reverse=True)
    requested_day = prior_days[0] if prior_days else None
    review_rows = []
    for row in trades:
        if row["entry_day"] != requested_day or row["group"] != "INDEX" or row["symbol"] not in INDEXES or not row["signal_time"]:
            continue
        times = [datetime.fromisoformat(f"{row['entry_day']}T{row['signal_time']}+05:30")]
        if row["exit_day"] and row["exit_time"]:
            times.append(datetime.fromisoformat(f"{row['exit_day']}T{row['exit_time']}+05:30"))
        selected = [b for b in bars[row["symbol"]] if any(abs(datetime.fromisoformat(b["bar_time"]) - t) <= timedelta(minutes=15) for t in times)]
        review_rows.append({"id": row["id"], "symbol": row["symbol"], "day": row["entry_day"],
                            "basis": "recorded underlying futures OHLC, not option premium", "bars": selected})
    return {"trades": trades, "mistakes": counts,
            "review": {"requested_day": requested_day, "source_days": source_days, "rows": review_rows,
                       "reason": ("recorded underlying bars only; missing windows stay unavailable"
                                  if any(r["bars"] for r in review_rows) else "no matching recorded prior-session index bars")},
            "source_observed_at": snapshot["source_observed_at"],
            "notes": ["Paper and blocked counterfactual cohorts remain separate.",
                      "MFE/MAE require recorded option premium paths; underlying prices cannot fill them.",
                      "Late recorded exit and grade discrepancy are version-scoped diagnostics, not claims about behavior; ignored stop is not assessable."]}
