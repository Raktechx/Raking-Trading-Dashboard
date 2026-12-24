"""Public market context from existing local records only (no broker/network).
All times denote recorded evidence, not streaming quotes or new signals.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import math
from pathlib import Path
import re
from typing import Any
from zoneinfo import ZoneInfo


INDEXES = ("NIFTY", "BANKNIFTY", "SENSEX")
IST = ZoneInfo("Asia/Kolkata")
SCHEMA_VERSION = 1
STALE_SECONDS = 15 * 60
MAX_JSON_BYTES = 16_000_000
SYMBOL = re.compile(r"[A-Z0-9&.-]{1,18}")
LOCAL_SECOND = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
LOCAL_MINUTE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
CHART_FIELDS = ("bar_close", "open", "high", "low", "close", "vwap", "ema_f", "ema_s")
INDEX_FIELDS = {"symbol", "source", "observed_at", "freshness", "age_seconds", "price", "price_basis",
                "change_pct", "change_basis", "vwap", "vwap_position", "trend", "ema20", "ema50",
                "or_high", "or_low", "or_width_atr", "atr", "atr_basis", "day_high", "day_low"}
CANDIDATE_FIELDS = {"symbol", "change_pct", "price", "side"}
BREADTH_FIELDS = {"source", "observed_at", "freshness", "universe_count", "universe_basis", "universe_day",
                  "observed_count", "advancers", "decliners", "unchanged", "reason", "candidates"}
EVENT_FIELDS = {"expiry", "holiday", "result", "expiry_status", "holiday_status", "result_status"}
VIX_FIELDS = {"value", "observed_at", "source", "freshness", "age_seconds", "reason"}


def _unique_pairs(items):
    out = {}
    for key, value in items:
        if key in out:
            raise ValueError("duplicate JSON field")
        out[key] = value
    return out


def _read(path: Path) -> dict:
    try:
        if path.is_symlink() or not path.is_file():
            return {}
        with path.open("rb") as handle:
            payload = handle.read(MAX_JSON_BYTES + 1)
        if len(payload) > MAX_JSON_BYTES:
            return {}
        value = json.loads(payload, object_pairs_hook=_unique_pairs)
        return value if isinstance(value, dict) else {}
    except (OSError, UnicodeError, ValueError, RecursionError):
        return {}


def _local(value: Any, *, minute: bool = False) -> datetime | None:
    if not isinstance(value, str) or not (LOCAL_MINUTE if minute else LOCAL_SECOND).fullmatch(value):
        return None
    try:
        return datetime.fromisoformat(value).replace(tzinfo=IST)
    except (ValueError, OverflowError):
        return None


def _date(value: Any) -> date | None:
    if not isinstance(value, str) or not DATE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(timezone.utc).isoformat() if value is not None else None


def _num(value: Any, *, positive: bool = False) -> float | None:
    if type(value) not in (int, float):
        return None
    try:
        result = float(value)
        if not math.isfinite(result) or abs(result) > 1_000_000_000 or (positive and result <= 0):
            return None
        return result
    except (ValueError, OverflowError):
        return None


def _age(now: datetime, stamp: datetime, *, source_ok: bool = True) -> tuple[int, str]:
    seconds = max(0, (now - stamp).total_seconds())
    age = math.floor(seconds)
    return age, "current" if seconds <= STALE_SECONDS and source_ok else "stale"


def _empty_index(symbol: str) -> dict:
    row = dict.fromkeys(sorted(INDEX_FIELDS))
    row.update(symbol=symbol, freshness="unavailable")
    return row


def _chart(raw: Any, *, updated: datetime) -> list[dict] | None:
    if not isinstance(raw, dict) or not set(CHART_FIELDS).issubset(raw):
        return None
    if any(not isinstance(raw[key], list) for key in CHART_FIELDS):
        return None
    count = len(raw["bar_close"])
    if not 1 <= count <= 75 or any(len(raw[key]) != count for key in CHART_FIELDS):
        return None
    rows, prior = [], None
    for i in range(count):
        bar = _local(raw["bar_close"][i], minute=True)
        if (bar is None or bar > updated or bar.date() != updated.date() or
                not "09:20" <= bar.strftime("%H:%M") <= "15:30" or bar.minute % 5 != 0 or
                (prior is not None and bar <= prior)):
            return None
        values = {key: _num(raw[key][i], positive=True) for key in CHART_FIELDS[1:]}
        op, hi, lo, close = (values[key] for key in ("open", "high", "low", "close"))
        if any(v is None for v in (op, hi, lo, close)):
            return None
        assert op is not None and hi is not None and lo is not None and close is not None
        if hi < max(op, lo, close) or lo > min(op, hi, close):
            return None
        rows.append(dict(values, stamp=bar))
        prior = bar
    return rows


def _continuous(rows):
    return bool(rows) and all(b["stamp"] - a["stamp"] == timedelta(minutes=5)
                              for a, b in zip(rows, rows[1:]))


def _index_rows(raw: dict, now: datetime, updated: datetime | None, checked: datetime | None) -> list[dict]:
    charts, checks, status = (raw.get(k) for k in ("charts", "checks", "status"))
    output = []
    for symbol in INDEXES:
        row = _empty_index(symbol)
        output.append(row)
        if updated is None or not isinstance(charts, dict):
            continue
        bars = _chart(charts.get(symbol), updated=updated)
        if bars is None:
            continue
        last = bars[-1]
        source_ok = (checked is not None and updated <= checked and isinstance(status, dict)
                     and status.get(symbol) == "OK" and raw.get("market") == "🟢 Market open"
                     and updated.date() == now.astimezone(IST).date())
        age, freshness = _age(now, last["stamp"], source_ok=bool(source_ok))
        price, vwap, ef, es = (last[key] for key in ("close", "vwap", "ema_f", "ema_s"))
        position = ("above" if price > vwap else "below" if price < vwap else "at") if vwap is not None else None
        trend = None if vwap is None or ef is None or es is None else (
            "bullish" if price > vwap and ef > es else "bearish" if price < vwap and ef < es else "mixed")
        row.update(source="live_state_chart", observed_at=_iso(last["stamp"]), freshness=freshness,
                   age_seconds=age, price=price, price_basis="future_5m_close",
                   vwap=vwap, vwap_position=position, trend=trend, ema20=ef, ema50=es)
        from_open = bars[0]["stamp"].strftime("%H:%M") == "09:20" and _continuous(bars)
        if from_open:
            try:
                change = _num(round((price / bars[0]["open"] - 1) * 100, 4))
            except (OverflowError, ZeroDivisionError):
                change = None
            row.update(change_pct=change, change_basis="future_session_open" if change is not None else None,
                       day_high=max(b["high"] for b in bars), day_low=min(b["low"] for b in bars))
        if len(bars) >= 3 and [b["stamp"].strftime("%H:%M") for b in bars[:3]] == ["09:20", "09:25", "09:30"]:
            row.update(or_high=max(b["high"] for b in bars[:3]), or_low=min(b["low"] for b in bars[:3]))
            check = checks.get(symbol) if isinstance(checks, dict) else None
            if isinstance(check, dict) and check.get("time") == last["stamp"].strftime("%H:%M"):
                ratio = _num(check.get("or_width_atr"))
                if ratio is not None and ratio >= 0:
                    row["or_width_atr"] = ratio
        if len(bars) >= 15 and _continuous(bars[-15:]):
            segment = bars[-15:]
            tr = [max(b["high"] - b["low"], abs(b["high"] - a["close"]), abs(b["low"] - a["close"]))
                  for a, b in zip(segment, segment[1:])]
            row.update(atr=round(math.fsum(tr) / 14, 4), atr_basis="future_5m_tr14_simple")
    return output


def _symbol(value: Any) -> bool:
    return isinstance(value, str) and SYMBOL.fullmatch(value) is not None


def _breadth(raw, orb, now, updated, checked):
    cache_day = _date(orb.get("day"))
    actual_orb = orb.get("orb")
    count = None
    if cache_day is not None and cache_day <= now.astimezone(IST).date() and isinstance(actual_orb, dict):
        valid = [1 for sym, value in actual_orb.items() if _symbol(sym) and isinstance(value, list) and len(value) == 3
                 and _num(value[0], positive=True) is not None and _num(value[1], positive=True) is not None and value[0] >= value[1]]
        if valid:
            count = len(valid)
    candidates = []
    seen = set()
    source = raw.get("top_stocks")
    if updated is not None and isinstance(source, list) and len(source) <= 1000:
        for item in source:
            if not isinstance(item, dict):
                continue
            sym, side = item.get("symbol"), item.get("side")
            px, chg = _num(item.get("ltp"), positive=True), _num(item.get("day_pct"))
            if _symbol(sym) and side in ("CE", "PE") and px is not None and chg is not None:
                if sym in seen:
                    candidates = []   # repeated identity makes the candidate cohort ambiguous
                    break
                seen.add(sym)
                candidates.append({"symbol": sym, "side": side, "price": px, "change_pct": chg})
    fresh = "unavailable"
    if candidates and updated is not None:
        status = raw.get("status")
        _, fresh = _age(now, updated, source_ok=(checked is not None and checked >= updated and isinstance(status, dict)
                         and isinstance(status.get("STOCKS"), str) and status["STOCKS"].startswith("OK")
                         and raw.get("market") == "🟢 Market open"))
    return {"source": "live_state_top_stocks" if candidates else None,
            "observed_at": _iso(updated) if candidates else None, "freshness": fresh,
            "universe_count": count, "universe_basis": "or_cache_valid_symbols_only" if count is not None else None,
            "universe_day": cache_day.isoformat() if count is not None else None,
            "observed_count": len(candidates) if candidates else None,
            "advancers": None, "decliners": None, "unchanged": None,
            "reason": "full_stock_quote_universe_not_retained", "candidates": candidates}


def _signal_stamp(record, now):
    stamp = _local(record.get("created_at"))
    day = _date(record.get("day"))
    hm = record.get("signal_time")
    if (stamp is None or day is None or stamp.date() != day or stamp > now or
            not isinstance(hm, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", hm)
            or stamp.strftime("%H:%M") < hm):
        return None
    return stamp


def _signal_context(raw, now):
    vix_records = {}
    expiries = {}
    today = now.astimezone(IST).date()
    for rec in raw.values():
        if not isinstance(rec, dict) or rec.get("index") not in INDEXES or rec.get("group") != "INDEX":
            continue
        stamp = _signal_stamp(rec, now)
        if stamp is None:
            continue
        vix = _num(rec.get("vix_at"), positive=True)
        if vix is not None:
            vix_records.setdefault(stamp, set()).add(vix)
        expiry = _date(rec.get("expiry"))
        if expiry is not None and expiry >= today and expiry >= stamp.date():
            key = (rec["index"], expiry)
            if key not in expiries or stamp > expiries[key]:
                expiries[key] = stamp
    latest = max(vix_records, default=None)
    vix = {"value": None, "observed_at": None, "source": None, "freshness": "unavailable",
           "age_seconds": None, "reason": "no_dated_signal_vix"}
    if latest is not None and len(vix_records[latest]) == 1:
        age, _ = _age(now, latest)
        vix.update(value=next(iter(vix_records[latest])), observed_at=_iso(latest), source="recorded_signal_vix",
                   freshness="historical", age_seconds=age, reason="signal_record_time_not_quote_time")
    elif latest is not None:
        vix["reason"] = "conflicting_signal_vix"
    events = [{"symbol": sym, "date": expiry.isoformat(), "observed_at": _iso(stamp),
               "source": "recorded_signal_expiry", "cycle": None}
              for (sym, expiry), stamp in sorted(expiries.items(), key=lambda item: (item[0][1], item[0][0]))]
    return events, vix


def _holidays(raw, now):
    """Read the B3 cache only, without importing its network/token code."""
    fetched = _date(raw.get("fetched"))
    rows = raw.get("data")
    today = now.astimezone(IST).date()
    if fetched is None or fetched > today or fetched.year != today.year or not isinstance(rows, list) or len(rows) > 500:
        return [], "unavailable"
    events = set()
    for row in rows:
        if not isinstance(row, dict):
            return [], "unavailable"
        day = _date(row.get("date"))
        kind = row.get("holiday_type")
        closed, opened = row.get("closed_exchanges"), row.get("open_exchanges")
        if (day is None or day.year != fetched.year or kind not in ("TRADING_HOLIDAY", "SPECIAL_TIMING", "SETTLEMENT_HOLIDAY")
                or not isinstance(closed, list) or any(not isinstance(x, str) for x in closed)
                or not isinstance(opened, list)):
            return [], "unavailable"
        sessions = []
        for item in opened:
            if not isinstance(item, dict) or not isinstance(item.get("exchange"), str):
                return [], "unavailable"
            # Millisecond timestamp exceeds numeric display bound, validate separately.
            a, b = item.get("start_time"), item.get("end_time")
            try:
                if type(a) not in (int, float) or type(b) not in (int, float) or not (math.isfinite(a) and math.isfinite(b) and 0 <= a < b):
                    return [], "unavailable"
                start = datetime.fromtimestamp(a / 1000, IST)
                end = datetime.fromtimestamp(b / 1000, IST)
                if start.date() != day or end.date() != day:
                    return [], "unavailable"
            except (ValueError, OverflowError, OSError):
                return [], "unavailable"
            sessions.append(item["exchange"])
        if day < today or kind == "SETTLEMENT_HOLIDAY":
            continue
        for exchange in ("NSE", "BSE"):
            if exchange in closed:
                events.add((day.isoformat(), exchange, "closed"))
            elif exchange in sessions:
                events.add((day.isoformat(), exchange, "special_session"))
    return [{"date": d, "exchange": e, "kind": k, "observed_at": fetched.isoformat(), "source": "b3_holiday_cache"}
            for d, e, k in sorted(events)], "current" if fetched == today else "stale"


def build_market_context(root: Path, *, now: datetime) -> dict:
    """Build strict staging-safe market data from known local paths, read-only."""
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("market context requires aware time")
    data = root / "data"
    raw = _read(data / "live_state.json")
    updated, checked = (_local(raw.get(k)) for k in ("updated", "checked_at"))
    if updated is not None and updated > now:
        updated = None
    if checked is not None and (checked > now or (updated is not None and checked < updated)):
        checked = None
    expiry, vix = _signal_context(_read(data / "signals.json"), now)
    holidays, holiday_status = _holidays(_read(data / "cache/holidays.json"), now)
    result = {"schema_version": SCHEMA_VERSION, "checked_at": _iso(now),
              "indices": _index_rows(raw, now, updated, checked),
              "breadth": _breadth(raw, _read(data / "stock_orb.json"), now, updated, checked),
              "sectors": {"status": "unavailable", "reason": "no_sector_mapping_and_full_quotes", "rows": []},
              "events": {"expiry": expiry, "holiday": holidays, "result": [],
                         "expiry_status": "recorded_only" if expiry else "unavailable",
                         "holiday_status": holiday_status, "result_status": "unavailable"}, "vix": vix}
    validate_market_context(result, now=now)
    return result


def _fail():
    raise ValueError("invalid market context")


def _exact(item, fields):
    if not isinstance(item, dict) or set(item) != fields:
        _fail()


def _public_stamp(value, *, until, optional=False):
    if value is None and optional:
        return None
    if not isinstance(value, str) or len(value) > 40:
        _fail()
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.utcoffset() is None or _iso(stamp) != value or stamp > until:
            _fail()
        return stamp
    except (ValueError, OverflowError):
        _fail()


def _numeric(value, *, positive=False, nonnegative=False):
    if value is not None and (_num(value, positive=positive) is None or (nonnegative and value < 0)):
        _fail()


def _count(value):
    if value is not None and (type(value) is not int or value < 0):
        _fail()


def validate_market_context(context: object, *, now: datetime | None = None) -> None:
    """Enforce the exact public field boundary and reject untrusted text."""
    if now is not None and (not isinstance(now, datetime) or now.utcoffset() is None):
        _fail()
    _exact(context, {"schema_version", "checked_at", "indices", "breadth", "sectors", "events", "vix"})
    if type(context["schema_version"]) is not int or context["schema_version"] != SCHEMA_VERSION:
        _fail()
    checked = _public_stamp(context["checked_at"], until=now if now is not None else datetime.max.replace(tzinfo=timezone.utc))
    items = context["indices"]
    if not isinstance(items, list) or len(items) != len(INDEXES):
        _fail()
    for symbol, item in zip(INDEXES, items):
        _exact(item, INDEX_FIELDS)
        if item["symbol"] != symbol or item["freshness"] not in ("current", "stale", "unavailable"):
            _fail()
        if item["freshness"] == "unavailable":
            if item != _empty_index(symbol):
                _fail()
            continue
        observed = _public_stamp(item["observed_at"], until=checked)
        if item["source"] != "live_state_chart" or item["price_basis"] != "future_5m_close" or item["price"] is None:
            _fail()
        age, fresh = _age(checked, observed)
        if type(item["age_seconds"]) is not int or item["age_seconds"] != age or (item["freshness"] == "current" and fresh != "current"):
            _fail()
        for key in ("price", "vwap", "ema20", "ema50", "or_high", "or_low", "day_high", "day_low"):
            _numeric(item[key], positive=True)
        for key in ("or_width_atr", "atr"):
            _numeric(item[key], nonnegative=True)
        _numeric(item["change_pct"])
        if item["change_basis"] != (None if item["change_pct"] is None else "future_session_open"):
            _fail()
        if item["atr_basis"] != (None if item["atr"] is None else "future_5m_tr14_simple"):
            _fail()
        if item["vwap_position"] not in (None, "above", "below", "at") or item["trend"] not in (None, "bullish", "bearish", "mixed"):
            _fail()
        px, vwap, ef, es = (item[k] for k in ("price", "vwap", "ema20", "ema50"))
        position = ("above" if px > vwap else "below" if px < vwap else "at") if vwap is not None else None
        trend = None if vwap is None or ef is None or es is None else (
            "bullish" if px > vwap and ef > es else "bearish" if px < vwap and ef < es else "mixed")
        if item["vwap_position"] != position or item["trend"] != trend:
            _fail()
        for a, b in (("or_high", "or_low"), ("day_high", "day_low")):
            if (item[a] is None) != (item[b] is None) or (item[a] is not None and item[a] < item[b]):
                _fail()
        if item["day_high"] is not None and not item["day_low"] <= px <= item["day_high"]:
            _fail()
        if item["or_width_atr"] is not None and item["or_high"] is None:
            _fail()
    breadth = context["breadth"]
    _exact(breadth, BREADTH_FIELDS)
    if breadth["reason"] != "full_stock_quote_universe_not_retained" or any(breadth[k] is not None for k in ("advancers", "decliners", "unchanged")):
        _fail()
    _count(breadth["universe_count"])
    _count(breadth["observed_count"])
    if breadth["universe_count"] is None:
        if breadth["universe_basis"] is not None or breadth["universe_day"] is not None:
            _fail()
    elif breadth["universe_basis"] != "or_cache_valid_symbols_only" or _date(breadth["universe_day"]) is None or _date(breadth["universe_day"]) > checked.astimezone(IST).date():
        _fail()
    candidates = breadth["candidates"]
    if not isinstance(candidates, list) or len(candidates) > 1000:
        _fail()
    if candidates:
        observed = _public_stamp(breadth["observed_at"], until=checked)
        if breadth["source"] != "live_state_top_stocks" or breadth["observed_count"] != len(candidates) or breadth["freshness"] not in ("current", "stale"):
            _fail()
        if breadth["freshness"] == "current" and _age(checked, observed)[1] != "current":
            _fail()
    elif any(breadth[k] is not None for k in ("source", "observed_at", "observed_count")) or breadth["freshness"] != "unavailable":
        _fail()
    symbols = set()
    for item in candidates:
        _exact(item, CANDIDATE_FIELDS)
        if not _symbol(item["symbol"]) or item["symbol"] in symbols or item["side"] not in ("CE", "PE") or item["price"] is None or item["change_pct"] is None:
            _fail()
        _numeric(item["price"], positive=True)
        _numeric(item["change_pct"])
        symbols.add(item["symbol"])
    if context["sectors"] != {"status": "unavailable", "reason": "no_sector_mapping_and_full_quotes", "rows": []}:
        _fail()
    events = context["events"]
    _exact(events, EVENT_FIELDS)
    if not isinstance(events["expiry"], list) or not isinstance(events["holiday"], list) or events["result"] != [] or events["result_status"] != "unavailable":
        _fail()
    if events["expiry_status"] != ("recorded_only" if events["expiry"] else "unavailable") or events["holiday_status"] not in ("current", "stale", "unavailable"):
        _fail()
    today = checked.astimezone(IST).date()
    seen = set()
    for event in events["expiry"]:
        _exact(event, {"symbol", "date", "observed_at", "source", "cycle"})
        day = _date(event["date"])
        stamp = _public_stamp(event["observed_at"], until=checked)
        if event["symbol"] not in INDEXES or day is None or day < today or day < stamp.astimezone(IST).date() or event["source"] != "recorded_signal_expiry" or event["cycle"] is not None:
            _fail()
        key = (event["symbol"], day)
        if key in seen:
            _fail()
        seen.add(key)
    seen = set()
    for event in events["holiday"]:
        _exact(event, {"date", "exchange", "kind", "observed_at", "source"})
        day, fetched = _date(event["date"]), _date(event["observed_at"])
        if (day is None or fetched is None or fetched > today or day < today or day.year != fetched.year or event["exchange"] not in ("NSE", "BSE")
                or event["source"] != "b3_holiday_cache" or event["kind"] not in ("closed", "special_session")
                or events["holiday_status"] != ("current" if fetched == today else "stale")):
            _fail()
        key = (day, event["exchange"], event["kind"])
        if key in seen:
            _fail()
        seen.add(key)
    vix = context["vix"]
    _exact(vix, VIX_FIELDS)
    if vix["value"] is None:
        if any(vix[k] is not None for k in ("observed_at", "source", "age_seconds")) or vix["freshness"] != "unavailable" or vix["reason"] not in ("no_dated_signal_vix", "conflicting_signal_vix"):
            _fail()
    else:
        _numeric(vix["value"], positive=True)
        observed = _public_stamp(vix["observed_at"], until=checked)
        if vix["source"] != "recorded_signal_vix" or vix["freshness"] != "historical" or vix["reason"] != "signal_record_time_not_quote_time" or type(vix["age_seconds"]) is not int or vix["age_seconds"] != _age(checked, observed)[0]:
            _fail()
