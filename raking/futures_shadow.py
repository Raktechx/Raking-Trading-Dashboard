"""Prospective futures research (#167), never consumed by live trading.

Run after close with the existing read-only client. All fills are modeled
from observed contract OHLC; missing evidence is never replaced by spot.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import math
import re
from collections import Counter
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from time import monotonic
from zoneinfo import ZoneInfo

from . import config, holidays
from .costs import fut_charges_detail
from .upstox import Upstox
from run_futures_research import Bar, atr14

TZ = ZoneInfo(config.TZ)
DAILY = "futures_daily.csv.gz"
SHADOW = "futures_shadow.csv.gz"
STATUS = "futures_shadow_status.json"
DAILY_FIELDS = ("day", "symbol", "exchange", "contract", "instrument_key", "expiry",
                "lot", "role", "open", "high", "low", "close", "volume", "oi",
                "spot_close", "basis", "source")
SHADOW_FIELDS = ("id", "signal_day", "symbol", "exchange", "family", "variant",
                 "direction", "source_id", "signal_contract", "stop_distance",
                 "target_r", "hold", "signal_atr", "expected_cost", "target_cost_ratio",
                 "cost_filter_pass", "status", "entry_day", "entry_contract",
                 "entry_expiry", "lot", "entry", "last_day", "days", "exit_day",
                 "exit", "exit_reason", "gross", "slippage", "charges", "net",
                 "cost_status")
# Claude #167 follow-up 8095309652: one source-aligned candidate.
FAMILY = "live_swing_rsi2"
VARIANT = "long_atr2_hold10"
HOLD = 10
SLIPPAGE = .0005
INDEX_SYMBOLS = ("NIFTY", "BANKNIFTY", "SENSEX")
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9&_.-]{0,39}")
KEY = re.compile(r"(?:NSE|BSE)_FO\|[0-9]+")
CONTRACT = re.compile(r"[A-Z0-9][A-Z0-9 &_.-]{0,99}")


def positive(value):
    if isinstance(value, bool):
        raise ValueError("boolean price")
    n = float(value)
    if not math.isfinite(n) or n <= 0:
        raise ValueError("invalid positive number")
    return n


def date_value(value):
    return date.fromisoformat(str(value))


def contract_record(symbol, row, today, role):
    """Allowlist public contract fields, reject invalid/ambiguous metadata."""
    expiry = date_value(row["expiry_date"])
    lot = positive(row["lot_size"])
    key, name = str(row["instrument_key"]), str(row["trading_symbol"])
    exchange = "BSE" if symbol == "SENSEX" else "NSE"
    if (not SYMBOL.fullmatch(symbol) or not KEY.fullmatch(key)
            or not key.startswith(exchange + "_FO|")
            or not CONTRACT.fullmatch(name) or expiry < today
            or not lot.is_integer() or row.get("segment") != exchange + "_FO"):
        raise ValueError("invalid futures contract")
    return dict(symbol=symbol, exchange=exchange, contract=name,
                instrument_key=key, expiry=expiry.isoformat(), lot=int(lot),
                role=role, underlying_key=row.get("underlying_key"))


def strong_signals(data_dir, today):
    """Actual same-day Strong swing source, not a new screening algorithm."""
    found, errors = {}, Counter()
    day = today.isoformat()
    try:
        state = json.loads((data_dir / "pullback_signals.json").read_text())
        if state.get("last_bar") != day:
            errors["swing_source_not_current"] += 1
            return found, errors
        for row in state["pending"] + state["open"] + state["closed"]:
            try:
                if row.get("signal") != day:
                    continue
                symbol, rsi = row["sym"], float(row["rsi2"])
                if (not isinstance(symbol, str) or not SYMBOL.fullmatch(symbol)
                        or symbol in INDEX_SYMBOLS or not math.isfinite(rsi) or not 0 <= rsi <= 100):
                    raise ValueError("invalid Strong source")
                if rsi < 2:
                    found[symbol] = day + "|" + symbol
            except (KeyError, ValueError, TypeError, OverflowError, AttributeError):
                errors["invalid_swing_signal"] += 1
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        errors["swing_source_unavailable"] += 1
    return found, errors


def universe(api, today, sessions, sources, ledger):
    """Only instruments needed by today's Strong signals or unresolved positions."""
    found, errors, listed = {}, Counter(), {}
    active = [r for r in ledger.values() if r["status"] in ("pending", "open")]
    if not sessions["NSE"] or not (sources or active):
        return [], errors, listed
    try:
        master = api.master("NSE")
        stocks = master[(master["instrument_type"] == "FUT")
                        & (master["segment"] == "NSE_FO")
                        & (master["underlying_type"] == "EQUITY")]
        for symbol in sorted(set(sources) | {r["symbol"] for r in active}):
            group = stocks[stocks["underlying_symbol"] == symbol].to_dict("records")
            rows = sorted((r for r in group if date_value(r["expiry_date"]) >= today),
                          key=lambda r: date_value(r["expiry_date"]))
            if symbol in sources:
                # On expiry day choose the next listed contract for the planned
                # next-session entry; never generate an expiry-day position.
                available = [r for r in rows if date_value(r["expiry_date"]) > today]
                if not available:
                    errors["strong_no_listed_future"] += 1
                else:
                    try:
                        expiry = date_value(available[0]["expiry_date"])
                        if len({r["instrument_key"] for r in available
                                if date_value(r["expiry_date"]) == expiry}) != 1:
                            raise ValueError("ambiguous contract")
                        record = contract_record(symbol, available[0], today, "near")
                        listed[symbol] = record
                        found[record["instrument_key"]] = record
                    except Exception:
                        errors["strong_contract_unavailable"] += 1
            for position in (r for r in active if r["symbol"] == symbol):
                key = position["entry_contract"] if position["status"] == "open" else position["signal_contract"]
                if key in found:
                    continue
                matches = [r for r in rows if r["instrument_key"] == key]
                if len(matches) != 1:
                    errors["held_contract_unavailable"] += 1
                    continue
                try:
                    found[key] = contract_record(symbol, matches[0], today, "held")
                except Exception:
                    errors["held_contract_unavailable"] += 1
    except Exception:
        errors["stock_universe_unavailable"] += 1
    return list(found.values()), errors, listed


def normalized_bars(frame, today, *, future):
    """One validated day per timestamp; never use data beyond the run date."""
    rows = {}
    for raw in frame.to_dict("records"):
        stamp = raw["ts"]
        if stamp.tzinfo is None:
            raise ValueError("naive daily timestamp")
        day = stamp.tz_convert(TZ).date()
        if day > today:
            raise ValueError("future bar")
        o, h, lo, c = (positive(raw[k]) for k in ("open", "high", "low", "close"))
        if h < max(o, lo, c) or lo > min(o, h, c):
            raise ValueError("invalid OHLC")
        volume = float(raw["volume"])
        if not math.isfinite(volume) or volume < 0 or (future and volume == 0):
            # Zero/no-volume is not an executable futures candle.
            continue
        oi = raw.get("oi")
        # Upstox normalizes absent OI to zero; zero is ambiguous, not observed OI.
        oi = float(oi) if oi is not None else 0.0
        if not math.isfinite(oi) or oi < 0:
            raise ValueError("invalid open interest")
        value = (Bar(day, o, h, lo, c), volume, oi if oi > 0 else None)
        if day in rows and rows[day] != value:
            raise ValueError("conflicting daily bars")
        rows[day] = value
    return rows


def valid_spot_key(key):
    return isinstance(key, str) and re.fullmatch(
        r"(NSE_EQ\|[A-Z0-9]+|(?:NSE|BSE)_INDEX\|[A-Za-z0-9 ]+)", key)


def collect_contract(api, record, today, deadline=float("inf")):
    """Capture the documented current-day contract candle before any warm-up."""
    if monotonic() >= deadline:
        return None, "capture_budget_exhausted"
    try:
        fut = normalized_bars(api.daily_today(record["instrument_key"]), today, future=True)
        bar, volume, oi = fut[today]
    except Exception:
        return None, "missing_contract_bar"
    spot_close = None
    try:
        key = record["underlying_key"]
        if monotonic() < deadline and valid_spot_key(key):
            spot = normalized_bars(api.daily_today(key), today, future=False)
            spot_close = spot[today][0].close
    except Exception:
        pass
    row = {k: record[k] for k in DAILY_FIELDS if k in record}
    row.update(day=today.isoformat(), open=bar.open, high=bar.high, low=bar.low,
               close=bar.close, volume=volume, oi=oi, spot_close=spot_close,
               basis=bar.close - spot_close if spot_close is not None else None,
               source="upstox_intraday_daily_contract")
    return row, "ok"


def candidate_history(api, record, row, today, deadline):
    """Prior-only same-contract history, followed by the observed daily candle.

    Match independently observed underlying sessions. Warmup gaps prevent a
    signal, never prevent capture. No historical signal backfill.
    """
    if record["symbol"] in INDEX_SYMBOLS:
        return [], "index_reference_only"
    if record["role"] != "near":
        return [], "not_near"
    key = record["underlying_key"]
    if row["spot_close"] is None or not valid_spot_key(key):
        return [], "warmup_unavailable"
    if monotonic() >= deadline:
        return [], "warmup_budget_exhausted"
    try:
        start, end = today - timedelta(days=120), today - timedelta(days=1)
        fut = normalized_bars(api.daily(record["instrument_key"], start, end), end, future=True)
        if monotonic() >= deadline:
            return [], "warmup_budget_exhausted"
        spot = normalized_bars(api.daily(key, start, end), end, future=False)
        dates = []
        for d in reversed(sorted(spot)[-59:]):
            if d not in fut:
                break
            dates.append(d)
        dates.reverse()
        if len(dates) < 14:
            return [], "warmup_unavailable"
        # Explicit observed-session warmup only; archival session completeness
        # is not exchange-certified. The current bar has already passed validation.
        warm = [fut[d][0] for d in dates]
        warm.append(Bar(today, *(row[k] for k in ("open", "high", "low", "close"))))
        return warm, "warmup_ok" if len(warm) >= 51 else "atr_only_warmup"
    except Exception:
        return [], "warmup_unavailable"


def read_rows(path, fields):
    if not path.exists():
        return []
    with gzip.open(path, "rt", newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if tuple(reader.fieldnames or ()) != fields:
            raise ValueError("unexpected archive schema")
        rows = list(reader)
    if any(None in row or any(v is None for v in row.values()) for row in rows):
        raise ValueError("invalid archive row")
    return rows


def write_rows(path, fields, rows):
    """Stable gzip encoding and deterministic row ordering, no wall-clock header."""
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)


def string_row(row, fields):
    return {k: "" if row.get(k) is None else str(row[k]) for k in fields}


def unique_rows(rows, key):
    out = {}
    for row in rows:
        k = key(row)
        if k in out and out[k] != row:
            raise ValueError("conflicting archive rows")
        out[k] = row
    return out


def shadow_row(bar, family, variant, direction, source_id, stop, target, hold, atr=None):
    day, symbol = bar["day"], bar["symbol"]
    row = dict(id="|".join((day, symbol, family, variant, source_id)), signal_day=day,
               symbol=symbol, exchange=bar["exchange"], family=family, variant=variant,
               direction=direction, source_id=source_id, signal_contract=bar["instrument_key"],
               stop_distance=stop, target_r=target, hold=hold, status="pending",
               signal_atr=atr, last_day=day, days=0)
    return string_row(row, SHADOW_FIELDS)


def source_rows(sources, listed, captured, atr_by_symbol):
    """One long, ten-session, 2×ATR paper intent per listed Strong signal."""
    result, diagnostics = [], Counter()
    for symbol, source in sources.items():
        contract = listed.get(symbol)
        if not contract:
            continue  # not confirmed F&O; counted by universe
        bar = captured.get(contract["instrument_key"])
        atr = atr_by_symbol.get(symbol)
        if bar is None or atr is None or atr <= 0:
            signal_bar = dict(contract, day=source.split("|")[0])
            row = shadow_row(signal_bar, FAMILY, VARIANT, "long", source,
                             None, None, HOLD, None)
            reason = "signal_contract_bar_unavailable" if bar is None else "signal_atr_unavailable"
            diagnostics[reason] += 1
            result.append(mark_unpriced(row, reason))
        else:
            result.append(shadow_row(bar, FAMILY, VARIANT, "long", source,
                                     2 * atr, None, HOLD, atr))
    return result, diagnostics


def mark_unpriced(row, reason):
    row.update(status="unpriced", exit_reason=reason, cost_status="unavailable")
    return row


def close_trade(row, bar, price, reason):
    entry, lot = positive(row["entry"]), positive(row["lot"])
    long = row["direction"] == "long"
    gross = (price - entry if long else entry - price) * lot
    slip = (entry + price) * lot * SLIPPAGE
    row.update(status="closed", exit_day=bar["day"], exit=str(price),
               exit_reason=reason, gross=str(gross), slippage=str(slip),
               cost_status="bse_rate_unverified" if row["exchange"] == "BSE" else "modeled_nse")
    if row["exchange"] == "NSE":
        # STT belongs to sell leg date; conservative adverse fills both ways.
        buy, sell = (entry, price) if long else (price, entry)
        sell_day = date_value(bar["day"] if long else row["entry_day"])
        charges = fut_charges_detail(buy * (1 + SLIPPAGE), sell * (1 - SLIPPAGE), lot, sell_day)["total"]
        row.update(charges=str(charges), net=str(gross - slip - charges))
    return row


def advance(row, today, near, by_contract, session_for):
    """One new session at a time. Gaps/expiry never invent fills or rolls."""
    if row["status"] not in ("pending", "open") or date_value(row["last_day"]) >= today:
        return row
    exchange, symbol = row["exchange"], row["symbol"]
    current = session_for(exchange, today)
    if current is None:
        # Current coverage is reported; a later observed session will reject
        # an unresolved intervening gap rather than fabricate a missing open.
        return row
    if not current:
        return row
    day = date_value(row["last_day"]) + timedelta(days=1)
    while day < today:
        prior = session_for(exchange, day)
        if prior is None or prior:
            return mark_unpriced(row, "intervening_session_missing")
        day += timedelta(days=1)
    if row["status"] == "pending":
        # Lock the contract used for the signal ATR; no silent substitution.
        bar = by_contract.get(row["signal_contract"])
        if not bar or bar["symbol"] != symbol:
            return mark_unpriced(row, "next_open_unavailable")
        if symbol not in INDEX_SYMBOLS and date_value(bar["expiry"]) == today:
            return mark_unpriced(row, "stock_expiry_entry_excluded")
        row.update(status="open", entry_day=bar["day"], entry_contract=bar["instrument_key"],
                   entry_expiry=bar["expiry"], lot=bar["lot"], entry=bar["open"])
    else:
        bar = by_contract.get(row["entry_contract"])
        if (not bar or bar["lot"] != row["lot"] or bar["expiry"] != row["entry_expiry"]
                or bar["symbol"] != row["symbol"] or bar["exchange"] != exchange):
            return mark_unpriced(row, "held_contract_unavailable")
    # Holding stock futures into physical expiry without observed exit evidence
    # is not a priced close. A prior-session close rule below avoids that case.
    if symbol not in INDEX_SYMBOLS and today == date_value(bar["expiry"]):
        return mark_unpriced(row, "physical_expiry_exit_not_verified")
    row["last_day"] = today.isoformat()
    row["days"] = str(int(row["days"]) + 1)
    entry, risk = positive(row["entry"]), positive(row["stop_distance"])
    long = row["direction"] == "long"
    stop = entry - risk if long else entry + risk
    target = (entry + risk * positive(row["target_r"]) * (1 if long else -1)
              if row["target_r"] else None)
    if stop <= 0 or (target is not None and target <= 0):
        return mark_unpriced(row, "invalid_stop_or_target")
    o, h, lo = (positive(bar[k]) for k in ("open", "high", "low"))
    # Gap at the open takes precedence. Within a daily bar, stop first if both
    # touched: deliberately conservative, never assume intraday order.
    if (long and o <= stop) or (not long and o >= stop):
        return close_trade(row, bar, o, "gap_stop")
    if target is not None and ((long and o >= target) or (not long and o <= target)):
        return close_trade(row, bar, target, "gap_target")
    if (long and lo <= stop) or (not long and h >= stop):
        return close_trade(row, bar, stop, "stop")
    if target is not None and ((long and h >= target) or (not long and lo <= target)):
        return close_trade(row, bar, target, "target")
    expiry = date_value(bar["expiry"])
    if today == expiry:
        return close_trade(row, bar, positive(bar["close"]), "expiry_close_no_roll")
    if symbol not in INDEX_SYMBOLS and 0 < (expiry - today).days <= 7:
        intervening = []
        cursor = today + timedelta(days=1)
        while cursor < expiry:
            intervening.append(session_for(exchange, cursor))
            cursor += timedelta(days=1)
        if session_for(exchange, expiry) and all(x is not None and not x for x in intervening):
            return close_trade(row, bar, positive(bar["close"]), "pre_expiry_close_no_roll")
    if int(row["days"]) >= int(row["hold"]):
        return close_trade(row, bar, positive(bar["close"]), "time_close")
    return row


def run(api, data_dir, output_dir, now, session_for=None):
    """Purely additive archive run, with output files staged away from live state."""
    now = now.astimezone(TZ)
    today = now.date()
    if now.weekday() >= 5 or now.time() < time(20, 30):
        raise ValueError("outside post-close capture window")
    if session_for is None:
        @lru_cache(maxsize=256)
        def session_for(exchange, day):
            return holidays.calendar_sessions(exchange, datetime.combine(day, time(12), TZ))
    sessions = {exchange: session_for(exchange, today) for exchange in ("NSE", "BSE")}
    previous = unique_rows(read_rows(data_dir / DAILY, DAILY_FIELDS),
                           lambda r: (r["day"], r["instrument_key"]))
    ledger = unique_rows(read_rows(data_dir / SHADOW, SHADOW_FIELDS), lambda r: r["id"])
    deadline = monotonic() + 300
    sources, source_health = strong_signals(data_dir, today)
    records, health, listed = universe(api, today, sessions, sources, ledger)
    health.update(source_health)
    captured, jobs = [], []
    observations = api.many(lambda r: collect_contract(api, r, today, deadline), records)
    for record, (row, outcome) in zip(records, observations):
        health[outcome] += 1
        if row:
            if not row["oi"]:
                health["oi_unavailable"] += 1
            if row["spot_close"] is None:
                health["spot_unavailable"] += 1
            jobs.append((record, row))
            captured.append(string_row(row, DAILY_FIELDS))
    # All actual contract captures take priority over indicator warmups.
    histories = api.many(lambda job: candidate_history(api, *job, today, deadline), jobs)
    atr_by_symbol = {}
    for (_, row), (warm, outcome) in zip(jobs, histories):
        health[outcome] += 1
        if warm:
            atr = atr14(warm, len(warm) - 1)
            if atr is not None and atr > 0:
                atr_by_symbol[row["symbol"]] = atr

    near = {r["symbol"]: r for r in captured if r["role"] == "near"}
    by_contract = {r["instrument_key"]: r for r in captured}
    # Preserve the first recorded observation across reruns, rather than silently
    # replacing accepted records with a revised provider candle.
    for row in captured:
        key = row["day"], row["instrument_key"]
        if key in previous and previous[key] != row:
            raise ValueError("conflicting observed contract snapshot")
        previous.setdefault(key, row)
    source, source_health = source_rows(sources, listed, by_contract, atr_by_symbol)
    health.update(source_health)
    for row in ledger.values():
        if (row["family"], row["variant"], row["direction"]) != (FAMILY, VARIANT, "long"):
            if row["status"] in ("pending", "open"):
                mark_unpriced(row, "superseded_non_strong_candidate")
            continue
        advance(row, today, near, by_contract, session_for)
    for row in source:
        ledger.setdefault(row["id"], row)
    output_dir.mkdir(parents=True, exist_ok=True)
    write_rows(output_dir / DAILY, DAILY_FIELDS, (previous[k] for k in sorted(previous)))
    write_rows(output_dir / SHADOW, SHADOW_FIELDS, (ledger[k] for k in sorted(ledger)))
    status = dict(day=today.isoformat(), expected_contracts=len(records),
                  captured_contracts=len(captured),
                  exchange_sessions={k: "unknown" if v is None else "open" if v else "closed"
                                     for k, v in sessions.items()},
                  diagnostics=dict(health),
                  new_signal_rows=dict(Counter(x["family"] for x in ledger.values()
                                               if x["signal_day"] == today.isoformat())),
                  ledger_status=dict(Counter(x["status"] for x in ledger.values())),
                  priced_net_closes=sum(x["status"] == "closed" and bool(x["net"]) for x in ledger.values()))
    (output_dir / STATUS).write_text(json.dumps(status, sort_keys=True, indent=2) + "\n")
    return status


def main():
    parser = argparse.ArgumentParser(description="Paper futures contract shadow capture")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--private-storage-confirmed", action="store_true",
                        help="confirm output is only accessible for owner-private research")
    args = parser.parse_args()
    if not args.private_storage_confirmed:
        print("Futures shadow capture disabled: private storage required.")
        return 1
    try:
        now = datetime.now(TZ)
        # Persisted status prevents duplicate API scans on runner hand-over.
        status_path = config.DATA_DIR / STATUS
        if status_path.exists() and json.loads(status_path.read_text()).get("day") == now.date().isoformat():
            return 0
        api = Upstox()
        api.min_gap = .16  # under Upstox 500/minute data limit, no effect on live client
        run(api, config.DATA_DIR, args.output_dir, now)
        print("Futures shadow snapshot prepared (paper only).")
        return 0
    except Exception:
        # Never expose arbitrary provider exceptions, URLs or credentials.
        print("Futures shadow capture unavailable; existing records preserved.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
