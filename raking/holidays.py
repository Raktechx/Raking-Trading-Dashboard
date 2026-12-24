"""Exchange holiday restrictions from Upstox, with explicit freshness.

Source: https://upstox.com/developer/api-documentation/get-market-holidays/
This is a calendar restriction, not authority to extend the scanner's
normal session or enable weekend trading.
"""
from __future__ import annotations

import json
import math
import os
import tempfile
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any, Callable
from zoneinfo import ZoneInfo

import requests

from . import config

URL = "https://api.upstox.com/v2/market/holidays"
CACHE = config.DATA_DIR / "cache" / "holidays.json"
EXCHANGE_CLOSED_STATUS = "OK (exchange closed)"
RESTRICTIONS = {"TRADING_HOLIDAY", "SPECIAL_TIMING"}
_TYPES = RESTRICTIONS | {"SETTLEMENT_HOLIDAY"}


@dataclass(frozen=True)
class CalendarStatus:
    """Calendar restriction and evidence freshness, not market-open authority."""

    state: str  # open / closed / unknown
    reason: str | None
    source: str  # fresh / stale / unavailable / weekend


def _ist(when: datetime) -> datetime:
    tz = ZoneInfo(config.TZ)
    # Existing swing date callers pass naive local dates.
    return when.replace(tzinfo=tz) if when.tzinfo is None else when.astimezone(tz)


def _number(value: Any) -> bool:
    try:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    except OverflowError:
        return False


def _validated(data: Any, year: int) -> list[dict] | None:
    """Reject corrupt or out-of-year calendar responses rather than caching them."""
    if not isinstance(data, list):
        return None
    for row in data:
        if not isinstance(row, dict):
            return None
        try:
            d = date.fromisoformat(row["date"])
        except (KeyError, ValueError, TypeError):
            return None
        if d.year != year or row["date"] != d.isoformat() or row.get("holiday_type") not in _TYPES:
            return None
        names, sessions = row.get("closed_exchanges"), row.get("open_exchanges")
        if not isinstance(names, list) or any(not isinstance(n, str) for n in names):
            return None
        if not isinstance(sessions, list):
            return None
        for session in sessions:
            if not isinstance(session, dict) or not isinstance(session.get("exchange"), str):
                return None
            a, b = session.get("start_time"), session.get("end_time")
            if not (_number(a) and _number(b) and 0 <= a < b):
                return None
            try:
                local_start = datetime.fromtimestamp(a / 1000, ZoneInfo(config.TZ))
                local_end = datetime.fromtimestamp(b / 1000, ZoneInfo(config.TZ))
            except (ValueError, OverflowError, OSError):
                return None
            if local_start.date() != d or local_end.date() != d:
                return None
    return data


def _cache_write(fetched: date, data: list[dict]) -> None:
    """Atomically replace only a validated cache; no tokens or headers stored."""
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=CACHE.parent, prefix=".holidays-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"fetched": fetched.isoformat(), "data": data}, handle)
        os.replace(tmp, CACHE)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _load(today: date) -> tuple[list[dict], str]:
    stale: list[dict] | None = None
    try:
        c = json.loads(CACHE.read_text(encoding="utf-8"))
        fetched = date.fromisoformat(c["fetched"])
        rows = _validated(c["data"], today.year)
        if rows is not None and fetched.year == today.year and fetched <= today:
            if fetched == today:
                return rows, "fresh"
            stale = rows
    except (OSError, ValueError, TypeError, KeyError):
        pass
    try:
        headers = {"Accept": "application/json"}
        token = os.environ.get("UPSTOX_ACCESS_TOKEN") or os.environ.get("UPSTOX_ANALYTICS_TOKEN")
        if token:
            headers["Authorization"] = "Bearer " + token
        response = requests.get(URL, headers=headers, timeout=8)
        payload = response.json() if response.ok else None
        data = (_validated(payload.get("data"), today.year)
                if isinstance(payload, dict) and payload.get("status") == "success" else None)
        if data is not None:
            try:
                _cache_write(today, data)
            except OSError:
                pass  # valid response can still serve this call
            return data, "fresh"
    except (requests.RequestException, ValueError, TypeError, OSError):
        pass
    return (stale, "stale") if stale is not None else ([], "unavailable")


def calendar_status(exch: str, when: datetime) -> CalendarStatus:
    """Return whether the exchange calendar restricts this local timestamp.

    "open" only means the fresh calendar has no restriction here. Callers
    must separately apply the ordinary strategy hours. A stale cache may
    affirm a known closure but must not imply unrestricted trading.
    """
    local = _ist(when)
    if local.weekday() >= 5:
        return CalendarStatus("closed", "Weekend (regular scanner session)", "weekend")
    today = datetime.now(ZoneInfo(config.TZ)).date()
    if local.year != today.year:
        return CalendarStatus("unknown", "Calendar year unavailable", "unavailable")
    rows, source = _load(today)
    sessions: list[tuple[float, float]] = []
    names: list[str] = []
    for row in rows:
        if row["date"] != local.date().isoformat() or row["holiday_type"] not in RESTRICTIONS:
            continue
        name = row.get("description") or "Exchange holiday"
        if exch in row["closed_exchanges"]:
            return CalendarStatus("closed", name, source)
        for session in row["open_exchanges"]:
            if session["exchange"] == exch:
                sessions.append((session["start_time"], session["end_time"]))
                names.append(name)
    instant = local.timestamp() * 1000
    if sessions and not any(a <= instant <= b for a, b in sessions):
        return CalendarStatus("closed", names[0] + " (this session closed)", source)
    if source != "fresh":
        return CalendarStatus("unknown", "Calendar not current", source)
    return CalendarStatus("open", None, source)


def session_windows(
    exch: str,
    when: datetime,
    rows: list[dict],
    source: str = "fresh",
) -> tuple[tuple[datetime, datetime], ...] | None:
    """Intersect known calendar restrictions with the existing normal session.

    Returns IST windows, () for a known closed day, or None when the
    calendar is unknown. A stale positive restriction can narrow or close
    the session, but the absence of a restriction in stale data is not an
    open assertion. Never enables weekend or out-of-regular-hours trading.
    """
    d = _ist(when).date()
    if d.weekday() >= 5:
        return ()
    if source not in {"fresh", "stale"} or _validated(rows, d.year) is None:
        return None
    normal_start = datetime.combine(d, time(9, 15), ZoneInfo(config.TZ))
    normal_end = datetime.combine(d, time(15, 30), ZoneInfo(config.TZ))
    matched: list[tuple[datetime, datetime]] = []
    restricted = False
    for row in rows:
        if row["date"] != d.isoformat() or row["holiday_type"] not in RESTRICTIONS:
            continue
        if exch in row["closed_exchanges"]:
            return ()
        for session in row["open_exchanges"]:
            if session["exchange"] != exch:
                continue
            restricted = True
            start = max(normal_start, datetime.fromtimestamp(session["start_time"] / 1000, normal_start.tzinfo))
            end = min(normal_end, datetime.fromtimestamp(session["end_time"] / 1000, normal_start.tzinfo))
            if start < end:
                matched.append((start, end))
    if restricted:
        return tuple(sorted(matched))
    if source != "fresh":
        return None
    return ((normal_start, normal_end),)


def calendar_sessions(exch: str, when: datetime) -> tuple[tuple[datetime, datetime], ...] | None:
    """Read the current-year calendar and return regular-session intersections."""
    local = _ist(when)
    if local.weekday() >= 5:
        return ()
    today = datetime.now(ZoneInfo(config.TZ)).date()
    if local.year != today.year:
        return None
    rows, source = _load(today)
    return session_windows(exch, local, rows, source)



def calendar_sessions_map(exchanges: tuple[str, ...], when: datetime) -> dict[str, tuple[tuple[datetime, datetime], ...] | None]:
    """Read calendar once per cycle and return session bounds for each exchange."""
    local = _ist(when)
    if local.weekday() >= 5:
        return {exch: () for exch in exchanges}
    today = datetime.now(ZoneInfo(config.TZ)).date()
    if local.year != today.year:
        return {exch: None for exch in exchanges}
    rows, source = _load(today)
    return {exch: session_windows(exch, local, rows, source) for exch in exchanges}


def closed(exch: str, when: datetime) -> str | None:
    """Confirmed calendar closure, else None (legacy callers apply session hours).

    For explicit unknown/freshness use calendar_status(). Unknown is not
    represented as an invented holiday, which would trap date iteration.
    """
    status = calendar_status(exch, when)
    return status.reason if status.state == "closed" else None


def gate(exch: str, st: dict, when: datetime, send: Callable[[str], object]) -> bool:
    """True if closed; sends at most one Telegram note per exchange per day."""
    why = closed(exch, when)
    if not why:
        return False
    key = f"holiday:{exch}"
    if key not in st.setdefault("sent", []):
        send(f"📅 {exch} closed now: {why}. No signals until it reopens.")
        st["sent"].append(key)
    return True
