"""Builds the per-day inputs (spot, future, option candles) for live scans and backtests."""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timedelta
from typing import Any, Callable

import pandas as pd

from .candle_validation import CandleValidationError, require_candles, through_cutoff
from .contracts import (
    ContractDataError,
    contract_lot_size,
    crosscheck_lot_history,
    option_contract_lot_size,
    validated_option_expiry,
)
from . import config
from .config import STRATEGY as S
from .strategy import IndexDay, prepare_fut
from .upstox import COLS, PlusRequired, Upstox, UpstoxError

Progress = Callable[[str], None] | None


def _say(p: Progress, msg: str) -> None:
    if p:
        p(msg)


def cached(name: str, start: date, end: date, fetch: Callable[[], pd.DataFrame]) -> pd.DataFrame:
    """Disk cache for finished date ranges (ranges touching today are always refetched)."""
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", name)
    path = config.CACHE_DIR / f"{safe}_{start:%Y%m%d}_{end:%Y%m%d}.csv"
    if path.exists():
        df = pd.read_csv(path)
        if df.empty:
            return pd.DataFrame(columns=COLS)
        df["ts"] = pd.to_datetime(df["ts"], utc=True).dt.tz_convert(config.TZ)
        return df
    df = fetch()
    if end < date.today():
        df.to_csv(path, index=False)
    return df


def strikes_for(spot_day: pd.DataFrame, step: int, pad: int | None = None) -> list[int]:
    """Return strike increments covering the spot range and configured padding."""
    pad = S["writing_strikes"] if pad is None else pad
    lo = int(spot_day["low"].min() // step * step) - pad * step
    hi = int(-(-spot_day["high"].max() // step) * step) + pad * step
    return list(range(lo, hi + step, step))


def option_expiry_for(day: date, expiries: list[date]) -> date | None:
    """Choose the first eligible expiry under existing expiry-day rules."""
    for e in expiries:
        if e > day or (e == day and not S["skip_expiry_day"]):
            return e
    return None


def _opts_slice(opts_full: dict, day: date) -> dict:
    out = {}
    for k, f in opts_full.items():
        s = f[f["ts"].dt.date == day]
        if not s.empty:
            out[k] = s.reset_index(drop=True)
            out[k].attrs.update(f.attrs)
    return out


# ======================================================================= LIVE
class LazyOpts(dict):
    """Option candles fetched only when the strategy actually needs a strike
    (most scans never reach the OI check, so this keeps each run short)."""

    def __init__(self, api: Upstox, keys: dict, cutoff, mins: int):
        super().__init__()
        self.api, self.keys, self.cutoff, self.mins = api, keys, cutoff, mins
        self.validation_issues: dict = {}

    def get(self, k: Any, default: Any = None) -> Any:
        """Fetch and cache missing option candles for a listed key on demand."""
        if k not in self and k in self.keys:
            try:
                o = self.api.intraday(self.keys[k], self.mins)
                # Quarantine malformed option rows independently; valid sparse
                # observations remain usable only via exact timestamp lookup.
                o = require_candles(o, "option", interval_minutes=self.mins)
                issues = o.attrs.get("candle_quality_issues", {})
                warnings = o.attrs.get("candle_quality_warnings", {})
                if issues or warnings:
                    self.validation_issues[k] = f"issues={issues}, warnings={warnings}"
                    logging.getLogger(__name__).warning("option candle quality %s", self.validation_issues[k])
                o = through_cutoff(o, self.cutoff).reset_index(drop=True)
            except CandleValidationError as exc:
                self.validation_issues[k] = str(exc)
                logging.getLogger(__name__).warning("%s", exc)
                o = pd.DataFrame(columns=COLS)
            except UpstoxError:
                o = pd.DataFrame(columns=COLS)
            self[k] = o
        return super().get(k, default)


def _session_windows(cutoff: pd.Timestamp, windows) -> tuple[tuple[pd.Timestamp, pd.Timestamp], ...]:
    """Convert trusted calendar bounds; unknown falls back to existing regular session."""
    if windows is None:
        day = cutoff.normalize()
        return ((day + pd.Timedelta(hours=9, minutes=15),
                 day + pd.Timedelta(hours=15, minutes=30)),)
    return tuple((pd.Timestamp(start), pd.Timestamp(end)) for start, end in windows)


def _last_closed(cutoff: pd.Timestamp, mins: int, windows) -> pd.Timestamp | None:
    """Latest fully elapsed candle start within the applicable session windows."""
    interval = pd.Timedelta(minutes=mins)
    candidates = []
    for start, end in windows:
        latest = min(cutoff, end - interval)
        if latest >= start:
            candidates.append(start + ((latest - start) // interval) * interval)
    return max(candidates) if candidates else None


def live_day(api: Upstox, idx: str, today: date, *, session_windows: tuple[tuple[datetime, datetime], ...] | None = None) -> IndexDay | None:
    """Assemble closed-candle inputs for the current trading day."""
    c = api.spec(idx)
    mins = S["candle_minutes"]
    cutoff = pd.Timestamp.now(tz=config.TZ) - pd.Timedelta(minutes=mins)   # closed candles only
    spot = api.intraday(c["spot_key"], mins)
    spot = through_cutoff(spot, cutoff)
    if spot.empty:
        return None
    fut = api.near_future(idx, today)
    hist = api.historical(fut["instrument_key"], today - timedelta(days=8), today - timedelta(days=1), mins)
    intra = api.intraday(fut["instrument_key"], mins)
    hist = through_cutoff(hist, cutoff)
    intra = through_cutoff(intra, cutoff)
    expiries = api.listed_option_expiries(idx)
    exp = validated_option_expiry(
        idx, today, expiries, option_expiry_for(today, expiries)
    )
    keys = api.listed_option_keys(idx, exp) if exp else {}
    strikes = sorted({k for k, _ in keys})
    lot = contract_lot_size(idx, today, fut)
    if exp is not None and isinstance(api, Upstox):
        if not hasattr(api, "listed_option_lots"):
            raise ContractDataError(
                f"{idx} live contract lot provider is unavailable for expiry "
                f"{exp:%Y-%m-%d}"
            )
        option_records = api.listed_option_lots(idx, exp)
        if not option_records:
            raise ContractDataError(
                f"{idx} has no live option contract records for expiry "
                f"{exp:%Y-%m-%d}"
            )
        option_lots = {
            option_contract_lot_size(idx, today, exp, record)
            for record in option_records
        }
        if len(option_lots) != 1:
            raise ContractDataError(
                f"{idx} has conflicting option lot sizes for expiry {exp:%Y-%m-%d}: "
                f"{sorted(option_lots)}"
            )
        lot = option_lots.pop()
        lot = crosscheck_lot_history(idx, exp, lot)
    windows = _session_windows(cutoff, session_windows)
    expected_last = _last_closed(cutoff, mins, windows)
    # No prior-session or incomplete data may become the current signal inputs.
    if expected_last is None:
        return None
    spot = require_candles(spot, "spot", interval_minutes=mins,
                          expected_last=expected_last, session_windows=windows)
    intra = require_candles(intra, "future", interval_minutes=mins,
                           expected_last=expected_last, session_windows=windows)
    hist = require_candles(hist, "future", interval_minutes=mins)
    # Warm-up and live ranges must not overlap. Valid special-session gaps in
    # the current day are already checked above using the supplied windows.
    if not hist.empty and hist["ts"].iloc[-1] >= intra["ts"].iloc[0]:
        raise CandleValidationError("future candles quarantined (overlapping warmup)")
    f = pd.concat([hist, intra], ignore_index=True)
    return IndexDay(idx, c["step"] or 1, str(exp), prepare_fut(f), spot.reset_index(drop=True),
                    LazyOpts(api, keys, cutoff, mins), fut.get("trading_symbol", ""), lot,
                    strikes=strikes or None)


# ---------------------------------------------------------------- stocks
def daily_bars(api: Upstox, key: str, today: date) -> pd.DataFrame:
    """Daily candles up to yesterday (about 100 calendar days), cached on disk once a day."""
    start, end = today - timedelta(days=110), today - timedelta(days=1)
    df = cached(f"daily_{key}", start, end, lambda: api.daily(key, start, end))
    return require_candles(df, "spot")


def daily_closes(api: Upstox, key: str, today: date) -> pd.Series:
    """Return daily closing prices as a numeric series."""
    return daily_bars(api, key, today)["close"].astype(float).reset_index(drop=True)


def stock_orbs(api: Upstox, today: date) -> dict:
    """9:15-9:30 range of every F&O stock future, worked out once a day and saved."""
    path = config.DATA_DIR / "stock_orb.json"
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved.get("day") == str(today) and saved.get("orb"):
            return saved["orb"]
    except (OSError, ValueError):
        pass
    futs = api.fno_stock_futures(today)
    end = pd.Timestamp(f"{today} 09:30", tz=config.TZ)

    def one(row):
        try:
            c = api.intraday(row["instrument_key"], S["candle_minutes"])
        except UpstoxError:
            return None
        try:
            c = through_cutoff(c, end - pd.Timedelta(minutes=S["candle_minutes"]))
            c = require_candles(c, "future", interval_minutes=S["candle_minutes"],
                                expected_first=end.normalize() + pd.Timedelta(hours=9, minutes=15),
                                expected_last=end - pd.Timedelta(minutes=S["candle_minutes"]))
        except CandleValidationError as exc:
            logging.getLogger(__name__).warning("%s", exc)
            return None
        if len(c) < S["orb_minutes"] // S["candle_minutes"]:
            return None
        return row["underlying_symbol"], [float(c["high"].max()), float(c["low"].min()), row["instrument_key"]]

    orb = dict(x for x in api.many(one, [r for _, r in futs.iterrows()]) if x)
    if orb:
        path.write_text(json.dumps({"day": str(today), "orb": orb}), encoding="utf-8")
    return orb


def rank_stocks(q: dict, orb: dict, limit: int, max_break: float = 3.0) -> list[dict]:
    """Rank every F&O stock that is past its opening range on the matching side of VWAP.
    Strength 0-100 = fresh breakout (40) + day move (35) + distance from VWAP (25)."""
    rows = []
    for sym, (hi, lo, key) in orb.items():
        x = q.get(key)
        if not x:
            continue
        ltp, vwap = float(x.get("last_price") or 0), float(x.get("average_price") or 0)
        chg = float(x.get("net_change") or 0)
        if ltp <= 0:
            continue
        if ltp > hi and (not vwap or ltp > vwap):
            side, brk = "CE", (ltp - hi) / hi * 100
        elif ltp < lo and (not vwap or ltp < vwap):
            side, brk = "PE", (lo - ltp) / lo * 100
        else:
            continue
        if brk > max_break:
            continue
        day = chg / (ltp - chg) * 100 if ltp != chg else 0.0
        gap = abs(ltp - vwap) / vwap * 100 if vwap else 0.0
        strength = 100 * (0.40 * max(0.0, 1 - brk / max_break) + 0.35 * min(abs(day) / 3, 1)
                          + 0.25 * min(gap / 1.0, 1))
        rows.append({"symbol": sym, "side": side, "ltp": round(ltp, 2), "break_pct": round(brk, 2),
                     "day_pct": round(day, 2), "vwap_gap_pct": round(gap, 2), "strength": round(strength)})
    rows.sort(key=lambda r: -r["strength"])
    return rows[:limit]


def stock_candidates(api: Upstox, orb: dict, limit: int) -> list[dict]:
    """One batch quote for all F&O stocks -> top `limit` by strength (see rank_stocks)."""
    q = api.quotes([v[2] for v in orb.values()])
    return rank_stocks(q, orb, limit, config.STOCKS.get("max_break_pct", 3.0))


# =================================================================== BACKTEST
def backtest_days(api: Upstox, idx: str, start: date, end: date, progress: Progress = None,
                  allow_price_only: bool = True) -> tuple[dict[date, IndexDay], str]:
    """Returns ({day: IndexDay}, mode). mode = 'full' (with option OI) or 'price_only'."""
    c = config.INDICES[idx]
    mins = S["candle_minutes"]
    plus = api.has_plus(idx)
    mode = "full" if plus else "price_only"
    if not plus and not allow_price_only:
        raise PlusRequired("Upstox Plus is required for 1-2 years of option OI data.")
    _say(progress, f"{idx}: spot data...")
    warm = start - timedelta(days=10)
    spot = cached(f"spot_{idx}", warm, end, lambda: api.historical(c["spot_key"], warm, end, mins))

    spot = require_candles(spot, "spot", interval_minutes=mins)
    # ---------------- futures (continuous)
    listed_f = api.futures(idx)
    fut_exp = {e: ("listed", r["instrument_key"]) for e, r in zip(listed_f["expiry_date"], listed_f.to_dict("records"))}
    expired_opt_exp: list[date] = []
    if plus:
        expired_opt_exp = api.expired_expiries(idx)
        months = {}
        for e in expired_opt_exp:
            months[(e.year, e.month)] = max(months.get((e.year, e.month), e), e)
        for e in months.values():
            fut_exp.setdefault(e, ("expired", None))
    parts, prev = [], warm - timedelta(days=1)
    for e in sorted(fut_exp):
        s, t = max(warm, prev + timedelta(days=1)), min(end, e)
        prev = e
        if s > t:
            continue
        kind, key = fut_exp[e]
        _say(progress, f"{idx}: future {e} ...")
        try:
            if kind == "listed":
                df = cached(f"fut_{key}", s, t, lambda: api.historical(key, s, t, mins))
            else:
                key = api.expired_future_key(idx, e)
                if not key:
                    continue
                df = cached(f"xfut_{key}", s, t, lambda: api.expired_candles(key, s, t, mins))
        except UpstoxError as err:
            _say(progress, f"  skip {e}: {err}")
            continue
        if not df.empty:
            df = require_candles(df, "future", interval_minutes=mins)
            parts.append(df[(df["ts"].dt.date >= s) & (df["ts"].dt.date <= t)])
        if e >= end:
            break
    if not parts:
        return {}, mode
    fut_all = prepare_fut(pd.concat(parts).sort_values("ts").drop_duplicates("ts").reset_index(drop=True))
    trading_days = [d for d in sorted(fut_all["day"].unique()) if start <= d <= end]
    sym = listed_f["trading_symbol"].iloc[0] if not listed_f.empty else idx

    # ---------------- options (grouped by expiry)
    listed_exp = api.listed_option_expiries(idx)
    all_exp = sorted(set(expired_opt_exp) | set(listed_exp)) if plus else []
    groups: dict = {}
    for d in trading_days:
        e = option_expiry_for(d, all_exp) if plus else "n/a"
        if e:
            groups.setdefault(e, []).append(d)
    days: dict[date, IndexDay] = {}
    for e, ds in sorted(groups.items(), key=lambda kv: kv[1][0]):
        sp = spot[spot["ts"].dt.date.isin(ds)]
        if sp.empty:
            continue
        opts_full = {}
        # without Plus we cannot know which (now expired) contract was the nearest one on a past day,
        # so the free backtest runs price-only (no option OI) for every day
        if mode == "full":
            try:
                keys = api.listed_option_keys(idx, e) if e in listed_exp else api.expired_option_keys(idx, e)
            except UpstoxError as err:
                _say(progress, f"  expiry {e} skip: {err}")
                keys = {}
            need = set()
            for d in ds:
                need.update(strikes_for(sp[sp["ts"].dt.date == d], c["step"]))
            _say(progress, f"{idx}: expiry {e} options ({len(need) * 2} contracts, {len(ds)} days)...")
            s, t = ds[0], ds[-1]
            for k in sorted(need):
                for typ in ("CE", "PE"):
                    key = keys.get((k, typ))
                    if not key:
                        continue
                    try:
                        if e in listed_exp:
                            df = cached(f"opt_{key}", s, t, lambda: api.historical(key, s, t, mins))
                        else:
                            df = cached(f"xopt_{key}", s, t, lambda: api.expired_candles(key, s, t, mins))
                    except UpstoxError:
                        continue
                    if not df.empty:
                        try:
                            clean = require_candles(df, "option", interval_minutes=mins)
                            opts_full[(k, typ)] = clean
                            issues = clean.attrs.get("candle_quality_issues", {})
                            warnings = clean.attrs.get("candle_quality_warnings", {})
                            if issues or warnings:
                                _say(progress, f"option candle quality issues={issues}, warnings={warnings}")
                        except CandleValidationError as exc:
                            _say(progress, str(exc))
                            logging.getLogger(__name__).warning("%s", exc)
        for d in ds:
            sd = sp[sp["ts"].dt.date == d].reset_index(drop=True)
            od = _opts_slice(opts_full, d)
            iday = IndexDay(idx, c["step"], str(e), fut_all, sd, od, sym, None)
            iday.skip_oi = mode == "price_only"
            days[d] = iday
    return days, mode
