"""Small Upstox API client.

Free on every account:
  * instrument master (listed futures / options)
  * v3 intraday + historical candles (index, listed futures/options; with volume + OI)
  * v2 option chain (live premium, OI, delta)
Upstox Plus only (needed for a 1-2 year backtest with option OI):
  * expired-instruments: expiries, expired option/future contracts, expired candles
"""
from __future__ import annotations

import gzip
import io
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import math
from typing import Any, Callable, Iterable, TypeVar

import pandas as pd
import requests

from . import config

T = TypeVar("T")
R = TypeVar("R")

INSTRUMENT_URL = "https://assets.upstox.com/market-quote/instruments/exchange/{ex}.json.gz"
COLS = ["ts", "open", "high", "low", "close", "volume", "oi"]


MAX_REQUEST_ATTEMPTS = 4
MAX_RETRY_DELAY = 12.0
MAX_REQUEST_BUDGET = 120.0


class UpstoxError(RuntimeError):
    pass


class PlusRequired(UpstoxError):
    pass


def q(key: str) -> str:
    """Percent-encode an instrument key for use in an API URL."""
    return requests.utils.quote(key, safe="")


def candles_df(payload: dict) -> pd.DataFrame:
    """Normalize an API candle payload to the expected candle table columns."""
    data = payload.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("candles"), list):
        raise UpstoxError("Invalid candle response structure")
    rows = data["candles"]
    if not rows:
        return pd.DataFrame(columns=COLS)
    if any(not isinstance(r, (list, tuple)) or len(r) < 6 for r in rows):
        raise UpstoxError("Invalid candle row structure")
    # A six-field spot candle may legitimately have no OI. Preserve the
    # existing zero OI sentinel for that case only, never for malformed values.
    df = pd.DataFrame([list(r[:7]) + [0] * (7 - len(r)) for r in rows], columns=COLS)
    try:
        df["ts"] = pd.to_datetime(df["ts"]).dt.tz_convert(config.TZ)
    except (TypeError, ValueError, AttributeError):
        raise UpstoxError("Invalid candle timestamp") from None
    if df["ts"].isna().any():
        raise UpstoxError("Invalid candle timestamp")
    for k in COLS[1:]:
        df[k] = pd.to_numeric(df[k], errors="coerce")
        if not df[k].map(math.isfinite).all():
            raise UpstoxError("Invalid candle numeric value")
    # Exact retransmissions are safe to deduplicate, conflicting records are not.
    df = df.drop_duplicates()
    if df["ts"].duplicated().any():
        raise UpstoxError("Conflicting duplicate candle timestamp")
    return df.sort_values("ts").reset_index(drop=True)


KEEP = ["instrument_key", "segment", "instrument_type", "underlying_symbol", "underlying_key",
        "underlying_type", "expiry", "strike_price", "lot_size", "trading_symbol"]


def skey(x: Any) -> float:
    """Strike as a dict key (stock strikes can be like 1012.5)."""
    return round(float(x), 2)


class Upstox:
    min_gap = 0.06   # seconds between calls (Upstox allows far more; this stays polite)

    def __init__(self, token: str | None = None):
        self.token = token or config.upstox_token()
        self.s = requests.Session()
        self._master: dict[str, pd.DataFrame] = {}
        self._last = 0.0
        self._lock = threading.Lock()
        self._plus: bool | None = None

    # ------------------------------------------------------------------ http
    @staticmethod
    def _retry_delay(attempt: int, response: requests.Response | None = None) -> float:
        """Capped exponential backoff; honor a valid numeric or HTTP-date Retry-After."""
        default = min(MAX_RETRY_DELAY, 1.5 * 2 ** attempt)
        if response is None:
            return default
        raw = response.headers.get("Retry-After")
        if raw is None:
            return default
        try:
            delay = float(raw)
        except (TypeError, ValueError):
            try:
                retry_at = parsedate_to_datetime(raw)
                delay = (retry_at - datetime.now(timezone.utc)).total_seconds()
            except (TypeError, ValueError, OverflowError):
                return default
        return min(MAX_RETRY_DELAY, max(0.0, delay)) if math.isfinite(delay) else default

    def _request(self, url: str, *, headers: dict | None = None,
                 params: dict | None = None, timeout: int = 25,
                 retries: int = MAX_REQUEST_ATTEMPTS,
                 total_budget: float = MAX_REQUEST_BUDGET) -> requests.Response:
        """Bounded GET retry policy for read-only market data; errors contain no URLs or bodies."""
        attempts = max(1, min(MAX_REQUEST_ATTEMPTS, retries))
        last = "network error"
        deadline = time.monotonic() + total_budget
        for attempt in range(attempts):
            if time.monotonic() >= deadline:
                break
            with self._lock:
                wait = self.min_gap - (time.monotonic() - self._last)
                if wait > 0:
                    time.sleep(wait)
                self._last = time.monotonic()
            response = None
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                response = self.s.get(url, headers=headers, params=params, timeout=min(timeout, remaining))
            except requests.RequestException:
                last = "network error"
            if response is not None:
                status = response.status_code
                if 200 <= status < 300:
                    return response
                if status == 401:
                    raise UpstoxError("Upstox token invalid or expired (401). Use a 1-year Analytics Token, or add a new daily access token.")
                if status >= 400 and status != 429:
                    # Read provider entitlement marker only; never emit the response body.
                    txt = response.text[:300]
                    if "UDAPI1149" in txt or "Plus plan" in txt:
                        raise PlusRequired("This data (expired contracts) is only available with the Upstox Plus plan.")
                last = f"HTTP {status}"
                if status not in (408, 429) and not 500 <= status < 600:
                    raise UpstoxError(last)
            if attempt + 1 < attempts:
                delay = self._retry_delay(attempt, response)
                if deadline - time.monotonic() <= delay:
                    break
                time.sleep(delay)
        raise UpstoxError(f"Upstox request fail: {last}") from None

    def _get(self, path: str, params: dict | None = None, retries: int = 4) -> dict:
        """Fetch a JSON object; never interpret malformed responses as empty candles."""
        if not self.token:
            raise UpstoxError("No Upstox token found. Add your Analytics Token (or daily access token) in Settings.")
        url = config.UPSTOX_BASE + path
        headers = {"Accept": "application/json", "Authorization": f"Bearer {self.token}"}
        response = self._request(url, headers=headers, params=params, retries=retries)
        try:
            payload = response.json()
        except ValueError:
            raise UpstoxError("Upstox response was not valid JSON") from None
        if not isinstance(payload, dict):
            raise UpstoxError("Upstox response was not a JSON object")
        return payload

    # ------------------------------------------------------- instrument master
    def master(self, exchange: str) -> pd.DataFrame:
        """Return the cached or fetched instrument master with normalized expiry dates."""
        if exchange in self._master:
            return self._master[exchange]
        cache = config.CACHE_DIR / f"instruments_{exchange}_{date.today():%Y%m%d}.json"
        if cache.exists():
            rows = json.loads(cache.read_text(encoding="utf-8"))
        else:
            r = self._request(INSTRUMENT_URL.format(ex=exchange), timeout=90, total_budget=100)
            try:
                rows = json.load(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(r.content)), encoding="utf-8"))
                if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                    raise ValueError("invalid structure")
            except (OSError, EOFError, ValueError):
                raise UpstoxError("Invalid instrument master response") from None
            rows = [{k: x.get(k) for k in KEEP} for x in rows if x.get("instrument_type") in ("FUT", "CE", "PE")]
            cache.write_text(json.dumps(rows), encoding="utf-8")
            for old in config.CACHE_DIR.glob(f"instruments_{exchange}_*.json"):
                if old != cache:
                    old.unlink(missing_ok=True)
        df = pd.DataFrame(rows)
        if not df.empty:
            df["expiry_date"] = pd.to_datetime(df["expiry"], unit="ms", utc=True).dt.tz_convert(config.TZ).dt.date
        self._master[exchange] = df
        return df

    def spec(self, idx: str) -> dict:
        """Return the specification for an index or listed F&O stock."""
        if idx in config.INDICES:
            return config.INDICES[idx]
        f = self.master("NSE")
        row = f[(f["instrument_type"] == "FUT") & (f["underlying_symbol"] == idx)]
        if row.empty:
            raise UpstoxError(f"{idx}: not an F&O stock")
        return config.stock_spec(idx, row["underlying_key"].iloc[0])

    def fno_stock_futures(self, on: date) -> pd.DataFrame:
        """Near-month future of every NSE F&O stock (one row per stock)."""
        m = self.master("NSE")
        f = m[(m["instrument_type"] == "FUT") & (m["segment"] == "NSE_FO")
              & (m["underlying_type"] == "EQUITY") & (m["expiry_date"] >= on)]
        return f.sort_values("expiry_date").groupby("underlying_symbol", as_index=False).first()

    def quotes(self, keys: list[str]) -> dict:
        """Full market quotes, up to 500 instruments per call. Returns {instrument_key: quote}."""
        out = {}
        for i in range(0, len(keys), 500):
            p = self._get("/v2/market-quote/quotes", {"instrument_key": ",".join(keys[i:i + 500])})
            for v in (p.get("data") or {}).values():
                if v.get("instrument_token"):
                    out[v["instrument_token"]] = v
        return out

    def many(self, fn: Callable[[T], R], items: Iterable[T], workers: int = 6) -> list[R]:
        """Run fn over items in parallel (rate limit still applies)."""
        with ThreadPoolExecutor(workers) as ex:
            return list(ex.map(fn, items))

    def _listed(self, idx: str, kinds) -> pd.DataFrame:
        c = self.spec(idx)
        m = self.master(c["master"])
        return m[(m["instrument_type"].isin(kinds)) & (m["underlying_symbol"] == c["fut_symbol"])
                 & (m["segment"] == c["segment"])]

    def futures(self, idx: str) -> pd.DataFrame:
        """Return listed futures sorted by expiry."""
        return self._listed(idx, ["FUT"]).sort_values("expiry_date").reset_index(drop=True)

    def near_future(self, idx: str, on: date) -> dict:
        """Return the first unexpired futures contract for the supplied date."""
        f = self.futures(idx)
        f = f[f["expiry_date"] >= on]
        if f.empty:
            raise UpstoxError(f"{idx} futures contract not found")
        return f.iloc[0].to_dict()

    def listed_option_expiries(self, idx: str) -> list[date]:
        """Return distinct sorted listed option expiry dates."""
        return sorted(set(self._listed(idx, ["CE", "PE"])["expiry_date"]))

    def listed_option_keys(self, idx: str, expiry: date) -> dict:
        """Map listed strike-and-side pairs to instrument keys for an expiry."""
        o = self._listed(idx, ["CE", "PE"])
        o = o[o["expiry_date"] == expiry]
        return {(skey(r.strike_price), r.instrument_type): r.instrument_key for r in o.itertuples()}

    def listed_option_lots(self, idx: str, expiry: date) -> list[dict]:
        """Return listed option lots and contract identity for an expiry."""
        o = self._listed(idx, ["CE", "PE"])
        o = o[o["expiry_date"] == expiry]
        return [
            {
                "instrument_key": r.instrument_key,
                "trading_symbol": r.trading_symbol,
                "expiry_date": r.expiry_date,
                "lot_size": r.lot_size,
            }
            for r in o.itertuples()
        ]

    # ---------------------------------------------------------------- candles
    def intraday(self, key: str, minutes: int = 5) -> pd.DataFrame:
        """Fetch and normalize intraday candles for the instrument."""
        return candles_df(self._get(f"/v3/historical-candle/intraday/{q(key)}/minutes/{minutes}"))

    def historical(self, key: str, start: date, end: date, minutes: int = 5) -> pd.DataFrame:
        """Listed instruments / index. Chunked by ~1 month (Upstox limit for minute candles)."""
        out, cur_end = [], end
        while cur_end >= start:
            cur_start = max(start, cur_end - timedelta(days=27))
            out.append(candles_df(self._get(
                f"/v3/historical-candle/{q(key)}/minutes/{minutes}/{cur_end:%Y-%m-%d}/{cur_start:%Y-%m-%d}")))
            cur_end = cur_start - timedelta(days=1)
        out = [d for d in out if not d.empty]
        if not out:
            return pd.DataFrame(columns=COLS)
        return pd.concat(out).sort_values("ts").drop_duplicates("ts").reset_index(drop=True)

    def daily_today(self, key: str) -> pd.DataFrame:
        """Current-session daily candle via the documented V3 intraday endpoint."""
        return candles_df(self._get(f"/v3/historical-candle/intraday/{q(key)}/days/1"))

    def daily(self, key: str, start: date, end: date) -> pd.DataFrame:
        """Daily candles (one call covers years) - used for the previous-day move and 50-day average."""
        return candles_df(self._get(f"/v3/historical-candle/{q(key)}/days/1/{end:%Y-%m-%d}/{start:%Y-%m-%d}"))

    # ------------------------------------------------- Upstox Plus: expired data
    def has_plus(self, idx: str = "NIFTY") -> bool:
        """Probe and cache entitlement to expired-instrument data."""
        if self._plus is None:
            try:
                self.expired_expiries(idx)
                self._plus = True
            except PlusRequired:
                self._plus = False
        return self._plus

    def expired_expiries(self, idx: str) -> list[date]:
        """Return sorted available expiries from expired-instrument data."""
        c = config.INDICES[idx]
        p = self._get("/v2/expired-instruments/expiries", {"instrument_key": c["spot_key"]})
        return sorted(pd.to_datetime(x).date() for x in (p.get("data") or []))

    def expired_option_keys(self, idx: str, expiry: date) -> dict:
        """Map expired option strike-and-side pairs to instrument keys."""
        c = config.INDICES[idx]
        p = self._get("/v2/expired-instruments/option/contract",
                      {"instrument_key": c["spot_key"], "expiry_date": f"{expiry:%Y-%m-%d}"})
        out = {}
        for r in p.get("data") or []:
            t = r.get("instrument_type")
            if t in ("CE", "PE"):
                out[(skey(r.get("strike_price", 0)), t)] = r.get("instrument_key")
        return out

    def expired_future_key(self, idx: str, expiry: date) -> str | None:
        """Return an expired futures instrument key when supplied."""
        c = config.INDICES[idx]
        p = self._get("/v2/expired-instruments/future/contract",
                      {"instrument_key": c["spot_key"], "expiry_date": f"{expiry:%Y-%m-%d}"})
        rows = p.get("data") or []
        return rows[0].get("instrument_key") if rows else None

    def expired_candles(self, key: str, start: date, end: date, minutes: int = 5) -> pd.DataFrame:
        """Fetch expired-instrument candles in bounded date ranges."""
        out, cur_end = [], end
        while cur_end >= start:
            cur_start = max(start, cur_end - timedelta(days=27))
            out.append(candles_df(self._get(
                f"/v2/expired-instruments/historical-candle/{q(key)}/{minutes}minute/{cur_end:%Y-%m-%d}/{cur_start:%Y-%m-%d}")))
            cur_end = cur_start - timedelta(days=1)
        out = [d for d in out if not d.empty]
        if not out:
            return pd.DataFrame(columns=COLS)
        return pd.concat(out).sort_values("ts").drop_duplicates("ts").reset_index(drop=True)

    # ----------------------------------------------------------- option chain
    def option_chain(self, idx: str, expiry: date) -> list[dict]:
        """Return the option-chain data for the specified expiry."""
        c = self.spec(idx)
        p = self._get("/v2/option/chain", {"instrument_key": c["spot_key"], "expiry_date": f"{expiry:%Y-%m-%d}"})
        return p.get("data") or []


def chain_delta(chain: list[dict], strike: int, side: str) -> float | None:
    """Return absolute option delta for the requested strike and side, if supplied."""
    for r in chain or []:
        if skey(r.get("strike_price", 0)) == skey(strike):
            leg = r.get("call_options" if side == "CE" else "put_options") or {}
            d = (leg.get("option_greeks") or {}).get("delta")
            return abs(float(d)) if d else None
    return None
