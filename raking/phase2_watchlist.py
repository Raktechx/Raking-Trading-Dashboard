"""Allowlisted watchlist evidence built offline from recorded public inputs."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
from typing import Any
from zoneinfo import ZoneInfo

from .index_check_evidence import INDEXES, project_index_checks
from .staging_snapshot import validate_staging_snapshot

IST = ZoneInfo("Asia/Kolkata")
INDICATORS = ("price", "vwap", "ema20", "ema50", "rsi2", "volume_multiple")
MAX_AGE_SECONDS = 900
SYMBOL = re.compile(r"[A-Z0-9&.-]{1,32}")
RAW_FIELDS = {"price": "price", "vwap": "vwap", "ema20": "ema20", "ema50": "ema50", "volume_multiple": "vol_x"}


def _number(x: object, indicator: str) -> float | None:
    try:
        if type(x) not in (int, float) or not math.isfinite(x) or x < 0 or x > 1e9:
            return None
        if indicator == "rsi2" and x > 100:
            return None
        if indicator in ("price", "vwap", "ema20", "ema50") and x <= 0:
            return None
        return float(x)
    except (TypeError, ValueError, OverflowError):
        return None


def _raw(root: Path) -> dict:
    path = root / "data/live_state.json"
    try:
        if path.is_symlink() or path.stat().st_size > 8_000_000:
            return {}
        def unique(pairs):
            result = {}
            for key, val in pairs:
                if key in result:
                    raise ValueError("duplicate source JSON key")
                result[key] = val
            return result
        data = json.loads(path.read_bytes(), object_pairs_hook=unique)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def _stamp(value: object, *, now: datetime) -> datetime | None:
    try:
        dt = datetime.fromisoformat(value)
        if dt.utcoffset() is None or dt > now:
            return None
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def _fresh(stamp: datetime | None, now: datetime) -> str:
    if stamp is None:
        return "unavailable"
    age = (now - stamp).total_seconds()
    return "current" if 0 <= age <= MAX_AGE_SECONDS else "stale"


def build_watchlist(snapshot: Mapping, root: Path, *, now: datetime) -> dict[str, Any]:
    """Build safe recorded indicator evidence; do not evaluate or send production alerts."""
    if now.utcoffset() is None:
        raise ValueError("timezone-aware build time required")
    validate_staging_snapshot(snapshot)
    raw = _raw(root)
    try:
        check_evidence = project_index_checks(raw, generated_at=now)
    except (ValueError, TypeError, OverflowError, RecursionError):
        check_evidence = None
    check_observed = _stamp(check_evidence["observed_at"], now=now) if check_evidence else None
    groups = {symbol: {"INDEX"} for symbol in INDEXES}
    recent_swing = {}
    for row in snapshot["signals"].values():
        symbol = row["symbol"]
        if not isinstance(symbol, str) or not SYMBOL.fullmatch(symbol) or row["group"] not in ("INDEX", "STOCK", "SWING"):
            continue
        groups.setdefault(symbol, set()).add(row["group"])
        if row["group"] == "SWING" and row["timestamp"]:
            if row["timestamp"][:10] > now.astimezone(IST).date().isoformat():
                continue
            old = recent_swing.get(symbol)
            if old is None or row["timestamp"] > old["timestamp"]:
                recent_swing[symbol] = row
    symbols = []
    for symbol, memberships in sorted(groups.items()):
        values = dict.fromkeys(INDICATORS)
        observed_at = None
        conditions = []
        rsi2_day = None
        conditions_observed_at = None
        if symbol in INDEXES and check_evidence and check_observed:
            item = check_evidence["indexes"].get(symbol)
            if item is not None:
                conditions_observed_at = check_observed.isoformat()
                for side, rows in item["sides"].items():
                    for row in rows:
                        conditions.append({"side": side, **row})
                # Require the date-bearing final underlying bar to corroborate
                # the checklist's recorded HH:MM before numeric evaluation.
                charts = raw.get("charts")
                series = charts.get(symbol) if isinstance(charts, dict) else None
                times = series.get("bar_close") if isinstance(series, dict) else None
                if isinstance(times, list) and times:
                    try:
                        bar = datetime.strptime(times[-1], "%Y-%m-%d %H:%M").replace(tzinfo=IST)
                        if (bar <= check_observed and bar.strftime("%H:%M") == item["bar_time_ist"]
                                and bar.date() == check_observed.astimezone(IST).date()):
                            observed_at = bar.astimezone(timezone.utc)
                            check = raw["checks"][symbol]
                            for name, key in RAW_FIELDS.items():
                                values[name] = _number(check.get(key), name)
                    except (ValueError, TypeError, OverflowError):
                        pass
        if symbol in recent_swing:
            s = recent_swing[symbol]
            values["rsi2"] = _number(s["rsi2"], "rsi2")
            rsi2_day = s["timestamp"][:10] if values["rsi2"] is not None else None
        indicator_state = {}
        for name, value in values.items():
            # Swing signal RSI2 is historical and often date-only; never
            # treat it as a current daily or intraday indicator observation.
            indicator_state[name] = ("historical" if name == "rsi2" and value is not None else
                                     _fresh(observed_at, now) if value is not None else "unavailable")
        symbols.append({"symbol": symbol, "groups": sorted(memberships),
                        "observed_at": observed_at.isoformat() if observed_at else None,
                        "indicators": values, "availability": indicator_state,
                        "conditions": conditions,
                        "conditions_observed_at": conditions_observed_at,
                        "conditions_freshness": _fresh(check_observed, now) if conditions else "unavailable",
                        "rsi2_recorded_day": rsi2_day})
    return {"symbols": symbols, "indicators": list(INDICATORS), "max_age_seconds": MAX_AGE_SECONDS,
            "notes": ["Recorded index indicators and checklist only; not continuous data or a production alert.",
                      "Stock/swing symbols come from recorded paper signals; missing current indicators are unavailable.",
                      "RSI2 from a recorded swing signal is historical, never a current rule evaluation."]}
