"""Phase-2 retrospective and prospective shadow evidence (offline, no signals).

Never imports a scanner, API client, broker, or alert module. Descriptive
outcomes are not new trades or shadow-session credit.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import math
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from .master_option_study import (
    TRAIN_START, TRAIN_END, TEST_START, SLIPPAGE, metrics, number, visibility, valid_time,
)
from .shadow import MIN_SESSIONS, MIN_CLOSED

IST = ZoneInfo("Asia/Kolkata")
INDEXES = ("NIFTY", "BANKNIFTY", "SENSEX")
HOURS = tuple(f"{h:02d}:{m:02d}" for h in range(9, 16) for m in range(0, 60, 5)
              if "09:15" <= f"{h:02d}:{m:02d}" < "15:30")
VARIANTS = ("shadow_baseline_wide", "shadow_trend50", "shadow_liquidity25", "shadow_hold5")
MAX_INPUT = 32 * 1024 * 1024
_ARCHIVE_START = "2026-10-01"


def split(day: str) -> str | None:
    """Return the frozen training/held-out partition."""
    if TRAIN_START <= day <= TRAIN_END:
        return "train"
    return "heldout" if day >= TEST_START else None


def _day(raw: Any) -> str | None:
    try:
        return raw if date.fromisoformat(raw).isoformat() == raw else None
    except (TypeError, ValueError):
        return None


def classify_prior_sessions(prior: list[tuple[float, float, float]]) -> dict[str, Any]:
    """Fixed, untuned regime from 15 *preceding* complete observed sessions.

    High volatility takes precedence at ATR5/ATR14 >= 1.5. Otherwise a
    five-session displacement >=2 ATR14 is trend; otherwise range. No
    information from the classified session is consumed.
    """
    empty = {"regime": "unavailable", "atr14": None, "atr5": None,
             "volatility_ratio": None, "displacement_atr": None}
    if len(prior) < 15:
        return empty
    rows = prior[-15:]
    if any(not all(type(v) in (float, int) and math.isfinite(v) and v > 0 for v in row)
           or not row[1] <= row[2] <= row[0] for row in rows):
        return empty
    tr = [max(h - l, abs(h - previous[2]), abs(l - previous[2]))
          for previous, (h, l, _) in zip(rows[:-1], rows[1:])]
    atr14, atr5 = math.fsum(tr) / 14, math.fsum(tr[-5:]) / 5
    if atr14 <= 0 or not math.isfinite(atr14):
        return empty
    ratio = atr5 / atr14
    displacement = (rows[-1][2] - rows[-6][2]) / atr14
    if not all(math.isfinite(v) for v in (atr5, ratio, displacement)):
        return empty
    regime = ("high_volatility" if ratio >= 1.5 else
              "trend_up" if displacement >= 2 else
              "trend_down" if displacement <= -2 else "range")
    return {"regime": regime, "atr14": atr14, "atr5": atr5,
            "volatility_ratio": ratio, "displacement_atr": displacement}


def _weekdays_between(first: str, last: str) -> int:
    start, end = date.fromisoformat(first), date.fromisoformat(last)
    return sum((start + timedelta(days=i)).weekday() < 5 for i in range(1, (end-start).days))


def regime_archive(path: Path, *, now: datetime) -> list[dict[str, Any]]:
    """Read recorded spot OHLC; report only past/observed session labels.

    Incomplete/duplicate observed sessions invalidate the 15-session
    window. Missing weekdays are counted separately because no historical
    holiday calendar proves they traded. The label uses the previous 15
    *observed* complete sessions, not a guaranteed contiguous exchange
    calendar. No forward/backfill.
    """
    if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_INPUT:
        return []
    cutoff = now.astimezone(IST).strftime("%Y-%m-%d %H:%M")
    bars: dict[tuple[str, str], dict[str, tuple[float, float, float] | None]] = defaultdict(dict)
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"name", "ts", "open", "high", "low", "close"}
        if not required.issubset(reader.fieldnames or []):
            return []
        for row in reader:
            ts, name = row.get("ts", ""), row.get("name", "")
            if name not in INDEXES or not _ARCHIVE_START <= ts[:10] <= cutoff[:10]:
                continue
            try:
                at = datetime.strptime(ts, "%Y-%m-%d %H:%M")
                if at.strftime("%Y-%m-%d %H:%M") != ts or at.weekday() >= 5:
                    continue
                hm, day = ts[11:], ts[:10]
                # 5-minute start label: bar must have closed before now.
                if hm not in HOURS or (at + timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M") > cutoff:
                    continue
                o,h,l,c = [float(row[k]) for k in ("open","high","low","close")]
                valid = all(math.isfinite(v) and v > 0 for v in (o,h,l,c)) and l <= min(o,c) <= max(o,c) <= h
            except (TypeError, ValueError, OverflowError):
                continue
            key = (name, day)
            bars[key][hm] = (h,l,c) if valid and hm not in bars[key] else None
    out: list[dict[str, Any]] = []
    for name in INDEXES:
        history: list[tuple[str, tuple[float, float, float] | None]] = []
        for (_, day), observed in sorted((k, v) for k,v in bars.items() if k[0] == name):
            prior = history[-15:]
            complete_window = len(prior) == 15 and all(item is not None for _, item in prior)
            missing_weekdays = sum(_weekdays_between(a,b) for a,b in
                                   zip([d for d,_ in prior], [d for d,_ in prior][1:] + [day]))
            classification = classify_prior_sessions([item for _,item in prior if item is not None] if complete_window else [])
            complete = set(observed) == set(HOURS) and all(v is not None for v in observed.values())
            if split(day):
                out.append({"symbol": name, "day": day, "split": split(day),
                            "source": "archived index spot 5m OHLC",
                            "prior_as_of": prior[-1][0] if prior else None,
                            "prior_complete_count": sum(item is not None for _,item in prior),
                            "unobserved_weekdays": missing_weekdays,
                            "calendar_coverage": "observed_sessions_only",
                            "session_complete": complete, **classification})
            values = [observed[hm] for hm in HOURS] if complete else []
            known = [v for v in values if v is not None]
            history.append((day, (max(v[0] for v in known), min(v[1] for v in known), known[-1][2]) if known else None))
    return out


def _raw_signals(path: Path, now: datetime) -> list[dict[str, Any]]:
    if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_INPUT:
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Recorded signal source must be a dictionary")
    cutoff = now.astimezone(IST).date().isoformat()
    clock = now.astimezone(IST).strftime("%H:%M")
    rows = []
    for row in data.values():
        if (not isinstance(row, dict) or not _day(row.get("day"))
                or not split(row["day"]) or row["day"] > cutoff or row.get("group") not in ("INDEX", "STOCK")):
            continue
        if row["day"] == cutoff:
            if not valid_time(row.get("signal_time")) or row["signal_time"] > clock:
                continue
            # A later same-day close is not observable at this cutoff.
            if valid_time(row.get("exit_time")) and row["exit_time"] > clock:
                row = {**row, "result": None}
        rows.append(row)
    return rows


def _threshold(value: Any, minimum: float, *, allow_negative: bool = False) -> str:
    n = number(value)
    return "unavailable" if n is None or (n < 0 and not allow_negative) else "at_or_above" if n >= minimum else "below"


def _spread(row: Mapping[str, Any]) -> str:
    # Only exact recorded bid/ask premium quote fields qualify; never derive
    # liquidity from outcome, slippage, option mark or underlying bars.
    bid, ask = number(row.get("opt_bid_at_signal")), number(row.get("opt_ask_at_signal"))
    if bid is None or ask is None or bid <= 0 or ask < bid:
        return "unavailable"
    return "at_or_above" if (ask - bid) / ((ask + bid) / 2) >= .02 else "below"


def _expiry(row: Mapping[str, Any]) -> str:
    d, e = _day(row.get("day")), _day(row.get("expiry"))
    if d is None or e is None or e < d:
        return "unavailable"
    return "expiry_day" if d == e else "before_expiry"


def option_cells(records: list[dict[str, Any]], regime: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Separate fixed subgroup comparisons with no tuning or invented fills."""
    regimes = {(r["symbol"], r["day"]): r["regime"] for r in regime}
    groups: dict[tuple[str, str, str, str, str], list[dict]] = defaultdict(list)
    for row in records:
        day, group = row["day"], row["group"]
        phase = split(day)
        if phase is None:
            continue
        bucket = visibility(row)
        dimensions = {"prior_market_regime": regimes.get(("NIFTY" if group == "STOCK" else row.get("index"), day), "unavailable")}
        if group == "STOCK":
            dimensions.update(volume_ratio_1_5=_threshold(row.get("volume_x"), 1.5),
                              atm_oi_change_5=_threshold(row.get("atm_oi_pct"), 5, allow_negative=True),
                              premium_spread_2pct=_spread(row))
        else:
            dimensions["expiry"] = _expiry(row)
        for dim, label in dimensions.items():
            groups[(phase,bucket,group,dim,label)].append(row)
    output = []
    for (phase, bucket, group, dimension, label), chosen in sorted(groups.items()):
        # For missing exposure, report counts but don't treat missing as a tested filter.
        for slip in SLIPPAGE:
            model = metrics(chosen, slip)
            insufficient = model["priced_closed"] < 20 or model["days"] < 2
            if label == "unavailable" or insufficient:
                ci_low = ci_high = None
                mean_r = None
            else:
                ci_low, ci_high = model["ci_low"], model["ci_high"]
                mean_r = model["net_r_mean"]
            output.append({"split": phase, "cohort": bucket, "group": group,
                           "dimension": dimension, "bucket": label,
                           "slippage_pct_per_side": slip*100, "records": model["records"],
                           "closed": model["closed"], "priced_closed": model["priced_closed"],
                           "days": model["days"], "net_inr": model["net_inr"],
                           "net_r_mean": mean_r, "ci_low": ci_low, "ci_high": ci_high,
                           "evidence": ("missing_exposure" if label == "unavailable" else
                                        "insufficient_data" if insufficient else model["evidence"]),
                           "decision": "research_only_no_promotion"})
    return output


def swing_exit_cells(path: Path, *, now: datetime) -> list[dict[str, Any]]:
    """Read existing aggregate swing shadow report; verified net is unavailable.

    Accept only fixed known variants and split/slippage labels; never expose
    arbitrary CSV strings or equate the legacy fee proxy with verified net.
    """
    if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_INPUT:
        return []
    output = []
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("variant") not in VARIANTS or row.get("split") not in ("train", "heldout"):
                continue
            asof = _day(row.get("source_as_of"))
            if asof is None or asof > now.astimezone(IST).date().isoformat():
                continue
            try:
                slip, closed = float(row["slippage_pct_per_side"]), int(row["closed"])
                if slip not in (0., .5, 1.) or closed < 0:
                    continue
                proxy = float(row["legacy_cost_proxy_inr"]) if row.get("legacy_cost_proxy_inr") else None
                if proxy is not None and (closed == 0 or not math.isfinite(proxy)):
                    continue
            except (ValueError, TypeError, KeyError):
                continue
            output.append({"variant": row["variant"], "split": row["split"],
                           "source_as_of": asof, "slippage_pct_per_side": slip,
                           "closed": closed, "legacy_fee_proxy_inr": proxy, "verified_net_inr": None,
                           "evidence": "insufficient_data" if closed < 20 else "equity_costs_unverified",
                           "decision": "research_only_no_promotion"})
    return output


def _digest(path: Path) -> str | None:
    if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_INPUT:
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_shadow_studies(snapshot: Mapping, root: Path, *, now: datetime,
                         swing_report: Path | None = None) -> dict[str, Any]:
    """Build allowlisted Phase-2 shadow study evidence from recorded files.

    `snapshot` is accepted for consistent staging API; source timestamps
    and raw-record outcomes are independently tied to named local artifacts.
    No prospective sessions are manufactured. Phase-1 recorder remains the
    only approved way to count genuinely observed shadow sessions.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Shadow study requires timezone-aware time")
    archive, signals = root / "data/idxbars_research.csv.gz", root / "data/signals.json"
    swing_path = swing_report or root / "docs/research/master-swing.csv"
    regime = regime_archive(archive, now=now)
    options = option_cells(_raw_signals(signals, now), regime)
    swing = swing_exit_cells(swing_path, now=now)
    # No approved journal locator on this public staging repository. Do not
    # enumerate or ingest private local observations, or report fictitious 0.
    return {"mode": "shadow_only_no_promotion", "train_start": TRAIN_START,
            "train_end": TRAIN_END, "heldout_start": TEST_START,
            "snapshot_source_observed_at": snapshot.get("source_observed_at"),
            "regime_daily": regime, "option_cells": options, "swing_exit_cells": swing,
            "sources": {"index_spot_archive_sha256": _digest(archive), "signals_sha256": _digest(signals),
                        "swing_aggregate_sha256": _digest(swing_path)},
            "prospective": {"observed_sessions": None, "priced_closed": None,
                            "min_sessions": MIN_SESSIONS, "min_priced_closed": MIN_CLOSED,
                            "positive_ci_required_all_slippage": True,
                            "status": "no_public_approved_prospective_journal",
                            "promotion": "never_automatic"},
            "limitations": ["Historical observations do not count toward prospective coverage.",
                            "Regime uses only complete preceding observed spot sessions; weekday gaps are not certified holidays.",
                            "No full eligible-universe exposure or unselected signal counterfactuals.",
                            "Spread requires actual signal-time bid/ask; no quote approximation.",
                            "Swing fee proxy is not verified net; no variant is promoted."]}


def weekly_shadow_section(root: Path, swing_report: Path, *, now: datetime) -> str:
    """Markdown summary for the existing offline weekly workflow."""
    evidence = build_shadow_studies({}, root, now=now, swing_report=swing_report)
    daily = evidence["regime_daily"]
    cells = evidence["option_cells"]
    swing = evidence["swing_exit_cells"]
    lines = ["## Phase 2 shadow-only research", "",
             "Frozen historical split; no live filter, alert, funded trade or promotion.",
             "Prior-only regime classifications are logged here, not written to live state.",
             "", "| Session | Index | Regime | Prior complete (of 15) | Unobserved weekdays |",
             "|---|---|---|---:|---:|"]
    lines.extend(f"| {r['day']} | {r['symbol']} | {r['regime']} | {r['prior_complete_count']} | {r['unobserved_weekdays']} |" for r in daily)
    lines += ["", f"Recorded options subgroup/slippage cells: {len(cells)}; "
              f"missing exposure cells: {sum(r['evidence']=='missing_exposure' for r in cells)}.",
              "", "| Split | Cohort | Group | Dimension | Bucket | Slip % | Priced n | Modeled net INR | Evidence |",
              "|---|---|---|---|---|---:|---:|---:|---|"]
    for row in cells:
        net = "Unavailable" if row["net_inr"] is None else f"{row['net_inr']:.2f}"
        lines.append(f"| {row['split']} | {row['cohort']} | {row['group']} | {row['dimension']} | "
                     f"{row['bucket']} | {row['slippage_pct_per_side']} | {row['priced_closed']} | {net} | {row['evidence']} |")
    lines += ["", f"Swing exit/liquidity study cells: {len(swing)}; verified equity net unavailable.",
              "Prospective journal coverage unavailable to this public report; actual 10 sessions and 20 priced closes"
              " plus positive day-block lower bound at every slippage remain mandatory.", ""]
    lines.extend(f"- {line}" for line in evidence["limitations"])
    return "\n".join(lines)
