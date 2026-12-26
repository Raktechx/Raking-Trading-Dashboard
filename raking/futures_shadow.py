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
from run_futures_research import Bar, atr14, signals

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
# Frozen parameter variants, not fitted to prior results. Each is one lot.
# Live breakout source stop is already in futures points; swing risk is
# translated from its equity percentage into the observed futures close.
BREAKOUT_VARIANTS = (("base_3d", 1.0, None, 3), ("tight_5d", .75, 2.0, 5),
                     ("wide_10d", 1.25, 3.0, 10))
SWING_VARIANTS = (("base_10d", 1.0, None, 10), ("tight_3d", .5, 1.0, 3),
                  ("wide_5d", 1.25, 2.0, 5))
HOLDS = (3, 5, 10)  # Claude decision 8095214114, before any prospective results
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


def universe(api, today, sessions):
    """Near listed contract per symbol; next listed leg on expiry day only."""
    found, errors = [], Counter()

    def select(symbol, records):
        rows = [r for r in records if date_value(r["expiry_date"]) >= today]
        rows.sort(key=lambda r: date_value(r["expiry_date"]))
        if not rows:
            raise ValueError("contract missing")
        expiry = date_value(rows[0]["expiry_date"])
        same_expiry = [r for r in rows if date_value(r["expiry_date"]) == expiry]
        if len({r["instrument_key"] for r in same_expiry}) != 1:
            raise ValueError("ambiguous near contract")
        near = contract_record(symbol, rows[0], today, "near")
        if symbol in config.INDICES:
            near["underlying_key"] = config.INDICES[symbol]["spot_key"]
        found.append(near)
        if expiry == today:
            later = [r for r in rows if date_value(r["expiry_date"]) > today]
            if later:
                next_expiry = date_value(later[0]["expiry_date"])
                if len({r["instrument_key"] for r in later
                        if date_value(r["expiry_date"]) == next_expiry}) != 1:
                    raise ValueError("ambiguous next contract")
                nxt = contract_record(symbol, later[0], today, "next_on_expiry")
                nxt["underlying_key"] = near["underlying_key"]
                found.append(nxt)
            else:
                errors["next_contract_missing"] += 1

    for symbol in INDEX_SYMBOLS:
        exchange = "BSE" if symbol == "SENSEX" else "NSE"
        if not sessions[exchange]:
            continue
        try:
            select(symbol, api.futures(symbol).to_dict("records"))
        except Exception:
            # No provider payload, response, token or arbitrary exception printed.
            errors["index_contract_missing"] += 1
    if sessions["NSE"]:
        try:
            master = api.master("NSE")
            stocks = master[(master["instrument_type"] == "FUT")
                            & (master["segment"] == "NSE_FO")
                            & (master["underlying_type"] == "EQUITY")]
            for symbol, group in stocks.groupby("underlying_symbol"):
                if not any(date_value(x) >= today for x in group["expiry_date"]):
                    continue
                try:
                    select(str(symbol), group.to_dict("records"))
                except Exception:
                    errors["stock_contract_missing"] += 1
        except Exception:
            errors["stock_universe_unavailable"] += 1
    return sorted(found, key=lambda r: r["symbol"] in INDEX_SYMBOLS), errors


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
    if target is not None and atr is not None and bar["exchange"] == "NSE":
        price, lot = positive(bar["close"]), positive(bar["lot"])
        # Frozen signal-close estimate, not realized cost. Compare the
        # planned target with/without the filter without excluding a row.
        projected = price + stop * target * (1 if direction == "long" else -1)
        if projected > 0:
            buy, sell = (price, projected) if direction == "long" else (projected, price)
            fee = fut_charges_detail(buy * (1 + SLIPPAGE), sell * (1 - SLIPPAGE),
                                     lot, date_value(day))["total"]
            friction = fee + (buy + sell) * lot * SLIPPAGE
            ratio = stop * target * lot / friction
            row.update(expected_cost=friction, target_cost_ratio=ratio, cost_filter_pass=ratio >= 5)
    return string_row(row, SHADOW_FIELDS)


def candidate_rows(bar, warm):
    if bar["symbol"] in INDEX_SYMBOLS or len(warm) < 51:
        return []
    i = len(warm) - 1
    atr = atr14(warm, i)
    if atr is None or atr <= 0:
        return []
    return [shadow_row(bar, family, f"atr2_hold{hold}", direction,
                       "daily_close", 2 * atr, None, hold, atr)
            for family, direction in signals(warm, i).items() for hold in HOLDS]


def source_rows(data_dir, today, near, atr_by_symbol=None):
    """Read only allowed current-day, qualified source signals, no delivery calls."""
    day = today.isoformat()
    atr_by_symbol = atr_by_symbol or {}
    result, diagnostics = [], Counter()
    try:
        state = json.loads((data_dir / "live_state.json").read_text())
        observed = datetime.fromisoformat(state["updated"])
        if observed.date() != today:
            diagnostics["breakout_scan_source_not_current"] += 1
    except (OSError, KeyError, TypeError, ValueError):
        diagnostics["breakout_scan_source_unavailable"] += 1
    try:
        options = json.loads((data_dir / "signals.json").read_text())
        if not isinstance(options, dict):
            raise ValueError("bad signals")
        for row in options.values():
            try:
                symbol = row["index"]
                if (row.get("day") != day or row.get("setup") != "Breakout"
                        or row.get("group") not in ("INDEX", "STOCK")
                        or row.get("blocked", False) is not False):
                    continue
                if (row["group"] == "INDEX") != (symbol in INDEX_SYMBOLS):
                    continue
                # Lead decision: index prices for reference, no futures positions.
                if symbol in INDEX_SYMBOLS:
                    diagnostics["index_source_reference_only"] += 1
                    continue
                bar = near.get(symbol)
                if not bar or row.get("future") != bar["contract"]:
                    diagnostics["breakout_contract_unavailable"] += 1
                    continue
                atr = atr_by_symbol.get(symbol)
                if atr is None or atr <= 0:
                    diagnostics["breakout_atr_unavailable"] += 1
                    continue
                side = {"CE": "long", "PE": "short"}[row["side"]]
                risk = positive(row["risk_pts"])
                entry, target_price = positive(row["entry"]), positive(row["tp"])
                ratio = (target_price - entry) * (1 if side == "long" else -1) / risk
                if ratio <= 0:
                    raise ValueError("invalid target")
                clock = time.fromisoformat(row["signal_time"])
                if not time(9, 15) <= clock <= time(15, 30):
                    raise ValueError("invalid signal time")
                source = day + "|" + symbol + "|" + clock.isoformat(timespec="minutes")
                for variant, factor, target, hold in BREAKOUT_VARIANTS:
                    result.append(shadow_row(bar, "live_stock_breakout", variant, side, source,
                                             min(risk * factor, 2 * atr),
                                             ratio if target is None else target, hold, atr))
            except (KeyError, TypeError, ValueError, OverflowError):
                diagnostics["invalid_breakout_signal"] += 1
    except (OSError, ValueError, TypeError):
        diagnostics["breakout_source_unavailable"] += 1
    try:
        swing = json.loads((data_dir / "pullback_signals.json").read_text())
        if swing.get("last_bar") != day:
            diagnostics["swing_source_not_current"] += 1
            return result, diagnostics
        for row in swing["pending"] + swing["open"] + swing["closed"]:
            try:
                symbol = row["sym"]
                if row.get("signal") != day or symbol in config.INDICES or float(row["rsi2"]) >= 2:
                    continue
                if not 0 <= float(row["rsi2"]) < 2:
                    raise ValueError("invalid RSI")
                bar = near.get(symbol)
                if not bar:
                    diagnostics["swing_contract_unavailable"] += 1
                    continue
                atr = atr_by_symbol.get(symbol)
                if atr is None or atr <= 0:
                    diagnostics["swing_atr_unavailable"] += 1
                    continue
                limit = positive(row["limit"])
                risk = limit - positive(row["sl"])
                ratio = (positive(row["tp"]) - limit) / risk
                if risk <= 0 or ratio <= 0:
                    raise ValueError("invalid swing risk")
                for variant, factor, target, hold in SWING_VARIANTS:
                    result.append(shadow_row(bar, "live_swing_rsi2", variant, "long",
                                             day + "|" + symbol,
                                             min(float(bar["close"]) * risk / limit * factor, 2 * atr),
                                             ratio if target is None else target, hold, atr))
            except (KeyError, TypeError, ValueError, OverflowError, ZeroDivisionError):
                diagnostics["invalid_swing_signal"] += 1
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        diagnostics["swing_source_unavailable"] += 1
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
        bar = near.get(symbol)
        if not bar:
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
    records, health = universe(api, today, sessions)
    captured, candidates, jobs = [], [], []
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
        candidates.extend(candidate_rows(string_row(row, DAILY_FIELDS), warm))
    near = {r["symbol"]: r for r in captured if r["role"] == "near"}
    by_contract = {r["instrument_key"]: r for r in captured}
    # Preserve the first recorded observation across reruns, rather than silently
    # replacing accepted records with a revised provider candle.
    for row in captured:
        key = row["day"], row["instrument_key"]
        if key in previous and previous[key] != row:
            raise ValueError("conflicting observed contract snapshot")
        previous.setdefault(key, row)
    source, source_health = source_rows(data_dir, today, near, atr_by_symbol)
    health.update(source_health)
    for row in ledger.values():
        advance(row, today, near, by_contract, session_for)
    for row in candidates + source:
        if row["id"] in ledger:
            continue
        # Do not let overlapping daily candidates masquerade as independent
        # positions: one open/pending per symbol, family and variant.
        if row["source_id"] == "daily_close" and any(
            x["symbol"] == row["symbol"] and x["family"] == row["family"]
            and x["variant"] == row["variant"] and x["status"] in ("open", "pending")
            for x in ledger.values()
        ):
            continue
        ledger[row["id"]] = row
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
