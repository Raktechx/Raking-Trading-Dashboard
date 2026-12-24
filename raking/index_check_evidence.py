"""Strict public projection of the latest recorded index checklist, not attempts."""
from __future__ import annotations

from datetime import datetime, timezone
import math
import re
from zoneinfo import ZoneInfo

INDEXES = ("NIFTY", "BANKNIFTY", "SENSEX")
SIDES = ("CE", "PE")
IST = ZoneInfo("Asia/Kolkata")
WIDE = re.compile(r"Wide opening range \(([0-9]{1,6}\.[0-9]{2}) of ([0-9]{1,6}(?:\.[0-9]{1,8})?)× ATR\)")
CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
LOCAL_STAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}")
TREND = ("Trend (VWAP + EMA20/50)", "Trend (VWAP + EMA20/50 + 15-min)")
WIDE_NAME = "Wide opening range (ATR)"


def _names(side: str) -> tuple[tuple[str, ...], ...]:
    word = "high" if side == "CE" else "low"
    return (TREND, ("ATM long build-up",), ("Put writing" if side == "CE" else "Call writing",),
            (f"Range {word} break", f"Range {word} break / pullback"),
            ("Volume > 20-candle avg",), (WIDE_NAME,))


def _error() -> None:
    raise ValueError("invalid index checklist evidence")


def _timestamp(value: object, generated_at: datetime, *, local: bool = False) -> datetime:
    if not isinstance(value, str) or generated_at.utcoffset() is None:
        raise ValueError("invalid index checklist timestamp")
    if local and LOCAL_STAMP.fullmatch(value):
        dt = datetime.fromisoformat(value).replace(tzinfo=IST)
    elif not local:
        dt = datetime.fromisoformat(value)
        if dt.utcoffset() is None or dt.astimezone(timezone.utc).isoformat() != value:
            raise ValueError("invalid public index checklist timestamp")
    else:
        raise ValueError("invalid source index checklist timestamp")
    if dt > generated_at:
        raise ValueError("future index checklist timestamp")
    return dt


def _bar(value: object, checked: datetime) -> None:
    if not isinstance(value, str) or not CLOCK.fullmatch(value) or value > checked.astimezone(IST).strftime("%H:%M"):
        _error()


def _number(value: object, *, positive: bool = False) -> None:
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0 or value > 1_000_000 or (positive and value == 0):
        _error()


def project_index_checks(raw: object, *, generated_at: datetime) -> dict | None:
    """Project only fixed boolean checks and opening-range numeric labels."""
    if not isinstance(raw, dict) or not isinstance(raw.get("checks"), dict):
        return None
    source = raw["checks"]
    checked = _timestamp(raw.get("checked_at"), generated_at, local=True)
    observed = _timestamp(raw.get("updated"), generated_at, local=True)
    if observed > checked:
        _error()
    projected = {}
    for index in INDEXES:
        item = source.get(index)
        if item is None:
            projected[index] = None
            continue
        if not isinstance(item, dict):
            _error()
        _bar(item.get("time"), observed)
        result = {"bar_time_ist": item["time"], "sides": {}}
        for side in SIDES:
            values = item.get(side)
            if values is None:
                result["sides"][side] = []
                continue
            if not isinstance(values, dict):
                _error()
            checks = []
            for variants in _names(side):
                candidates = []
                for key, flag in values.items():
                    if key in variants and key != WIDE_NAME:
                        candidates.append({"name": key, "met": flag, "measured_atr": None, "threshold_atr": None})
                    elif variants == (WIDE_NAME,) and isinstance(key, str) and (match := WIDE.fullmatch(key)):
                        candidates.append({"name": WIDE_NAME, "met": flag,
                                           "measured_atr": float(match[1]), "threshold_atr": float(match[2])})
                if len(candidates) > 1:
                    _error()
                checks.extend(candidates)
            result["sides"][side] = checks
        projected[index] = result
    if not any(item and any(item["sides"].values()) for item in projected.values()):
        return None
    public = {"checked_at": checked.astimezone(timezone.utc).isoformat(),
              "observed_at": observed.astimezone(timezone.utc).isoformat(), "indexes": projected}
    validate_index_checks(public, generated_at=generated_at)
    return public


def validate_index_checks(public: object, *, generated_at: datetime) -> None:
    """Reject all unexpected public keys, nonbooleans and invalid timestamps."""
    if not isinstance(public, dict) or set(public) != {"checked_at", "observed_at", "indexes"}:
        _error()
    checked = _timestamp(public["checked_at"], generated_at)
    observed = _timestamp(public["observed_at"], generated_at)
    if observed > checked:
        _error()
    indexes = public["indexes"]
    if not isinstance(indexes, dict) or set(indexes) != set(INDEXES):
        _error()
    count = 0
    for item in indexes.values():
        if item is None:
            continue
        if not isinstance(item, dict) or set(item) != {"bar_time_ist", "sides"}:
            _error()
        _bar(item["bar_time_ist"], observed)
        if not isinstance(item["sides"], dict) or set(item["sides"]) != set(SIDES):
            _error()
        for side, checks in item["sides"].items():
            if not isinstance(checks, list) or len(checks) > 6:
                _error()
            groups = _names(side)
            seen = set()
            for row in checks:
                if not isinstance(row, dict) or set(row) != {"name", "met", "measured_atr", "threshold_atr"} or type(row["met"]) is not bool:
                    _error()
                slot = next((i for i, group in enumerate(groups) if row["name"] in group), None)
                if slot is None or slot in seen:
                    _error()
                seen.add(slot)
                if row["name"] == WIDE_NAME:
                    _number(row["measured_atr"])
                    _number(row["threshold_atr"], positive=True)
                elif row["measured_atr"] is not None or row["threshold_atr"] is not None:
                    _error()
                count += 1
    if not count:
        _error()
