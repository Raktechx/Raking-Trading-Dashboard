"""Fail-closed candle quality checks (WP-B2), independent of strategy thresholds.

Reject contaminated dense indicator inputs rather than letting EMA/VWAP
silently bridge gaps. Sparse option series preserve genuine observations;
malformed rows are quarantined, and exact timestamp lookups are required.
Exact duplicate records are safe to coalesce; conflicting ones are not.
"""
from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Literal

import numpy as np
import pandas as pd

MarketKind = Literal["spot", "future", "option"]
PRICE_COLUMNS = ("open", "high", "low", "close")
# Permit half-cent rounding differences between published OHLC fields.
PRICE_ROUNDING_TOLERANCE = 0.005001
# Sanity bound for liquid spot and futures prices within the same session.
# Options can have very large genuine premium changes, so no return cap.
DENSE_PRICE_JUMP_RATIO = 1.5


class CandleValidationError(ValueError):
    """A data source is unsafe for strategy consumption."""


@dataclass(frozen=True)
class CandleValidation:
    """Validated candles and reason counts; quarantine never reaches strategy."""

    candles: pd.DataFrame
    quarantine: pd.DataFrame
    issues: dict[str, int]
    warnings: dict[str, int]

    @property
    def usable(self) -> bool:
        """Whether the validated batch contains at least one usable observation."""
        return not self.candles.empty


def _timestamps(frame: pd.DataFrame) -> pd.Series:
    """Require timezone-aware, normalized datetime timestamps."""
    if "ts" not in frame or not isinstance(frame["ts"].dtype, pd.DatetimeTZDtype):
        raise CandleValidationError("candle timestamps missing or not timezone-aware")
    if frame["ts"].isna().any():
        raise CandleValidationError("candle timestamps contain missing values")
    return frame["ts"]


def through_cutoff(frame: pd.DataFrame, cutoff: pd.Timestamp) -> pd.DataFrame:
    """Exclude the still-open candle while refusing malformed timestamps."""
    if frame.empty:
        return frame.copy()
    return frame.loc[_timestamps(frame) <= cutoff].copy()


def validate_candles(
    frame: pd.DataFrame,
    kind: MarketKind,
    *,
    interval_minutes: int | None = None,
    expected_last: pd.Timestamp | None = None,
    expected_first: pd.Timestamp | None = None,
    session_windows: tuple[tuple[pd.Timestamp, pd.Timestamp], ...] | None = None,
) -> CandleValidation:
    """Validate one instrument's candles without filling missing values.

    Dense intraday inputs require uninterrupted cadence within each observed
    session. Option series may be sparse; callers requiring exact as-of
    coverage pass interval_minutes as well. Overnight/weekend gaps are
    allowed. Expected endpoints must be supplied from known market session
    boundaries; no trading calendar is guessed here.

    Zero cash-index volume is legitimate. Zero derivatives volume is a
    warning, not a malformed observation; exact option price/OI lookups
    cannot use zero-volume bars. Invalid OI is quarantined when supplied.
    """
    if kind not in {"spot", "future", "option"}:
        raise ValueError("unknown candle market kind")
    if interval_minutes is not None and (
        isinstance(interval_minutes, bool) or interval_minutes <= 0
    ):
        raise ValueError("interval_minutes must be positive")
    if frame.empty:
        issues = {"no_candles": 1} if expected_last is not None else {}
        return CandleValidation(frame.copy(), frame.copy(), issues, {})
    if "ts" not in frame or not isinstance(frame["ts"].dtype, pd.DatetimeTZDtype):
        return CandleValidation(frame.iloc[0:0].copy(), frame.copy(),
                                {"invalid_timestamp": len(frame)}, {})
    if kind != "option" and frame["ts"].isna().any():
        return CandleValidation(frame.iloc[0:0].copy(), frame.copy(),
                                {"invalid_timestamp": int(frame["ts"].isna().sum())}, {})
    required = set(PRICE_COLUMNS) | {"volume"}
    if kind == "option":
        required.add("oi")
    if not required.issubset(frame.columns):
        return CandleValidation(frame.iloc[0:0].copy(), frame.copy(),
                                {"missing_columns": len(required - set(frame.columns))}, {})
    # Coalesce only identical rows. Any duplicate timestamp left is ambiguous.
    frame = frame.drop_duplicates().sort_values("ts").reset_index(drop=True)
    duplicate = frame["ts"].duplicated(keep=False)
    masks: dict[str, pd.Series] = {"conflicting_timestamp": duplicate,
                                   "invalid_timestamp": frame["ts"].isna()}
    warning_masks: dict[str, pd.Series] = {}
    numeric = frame[list(PRICE_COLUMNS) + ["volume"]].apply(pd.to_numeric, errors="coerce")
    bool_values = frame[list(numeric.columns)].map(lambda value: isinstance(value, (bool, np.bool_)))
    masks["invalid_number"] = (~np.isfinite(numeric) | bool_values).any(axis=1)
    masks["nonpositive_price"] = (numeric[list(PRICE_COLUMNS)] <= 0).any(axis=1)
    masks["invalid_ohlc"] = (
        (numeric["high"] + PRICE_ROUNDING_TOLERANCE < numeric[["open", "close", "low"]].max(axis=1))
        | (numeric["low"] - PRICE_ROUNDING_TOLERANCE > numeric[["open", "close", "high"]].min(axis=1))
    )
    masks["invalid_volume"] = numeric["volume"] < 0
    if kind != "spot":
        warning_masks["zero_volume"] = numeric["volume"] == 0
    if "oi" in frame:
        oi = pd.to_numeric(frame["oi"], errors="coerce")
        masks["invalid_oi"] = (
            ~np.isfinite(oi) | (oi < 0) | frame["oi"].map(lambda value: isinstance(value, (bool, np.bool_)))
        )
    same_session = frame["ts"].dt.date.eq(frame["ts"].dt.date.shift())
    if interval_minutes is not None:
        delta = pd.Timedelta(minutes=interval_minutes)
        # Known disjoint sessions can have an intentional intraday break.
        if session_windows is not None:
            window_id = pd.Series(-1, index=frame.index)
            aligned = pd.Series(False, index=frame.index)
            for i, (start, end) in enumerate(session_windows):
                window = frame["ts"].ge(start) & frame["ts"].lt(end)
                window_id.loc[window] = i
                aligned.loc[window] = (frame.loc[window, "ts"] - start) % delta == pd.Timedelta(0)
            masks["outside_session"] = window_id.lt(0)
            same_session = same_session & window_id.eq(window_id.shift())
        else:
            aligned = ((frame["ts"].dt.hour * 60 + frame["ts"].dt.minute) % interval_minutes == 0
                       ) & frame["ts"].dt.second.eq(0) & frame["ts"].dt.microsecond.eq(0)
        gap = same_session & frame["ts"].diff().gt(delta)
        if kind == "option":
            warning_masks["missing_candle"] = gap
        else:
            masks["missing_candle"] = gap
        # A candle timestamp off the normal interval can create as-of ambiguity,
        # regardless of whether a separate gap was observed.
        masks["misaligned_candle"] = ~aligned
    if kind in {"spot", "future"}:
        before = numeric["close"].shift()
        ratio = numeric["close"].div(before.where(before > 0))
        warning_masks["price_outlier"] = same_session & (
            ratio.gt(DENSE_PRICE_JUMP_RATIO) | ratio.lt(1 / DENSE_PRICE_JUMP_RATIO)
        )
    issues = {name: int(mask.sum()) for name, mask in masks.items() if mask.any()}
    warnings = {name: int(mask.sum()) for name, mask in warning_masks.items() if mask.any()}
    if expected_last is not None and frame["ts"].iloc[-1] != expected_last:
        issues["stale_or_wrong_last_candle"] = 1
    if expected_first is not None and frame["ts"].iloc[0] != expected_first:
        issues["missing_first_candle"] = 1
    frame[list(numeric.columns)] = numeric
    if "oi" in frame:
        frame["oi"] = oi
    if issues and (kind != "option" or {"stale_or_wrong_last_candle", "missing_first_candle"} & issues.keys()):
        # Dense indicators cannot safely bridge contaminated or absent bars.
        return CandleValidation(frame.iloc[0:0].copy(), frame.copy(), issues, warnings)
    invalid = pd.Series(False, index=frame.index)
    for mask in masks.values():
        invalid |= mask
    clean = frame.loc[~invalid].reset_index(drop=True)
    quarantine = frame.loc[invalid].copy()
    clean.attrs["candle_quality_issues"] = issues
    clean.attrs["candle_quality_warnings"] = warnings
    if kind == "option":
        clean.attrs["validated_option_exact"] = True
    return CandleValidation(clean, quarantine, issues, warnings)


def require_candles(frame: pd.DataFrame, kind: MarketKind, **kwargs: object) -> pd.DataFrame:
    """Return usable observations; refuse dense contamination and empty bad batches."""
    result = validate_candles(frame, kind, **kwargs)
    if result.issues and not result.usable:
        reasons = ", ".join(f"{key}={value}" for key, value in sorted(result.issues.items()))
        raise CandleValidationError(f"{kind} candles quarantined ({reasons})")
    if result.issues or result.warnings:
        logging.getLogger(__name__).warning(
            "%s candle quality issues=%s warnings=%s", kind, result.issues, result.warnings
        )
    return result.candles
