"""Read-only Upstox adapter for the #176 private backtest downloader.

No writes or trade/order endpoints. The caller must gate all use on validated
private storage. Data are provider OHLC(V/OI), not observed executable quotes.
Catalog membership, lot adjustments and corporate-action adjustments are not
independently verified historically.

Provider limits (documentation checked December 2026):
* https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/
  minutes from January 2022, at most one month for 5m; daily from 2000.
* https://upstox.com/developer/api-documentation/get-expiries/
  discovery at most six months of expired instruments; MCX not supported.
* https://upstox.com/developer/api-documentation/get-expired-historical-candle-data/
  expired candle keys must come from the corresponding contract API.
* https://upstox.com/developer/api-documentation/instruments/
  current BOD master excludes delisted equities and expired contracts.
"""
from __future__ import annotations

from collections import OrderedDict
import csv
import gzip
import hashlib
import io
import json
import math
import re
import time
from datetime import date, datetime, time as clock_time, timedelta
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests

IST = ZoneInfo("Asia/Kolkata")
API_BASE = "https://api.upstox.com"
MASTER_BASE = "https://assets.upstox.com/market-quote/instruments/exchange"
MINUTE_FLOOR = date(2022, 1, 1)
REQUEST_FLOOR = date(2019, 1, 1)
INDEX_KEYS = {
    "NIFTY": "NSE_INDEX|Nifty 50",
    "BANKNIFTY": "NSE_INDEX|Nifty Bank",
    "SENSEX": "BSE_INDEX|SENSEX",
}
COMMODITIES = (
    "GOLD", "GOLDM", "SILVER", "SILVERM", "SILVERMIC",
    "NATURALGAS", "NATGASMINI", "NATGASLITE",
    "CRUDEOIL", "CRUDEOILM",  # owner-approved private research data only
)
SEGMENTS = (
    "stocks_daily", "index_spot", "index_options", "stock_options",
    "futures", "commodities", "stocks_5minute",
)
SYMBOL_RE = re.compile(r"[A-Z0-9][A-Z0-9&_.\-]{0,63}\Z")
EQ_KEY_RE = re.compile(r"NSE_EQ\|INE[A-Z0-9]{9}\Z")
DERIV_KEY_RE = re.compile(r"(?:NSE|BSE|MCX)_FO\|[A-Za-z0-9_-]{1,80}\Z")
EXPIRED_KEY_RE = re.compile(r"(?:NSE|BSE)_FO\|[A-Za-z0-9_-]{1,80}\|\d{2}-\d{2}-\d{4}\Z")
CONTRACT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 &_.\-/]{0,119}\Z")
ROW_FIELDS = ("timestamp", "open", "high", "low", "close", "volume", "oi")
DAY = timedelta(days=1)
MAX_MASTER_BYTES = 160 * 1024 * 1024
MAX_RESPONSE_BYTES = 32 * 1024 * 1024
# Bound optional in-run expiry catalog reuse. Private resumable plans remain
# the durable discovery record; errors are never cached as successful catalogs.
MAX_CONTRACT_CATALOGS = 8


class ProviderError(RuntimeError):
    """Sanitized failure: never includes provider body, URL or credentials."""

    def __init__(self, code: str, *, retryable: bool = False, fatal: bool = True):
        self.code = code
        self.retryable = retryable
        self.fatal = fatal
        super().__init__(code)


def as_date(value) -> date:
    if type(value) is date:
        return value
    if not isinstance(value, str):
        raise ProviderError("invalid_date")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ProviderError("invalid_date") from None


def _expiry(value) -> date:
    if type(value) in (float, int) and math.isfinite(value):
        try:
            return datetime.fromtimestamp(value / 1000, IST).date()
        except (ValueError, OverflowError, OSError):
            raise ProviderError("invalid_contract_metadata", fatal=False) from None
    try:
        return as_date(value)
    except ProviderError:
        raise ProviderError("invalid_contract_metadata", fatal=False) from None


def _num(value, *, positive=False, integral=False):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ProviderError("invalid_numeric_value", fatal=False)
    if value < 0 or (positive and value <= 0) or (integral and int(value) != value):
        raise ProviderError("invalid_numeric_value", fatal=False)
    return int(value) if integral else float(value)


def _symbol(value) -> str:
    if not isinstance(value, str) or not SYMBOL_RE.fullmatch(value):
        raise ProviderError("invalid_contract_metadata", fatal=False)
    return value


def _windows(start: date, end: date, interval: str):
    # V3 documents a decade per daily request; requested scope is <8 years.
    # Expired daily calls try full scope; an explicit range rejection falls
    # back to annual requests, never to an invented listing-date heuristic.
    if interval == "day":
        if start <= end:
            yield start, end
        return
    while start <= end:
        last = min(end, start + timedelta(days=27))
        yield start, last
        start = last + DAY


def _make_task(segment, instrument, start, end, interval, *, status="ready",
               reason=None, source="upstox_v3", **extra):
    task = {
        "segment": segment, "symbol": instrument["symbol"],
        "key": instrument.get("key"), "contract": instrument.get("contract"),
        "expiry": instrument.get("expiry"), "lot_size": instrument.get("lot_size"),
        "strike": instrument.get("strike"), "option_type": instrument.get("option_type"),
        "tick_size": instrument.get("tick_size"), "tick_size_unit": "provider_raw_unverified", "interval": interval,
        "start": start.isoformat(), "end": end.isoformat(),
        "status": status, "reason": reason, "source": source,
        "universe_basis": instrument["universe_basis"],
        "adjustment_status": "provider_adjustment_unverified",
        "bid_ask_available": False,
    }
    task.update(extra)
    # Stable across reruns; identity includes date window, contract key, reason.
    identity = {k: task[k] for k in (
        "segment", "symbol", "key", "contract", "expiry", "interval",
        "start", "end", "status", "reason", "source",
    )}
    task["id"] = hashlib.sha256(json.dumps(
        identity, sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()
    return task


class Provider:
    """Bounded, serial GET-only API client; no ambient credentials or redirects."""

    def __init__(self, token: str, archive_path=Path("data/swingbars_research.csv.gz"),
                 *, index_archive_path=Path("data/idxbars_research.csv.gz"), today=None,
                 sleep=time.sleep, monotonic=time.monotonic, session=None,
                 fast_capture=False):
        if not isinstance(token, str) or not token.strip():
            raise ProviderError("upstox_key_missing")
        self._token = token
        self._session = session or requests.Session()
        self._session.trust_env = False
        self._sleep = sleep
        self._clock = monotonic
        self._next_request = 0.0
        self._fast_capture = fast_capture
        self._request_spacing = 1.05 if fast_capture else 1.2
        self._request_attempts = 0
        self._rate_limited = False
        self.today = as_date(today) if today is not None else datetime.now(IST).date()
        self.archive_path = Path(archive_path)
        self.index_archive_path = Path(index_archive_path)
        self._masters = {}
        self._listed_indexes = {}
        self._contract_catalogs = OrderedDict()
        self._equity_coverage = None
        self._index_coverage = None
        self._expiries = {}
        self._universes = {}

    def _get(self, path, *, params=None, master_exchange=None):
        if master_exchange is not None:
            if master_exchange not in ("NSE", "BSE", "MCX"):
                raise ProviderError("invalid_exchange")
            url = f"{MASTER_BASE}/{master_exchange}.json.gz"
            headers = {"Accept": "application/octet-stream"}
        else:
            if not path.startswith(("/v3/historical-candle/", "/v2/expired-instruments/")):
                raise ProviderError("invalid_provider_endpoint")
            url = API_BASE + path
            headers = {"Accept": "application/json", "Authorization": f"Bearer {self._token}"}
        # Documented limit 2000 / 30 minutes: stay below it with 1.2s spacing.
        # No parallel workers, redirects, request-body logging, or token error dumps.
        for attempt in range(4):
            # Candidate counts discovery, masters, candles and retries alike.
            # 1.05 s spacing bounds a continuous writer to ~1715/30 min;
            # 1700 attempts/run adds a second bound (not an account-wide quota).
            if self._fast_capture and (self._rate_limited or self._request_attempts >= 1700):
                raise ProviderError("upstox_rate_limited", retryable=True)
            wait = self._next_request - self._clock()
            if wait > 0:
                self._sleep(wait)
            self._next_request = self._clock() + self._request_spacing
            self._request_attempts += 1
            try:
                with self._session.get(
                    url, params=params, headers=headers, timeout=(10, 45),
                    allow_redirects=False, stream=True,
                ) as response:
                    status = response.status_code
                    if status == 200:
                        chunks = bytearray()
                        for chunk in response.iter_content(64 * 1024):
                            chunks.extend(chunk)
                            if len(chunks) > MAX_RESPONSE_BYTES:
                                raise ProviderError("provider_response_too_large")
                        data = bytes(chunks)
                        if master_exchange is not None:
                            try:
                                # Explicit decompression ceiling, including expansion bombs.
                                if data.startswith(b"\x1f\x8b"):
                                    with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
                                        data = stream.read(MAX_MASTER_BYTES + 1)
                                if len(data) > MAX_MASTER_BYTES:
                                    raise ProviderError("master_response_too_large")
                            except (OSError, EOFError, ValueError):
                                raise ProviderError("invalid_master_response", retryable=True) from None
                        try:
                            return json.loads(data)
                        except (UnicodeError, ValueError):
                            raise ProviderError("invalid_provider_json", retryable=True) from None
                    if status in (401, 403, 400, 422):
                        # Match only documented fixed error markers; never expose provider text.
                        prefix = bytearray()
                        for chunk in response.iter_content(1024):
                            prefix.extend(chunk)
                            if len(prefix) >= 4096:
                                break
                        if b"UDAPI1149" in prefix:
                            raise ProviderError("upstox_plus_required")
                        if status in (401, 403):
                            raise ProviderError("upstox_authentication_or_scope_failed")
                        if b"UDAPI1148" in prefix:
                            raise ProviderError("provider_date_range_rejected", fatal=False)
                        if b"UDAPI100011" in prefix:
                            raise ProviderError("instrument_unavailable", fatal=False)
                        raise ProviderError("upstox_bad_request")
                    if status == 429 and self._fast_capture:
                        # Stop immediately: later run must wait for the limit window/
                        # Retry-After and resume with the normal profile. No retry here.
                        self._rate_limited = True
                        self._request_spacing = 1.2
                        raise ProviderError("upstox_rate_limited", retryable=True)
                    if status == 429 or status == 408 or 500 <= status <= 599:
                        code = "upstox_rate_limited" if status == 429 else "upstox_temporarily_unavailable"
                        try:
                            delay = float(response.headers.get("Retry-After", 0))
                            if not math.isfinite(delay):
                                delay = 0
                        except (ValueError, TypeError):
                            delay = 0
                        # Don't ignore a longer provider cooldown by retrying early.
                        if delay > 60:
                            raise ProviderError(code, retryable=True)
                        if attempt < 3:
                            self._sleep(max(delay, 2 ** (attempt + 1)))
                            continue
                        raise ProviderError(code, retryable=True)
                    raise ProviderError("unexpected_provider_http_status")
            except requests.RequestException:
                if attempt < 3:
                    self._sleep(2 ** (attempt + 1))
                    continue
                raise ProviderError("upstox_network_error", retryable=True) from None
        raise ProviderError("upstox_temporarily_unavailable", retryable=True)

    def _api_data(self, path, params=None):
        payload = self._get(path, params=params)
        if not isinstance(payload, dict) or payload.get("status") != "success" or "data" not in payload:
            raise ProviderError("invalid_provider_response", retryable=True)
        return payload["data"]

    def _master(self, ex):
        if ex not in self._masters:
            rows = self._get("", master_exchange=ex)
            if not isinstance(rows, list) or not rows or any(not isinstance(r, dict) for r in rows):
                raise ProviderError("invalid_master_response", retryable=True)
            self._masters[ex] = rows
        return self._masters[ex]

    def _archive_coverage(self, *, index=False):
        attr = "_index_coverage" if index else "_equity_coverage"
        cached = getattr(self, attr)
        if cached is not None:
            return cached
        path = self.index_archive_path if index else self.archive_path
        field, date_field = ("name", "ts") if index else ("sym", "date")
        coverage = {}
        try:
            with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
                reader = csv.DictReader(stream)
                if not reader.fieldnames or not {field, date_field}.issubset(reader.fieldnames):
                    raise ValueError("schema")
                for row in reader:
                    symbol = _symbol(row[field])
                    day = as_date(row[date_field][:10])
                    old = coverage.get(symbol)
                    coverage[symbol] = (min(old[0], day), max(old[1], day)) if old else (day, day)
        except (OSError, EOFError, ValueError, KeyError, TypeError, ProviderError):
            raise ProviderError("existing_archive_unavailable_or_invalid") from None
        if not coverage:
            raise ProviderError("existing_archive_empty")
        setattr(self, attr, coverage)
        return coverage

    def _equities(self):
        rows = self._master("NSE")
        equities = {}
        fo_symbols = set()
        for row in rows:
            if row.get("segment") == "NSE_FO" and row.get("instrument_type") == "FUT" and row.get("underlying_type") == "EQUITY":
                try:
                    fo_symbols.add(_symbol(row.get("underlying_symbol")))
                except ProviderError:
                    raise ProviderError("invalid_fo_universe", retryable=True) from None
            if row.get("segment") == "NSE_EQ" and row.get("instrument_type") == "EQ":
                key = row.get("instrument_key")
                if not isinstance(key, str) or not EQ_KEY_RE.fullmatch(key):
                    continue
                symbol = _symbol(row.get("trading_symbol"))
                name = str(row.get("name", "")).upper()
                if "ETF" in name or "ETF" in symbol or "BEES" in symbol:
                    continue
                if symbol in equities and equities[symbol] != key:
                    raise ProviderError("ambiguous_equity_identity")
                equities[symbol] = key
        if not equities or not fo_symbols:
            raise ProviderError("current_fo_or_equity_universe_empty", retryable=True)
        return equities, fo_symbols

    @staticmethod
    def _identity(symbol, key, basis, kind, coverage=None):
        return {
            "symbol": symbol, "key": key, "universe_basis": basis, "kind": kind,
            "coverage_first": coverage[0].isoformat() if coverage else None,
            "coverage_last": coverage[1].isoformat() if coverage else None,
        }

    def universe(self, segment):
        """Current catalog/archived symbols; historical membership is UNKNOWN."""
        if segment not in SEGMENTS:
            raise ProviderError("unsupported_segment")
        if segment in self._universes:
            return [dict(r) for r in self._universes[segment]]
        indexes = [self._identity(s, k, "explicit_index_set", "index")
                   for s, k in INDEX_KEYS.items()]
        if segment == "commodities":
            result = [self._identity(s, None, "permitted_major_mcx_set", "commodity")
                      for s in COMMODITIES]
        elif segment in ("index_spot", "index_options"):
            result = indexes
            if segment == "index_spot":
                coverage = self._archive_coverage(index=True)
                daily = self._archive_coverage()
                for row in result:
                    dates = coverage.get(row["symbol"])
                    daily_dates = daily.get("NIFTY50") if row["symbol"] == "NIFTY" else None
                    row.update(coverage_first=dates[0].isoformat() if dates else None,
                               coverage_last=dates[1].isoformat() if dates else None,
                               daily_coverage_first=daily_dates[0].isoformat() if daily_dates else None,
                               daily_coverage_last=daily_dates[1].isoformat() if daily_dates else None)
        else:
            equities, fo = self._equities()
            archived = self._archive_coverage() if segment in ("stocks_daily", "stocks_5minute") else {}
            symbols = fo | (set(archived) - {"NIFTY50", "NIFTY", "BANKNIFTY", "SENSEX"})
            result = [
                self._identity(
                    symbol, equities.get(symbol),
                    "current_fo_and_archive" if symbol in fo and symbol in archived else
                    "current_fo" if symbol in fo else "existing_archive",
                    "equity", archived.get(symbol) if segment == "stocks_daily" else None,
                ) for symbol in sorted(symbols, key=(lambda sym: (sym not in fo, sym))
                                       if segment == "stocks_5minute" else None)
            ]
            if segment == "futures":
                result = indexes + result
        self._universes[segment] = result
        return [dict(r) for r in result]

    @staticmethod
    def _outside_existing(start, end, instrument):
        first = instrument.get("coverage_first")
        last = instrument.get("coverage_last")
        if first is None or last is None:
            return [(start, end)]
        first, last = as_date(first), as_date(last)
        if first > last:
            raise ProviderError("invalid_archive_coverage")
        return [(a, b) for a, b in (
            (start, min(end, first - DAY)), (max(start, last + DAY), end)
        ) if a <= b]

    def _spot_tasks(self, segment, instrument, start, end, interval):
        first, last = instrument.get("coverage_first"), instrument.get("coverage_last")
        if first is not None and last is not None:
            a, b = max(start, as_date(first)), min(end, as_date(last))
            if a <= b:
                # Existing archive is not duplicated, but observed date bounds
                # are not evidence of complete trading-session coverage.
                yield _make_task(segment, instrument, a, b, interval, status="existing",
                                 reason="archive_observed_bounds_not_complete_coverage",
                                 source="existing_repo_archive", coverage_scope="candle_dates")
        if instrument.get("key") is None:
            for a, b in self._outside_existing(start, end, instrument):
                yield _make_task(segment, instrument, a, b, interval, status="unavailable",
                                 reason="symbol_not_in_current_equity_master")
            return
        # 5-minute availability floor, not a zero-volume or holiday assumption.
        if interval == "5minute" and start < MINUTE_FLOOR:
            yield _make_task(segment, instrument, start, min(end, MINUTE_FLOOR - DAY),
                             interval, status="unavailable", reason="provider_minutes_start_2022")
            start = MINUTE_FLOOR
        if start > end:
            return
        for a, b in self._outside_existing(start, end, instrument):
            for s, e in _windows(a, b, interval):
                yield _make_task(segment, instrument, s, e, interval)

    def _get_expiries(self, key):
        if key not in self._expiries:
            data = self._api_data("/v2/expired-instruments/expiries", {"instrument_key": key})
            if not isinstance(data, list):
                raise ProviderError("invalid_expiries_response", retryable=True)
            try:
                expiries = sorted({as_date(d) for d in data})
            except ProviderError:
                raise ProviderError("invalid_expiries_response", retryable=True) from None
            self._expiries[key] = [d for d in expiries if d <= self.today]
        return self._expiries[key]

    @staticmethod
    def _contract(row, identity, *, expired, expected, expiry=None):
        if not isinstance(row, dict):
            raise ProviderError("invalid_contract_metadata", fatal=False)
        kind = row.get("instrument_type")
        exchange = ("MCX" if identity["kind"] == "commodity" else
                    "BSE" if identity["symbol"] == "SENSEX" else "NSE")
        if kind not in expected or row.get("segment") != exchange + "_FO":
            raise ProviderError("contract_type_or_exchange_mismatch", fatal=False)
        edate = _expiry(row.get("expiry"))
        if expiry is not None and expiry != edate:
            raise ProviderError("contract_expiry_mismatch", fatal=False)
        name = row.get("trading_symbol")
        key = row.get("instrument_key")
        key_pattern = EXPIRED_KEY_RE if expired else DERIV_KEY_RE
        if (not isinstance(key, str) or not key_pattern.fullmatch(key)
                or not key.startswith(exchange + "_FO|")
                or not isinstance(name, str) or not CONTRACT_RE.fullmatch(name)):
            raise ProviderError("invalid_contract_metadata", fatal=False)
        if expired and key.rsplit("|", 1)[1] != edate.strftime("%d-%m-%Y"):
            raise ProviderError("contract_key_expiry_mismatch", fatal=False)
        if identity["kind"] != "commodity" and row.get("underlying_key") != identity["key"]:
            raise ProviderError("contract_underlying_mismatch", fatal=False)
        lot = _num(row.get("lot_size"), positive=True, integral=True)
        strike = _num(row.get("strike_price"), positive=True) if kind in ("CE", "PE") else None
        tick = _num(row["tick_size"], positive=True) if row.get("tick_size") is not None else None
        return dict(identity, key=key, contract=name, expiry=edate.isoformat(),
                    lot_size=lot, strike=strike, tick_size=tick,
                    option_type=kind if kind in ("CE", "PE") else None)

    def _listed_contracts(self, identity, expected):
        exchange = ("MCX" if identity["kind"] == "commodity" else
                    "BSE" if identity["symbol"] == "SENSEX" else "NSE")
        # Build once per exchange: later symbols avoid repeatedly scanning the
        # potentially large BOD master. Only references, not copied catalogs.
        if exchange not in self._listed_indexes:
            catalog = {}
            for row in self._master(exchange):
                kind = row.get("instrument_type")
                if row.get("segment") != exchange + "_FO" or kind not in ("FUT", "CE", "PE"):
                    continue
                if exchange == "MCX":
                    if kind != "FUT":
                        continue
                    # The contract name's exact product prefix distinguishes
                    # CRUDEOIL from CRUDEOILM (and unlike-product contracts).
                    # A mini could reference the base underlying in metadata;
                    # never assign it to the base product solely on that basis.
                    name = row.get("trading_symbol")
                    code = name.split()[0] if isinstance(name, str) and name.split() else None
                    if code not in COMMODITIES:
                        continue
                else:
                    code = row.get("underlying_key")
                    if not isinstance(code, str):
                        continue
                catalog.setdefault((code, kind), []).append(row)
            self._listed_indexes[exchange] = catalog
        code = identity["symbol"] if exchange == "MCX" else identity["key"]
        return [row for kind in expected
                for row in self._listed_indexes[exchange].get((code, kind), ())]

    def _expired_contract_catalog(self, endpoint, key, expiry):
        """Cache a bounded number of successful catalogs for the same run."""
        cache_key = (endpoint, key, expiry)
        if cache_key not in self._contract_catalogs:
            rows = self._api_data(f"/v2/expired-instruments/{endpoint}/contract", {
                "instrument_key": key, "expiry_date": expiry.isoformat(),
            })
            if not isinstance(rows, list):
                raise ProviderError("invalid_contract_response", retryable=True)
            self._contract_catalogs[cache_key] = rows
            if len(self._contract_catalogs) > MAX_CONTRACT_CATALOGS:
                self._contract_catalogs.popitem(last=False)
        self._contract_catalogs.move_to_end(cache_key)
        return self._contract_catalogs[cache_key]

    def _contract_windows(self, segment, identity, contract, start, end, *, expired,
                          interval, earliest_expiry=None):
        expiry = as_date(contract["expiry"])
        stop = min(end, expiry)
        # Listing date is not independently supplied; request the complete
        # allowed range of each discovered contract, without synthetic roll.
        begin = max(start, MINUTE_FLOOR if interval == "5minute" else REQUEST_FLOOR)
        source = "upstox_expired_v2" if expired else "upstox_listed_v3"
        if start < begin:
            gap_end = min(stop, begin - DAY)
            if gap_end >= start:
                yield _make_task(segment, contract, start, gap_end, interval, status="unavailable",
                                 reason="provider_minutes_start_2022",
                                 source=source, earliest_discovered_expiry=earliest_expiry,
                                 coverage_scope="candle_dates")
        if begin > stop:
            return
        for a, b in _windows(begin, stop, interval):
            yield _make_task(segment, contract, a, b, interval, source=source,
                             earliest_discovered_expiry=earliest_expiry,
                             coverage_scope="candle_dates", contract_listing_date_known=False,
                             lot_metadata_basis="provider_contract_metadata_unverified_historical")

    def _derivative_tasks(self, segment, identity, start, end):
        expected = ("CE", "PE") if segment in ("index_options", "stock_options") else ("FUT",)
        interval = "day"
        if identity.get("key") is None:
            yield _make_task(segment, identity, start, end, interval, status="unavailable",
                             reason="underlying_not_in_current_master", source="upstox_expired_v2",
                             coverage_scope="expiry_discovery")
            return
        try:
            expiries = self._get_expiries(identity["key"])
        except ProviderError as exc:
            if exc.fatal:
                raise
            yield _make_task(segment, identity, start, end, interval, status="unavailable",
                             reason=exc.code, source="upstox_expired_v2",
                             coverage_scope="expiry_discovery")
            expiries = []
        # Expiry-discovery ranges are NOT candle date ranges. Discover actual earliest;
        # a returned expiry may have historical candles before the discovery window.
        selected = [d for d in expiries if start <= d <= end]
        earliest = min(expiries).isoformat() if expiries else None
        undiscovered_end = min(end, min(expiries) - DAY) if expiries else end
        if start <= undiscovered_end:
            yield _make_task(segment, identity, start, undiscovered_end, interval,
                             status="unavailable", reason="expired_expiries_not_discovered",
                             source="upstox_expired_v2", coverage_scope="expiry_discovery",
                             earliest_discovered_expiry=earliest)
        endpoint = "option" if segment in ("index_options", "stock_options") else "future"
        for expiry in selected:
            try:
                rows = self._expired_contract_catalog(endpoint, identity["key"], expiry)
            except ProviderError as exc:
                if exc.fatal:
                    raise
                yield _make_task(segment, dict(identity, expiry=expiry.isoformat()), expiry, expiry,
                                 interval, status="unavailable", reason=exc.code,
                                 source="upstox_expired_v2", coverage_scope="expiry_discovery")
                continue
            if not isinstance(rows, list):
                raise ProviderError("invalid_contract_response", retryable=True)
            if not rows:
                yield _make_task(segment, dict(identity, expiry=expiry.isoformat()), expiry, expiry,
                                 interval, status="unavailable", reason="no_contracts_discovered",
                                 source="upstox_expired_v2", coverage_scope="expiry_discovery")
            yield from self._emit_contract_rows(
                segment, identity, rows, expected, start, end, interval,
                expired=True, expected_expiry=expiry, earliest_expiry=earliest,
            )
        # Preserve current contracts separately; never label listed data as expired history.
        rows = self._listed_contracts(identity, expected)
        yield from self._emit_contract_rows(segment, identity, rows, expected,
                                            start, end, interval, expired=False)

    def _emit_contract_rows(self, segment, identity, rows, expected, start, end, interval,
                            *, expired, expected_expiry=None, earliest_expiry=None):
        bad = 0
        contracts = {}
        for row in rows:
            try:
                contract = self._contract(row, identity, expired=expired,
                                          expected=expected, expiry=expected_expiry)
                if not expired and as_date(contract["expiry"]) < self.today:
                    raise ProviderError("listed_contract_already_expired", fatal=False)
            except ProviderError as exc:
                if exc.fatal:
                    raise
                bad += 1
                continue
            k = contract["key"]
            if k in contracts and contract != contracts[k]:
                raise ProviderError("conflicting_contract_metadata")
            contracts[k] = contract
        if bad:
            scope_day = expected_expiry or self.today
            yield _make_task(segment, dict(identity, expiry=expected_expiry.isoformat()
                                           if expected_expiry else None), scope_day, scope_day,
                             interval, status="unavailable", reason="contract_metadata_invalid",
                             source="upstox_expired_v2" if expired else "upstox_listed_v3",
                             coverage_scope="contract_discovery", rejected_contract_count=bad)
        for _, contract in sorted(contracts.items()):
            yield from self._contract_windows(segment, identity, contract, start, end,
                                              expired=expired, interval=interval,
                                              earliest_expiry=earliest_expiry)

    def _commodity_tasks(self, segment, identity, start, end):
        # Official endpoint explicitly excludes expired MCX availability. Do not
        # request invalid expired endpoint or imply continuous full history.
        yield _make_task(segment, identity, start, end, "day", status="unavailable",
                         reason="upstox_expired_mcx_not_supported", source="upstox_expired_v2",
                         coverage_scope="expiry_discovery")
        rows = self._listed_contracts(identity, ("FUT",))
        if not rows:
            yield _make_task(segment, identity, start, end, "day", status="unavailable",
                             reason="no_current_listed_commodity_contracts",
                             source="upstox_listed_v3", coverage_scope="contract_discovery")
        for interval in ("day", "5minute"):
            yield from self._emit_contract_rows(segment, identity, rows, ("FUT",),
                                                start, end, interval, expired=False)

    def list_tasks(self, segment, start, end, *, universe=None):
        """Yield task dictionaries for one or more frozen underlying identities.

        Callers should persist universe and each underlying's plan privately
        before execution. Discovery failure is fatal (not a completed segment)
        unless documented unsupported instrument/contract evidence is explicit.
        """
        if segment not in SEGMENTS:
            raise ProviderError("unsupported_segment")
        start, end = as_date(start), as_date(end)
        if not REQUEST_FLOOR <= start <= end <= self.today:
            raise ProviderError("invalid_requested_range")
        seen = {}
        for identity in self.universe(segment) if universe is None else universe:
            symbol = _symbol(identity.get("symbol"))
            if symbol in seen:
                if identity != seen[symbol]:
                    raise ProviderError("conflicting_universe_identity")
                # The same identity would yield the same task IDs and duplicate
                # every provider request. Skip it before beginning discovery.
                continue
            seen[symbol] = dict(identity)
            if identity.get("kind") == "commodity":
                if segment != "commodities" or identity["symbol"] not in COMMODITIES:
                    raise ProviderError("invalid_commodity_universe")
                yield from self._commodity_tasks(segment, identity, start, end)
            elif segment in ("stocks_daily", "stocks_5minute", "index_spot"):
                interval = "day" if segment == "stocks_daily" else "5minute"
                yield from self._spot_tasks(segment, identity, start, end, interval)
                if segment == "index_spot":
                    daily_identity = dict(identity,
                                          coverage_first=identity.get("daily_coverage_first"),
                                          coverage_last=identity.get("daily_coverage_last"))
                    yield from self._spot_tasks(segment, daily_identity, start, end, "day")
            else:
                yield from self._derivative_tasks(segment, identity, start, end)

    def fetch(self, task):
        """Fetch one bounded task and normalize observed candle rows only."""
        if task.get("status") != "ready":
            raise ProviderError("task_not_fetchable", fatal=False)
        start, end = as_date(task["start"]), as_date(task["end"])
        if not REQUEST_FLOOR <= start <= end <= self.today:
            raise ProviderError("invalid_requested_range")
        interval = task.get("interval")
        if interval not in ("day", "5minute"):
            raise ProviderError("invalid_interval")
        if interval == "5minute" and (start < MINUTE_FLOOR or (end - start).days >= 28):
            raise ProviderError("invalid_minute_range")
        if interval == "day" and (end - start).days > 3660:
            raise ProviderError("invalid_daily_range")
        key = task.get("key")
        if not isinstance(key, str):
            raise ProviderError("invalid_instrument_identity")
        source = task.get("source")
        if source == "upstox_expired_v2":
            if not EXPIRED_KEY_RE.fullmatch(key):
                raise ProviderError("invalid_expired_key")
            path = f"/v2/expired-instruments/historical-candle/{quote(key, safe='')}/{interval}/{end}/{start}"
        elif source in ("upstox_v3", "upstox_listed_v3"):
            if not (DERIV_KEY_RE.fullmatch(key) or EQ_KEY_RE.fullmatch(key)
                    or key in INDEX_KEYS.values()):
                raise ProviderError("invalid_listed_or_spot_key")
            unit = "days/1" if interval == "day" else "minutes/5"
            path = f"/v3/historical-candle/{quote(key, safe='')}/{unit}/{end}/{start}"
        else:
            raise ProviderError("invalid_data_source")
        try:
            data = self._api_data(path)
        except ProviderError as exc:
            if exc.code != "provider_date_range_rejected" or interval != "day" or (end-start).days <= 365:
                raise
            # A documented explicit range rejection is the only reason to
            # retry with smaller spans; no repeated auth/entitlement failures.
            out = []
            cursor = start
            while cursor <= end:
                stop = min(end, date(cursor.year, 12, 31))
                narrowed = dict(task, start=cursor.isoformat(), end=stop.isoformat())
                out.extend(self.fetch(narrowed))
                cursor = stop + DAY
            return out
        if not isinstance(data, dict) or not isinstance(data.get("candles"), list):
            raise ProviderError("invalid_candle_response", retryable=True)
        # Only the sampled expired NSE index-option daily endpoint has
        # evidence of session-open labelling. Keep all other routes strict.
        admit_session_open = (
            interval == "day"
            and source == "upstox_expired_v2"
            and task.get("segment") == "index_options"
            and key.startswith("NSE_FO|")
        )
        return self._normalize(data["candles"], start, end, interval,
                               admit_session_open=admit_session_open)

    @staticmethod
    def _normalize(rows, start, end, interval, *, admit_session_open=False):
        normalized = {}
        daily_stamps = {}
        for row in rows:
            if not isinstance(row, list) or len(row) not in (6, 7) or not isinstance(row[0], str):
                raise ProviderError("invalid_candle_row", fatal=False)
            try:
                timestamp = datetime.fromisoformat(row[0])
                if timestamp.tzinfo is None:
                    raise ValueError("timezone")
                timestamp = timestamp.astimezone(IST)
            except (ValueError, OverflowError):
                raise ProviderError("invalid_candle_timestamp", fatal=False) from None
            if not start <= timestamp.date() <= end:
                raise ProviderError("candle_outside_requested_range", fatal=False)
            if interval == "day":
                # Keep the observed timestamp; never silently rewrite to a
                # midnight timestamp or coalesce two clocks on one date.
                allowed = (datetime.min.time(), clock_time(9, 15)) if admit_session_open else (datetime.min.time(),)
                if timestamp.time() not in allowed:
                    raise ProviderError("invalid_daily_timestamp", fatal=False)
                day = timestamp.date()
                previous = daily_stamps.setdefault(day, timestamp)
                if previous != timestamp:
                    raise ProviderError("conflicting_daily_timestamp", fatal=False)
            if interval == "5minute" and (timestamp.minute % 5 or timestamp.second or timestamp.microsecond):
                raise ProviderError("invalid_minute_timestamp", fatal=False)
            o, h, l, c = (_num(v, positive=True) for v in row[1:5])
            if h < max(o, l, c) or l > min(o, h, c):
                raise ProviderError("invalid_candle_ohlc", fatal=False)
            volume = _num(row[5], integral=True)
            oi = _num(row[6], integral=True) if len(row) == 7 and row[6] is not None else None
            # Keep provider-reported zero as zero, absent OI as null, never infer fills.
            stamp = timestamp.isoformat()
            record = dict(zip(ROW_FIELDS, (stamp, o, h, l, c, volume, oi)))
            if stamp in normalized and normalized[stamp] != record:
                raise ProviderError("conflicting_duplicate_candle", fatal=False)
            normalized[stamp] = record
        return [normalized[stamp] for stamp in sorted(normalized)]
