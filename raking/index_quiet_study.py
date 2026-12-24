"""Offline spot-price opening-range diagnostics, not a strategy replay."""
from __future__ import annotations

import argparse
from datetime import date
import hashlib
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

INDEXES = ("NIFTY", "BANKNIFTY", "SENSEX")
TRAIN_START = date(2026, 11, 16)
TRAIN_END = date(2026, 12, 10)
HELDOUT_START = date(2026, 12, 11)
THRESHOLDS = (0.35, 0.43, 0.50)
HOURS = tuple(f"{h:02d}:{m:02d}" for h in range(9, 16) for m in range(0, 60, 5)
              if "09:15" <= f"{h:02d}:{m:02d}" < "15:30")
WINDOWS = (("OR15", 3, 9), ("OR30", 6, 15))
PRICE = ["open", "high", "low", "close"]


def split(day: date) -> str | None:
    """Return the frozen study split, never retune on the holdout."""
    if TRAIN_START <= day <= TRAIN_END:
        return "train"
    if day >= HELDOUT_START:
        return "heldout"
    return None


def _window(day, n_or, n_total):
    """Use only bars known at each respective candle close."""
    morning = day.iloc[:n_total]
    if tuple(morning["hm"]) != HOURS[:n_total] or not morning["valid"].all():
        return None, None, None
    opening = morning.iloc[:n_or]
    hi, lo = opening.high.max(), opening.low.min()
    closes = morning.close.tolist()
    any_break = any_aligned = unknown_alignment = False
    for i in range(n_or, n_total):
        for up in (True, False):
            outside = [value > hi if up else value < lo for value in closes[:i + 1]]
            inside = [j for j, value in enumerate(outside) if not value]
            if not outside[-1] or not inside or i - inside[-1] > 3:
                continue
            any_break = True
            row = morning.iloc[i]
            if not np.isfinite(row.ema20) or not np.isfinite(row.ema50):
                unknown_alignment = True
            elif (row.ema20 > row.ema50) if up else (row.ema20 < row.ema50):
                any_aligned = True
    return float(hi - lo), any_break, (None if unknown_alignment and not any_aligned else any_aligned)


def analyze(frame: pd.DataFrame) -> list[dict[str, Any]]:
    """Return per-observed-index-day diagnostics using prior complete session ATR."""
    required = {"ts", "name", *PRICE}
    if not required.issubset(frame.columns):
        raise ValueError("missing index research columns")
    frame = frame.loc[frame.name.isin(INDEXES), list(required)].copy()
    frame["ts"] = pd.to_datetime(frame["ts"], format="%Y-%m-%d %H:%M", errors="raise")
    frame["day"] = frame.ts.dt.date
    frame["hm"] = frame.ts.dt.strftime("%H:%M")
    frame[PRICE] = frame[PRICE].apply(pd.to_numeric, errors="coerce")
    frame["valid"] = (np.isfinite(frame[PRICE]).all(axis=1) & (frame[PRICE] > 0).all(axis=1)
                      & (frame.high >= frame[["open", "close", "low"]].max(axis=1))
                      & (frame.low <= frame[["open", "close", "high"]].min(axis=1))
                      & ~frame.duplicated(["name", "ts"], keep=False))
    rows = []
    for name in INDEXES:
        d = frame.loc[frame.name == name].sort_values("ts").copy()
        # Spot EMA uses only known, valid standard-session bars in timestamp order.
        close = d.close.where(d.valid & d.hm.isin(HOURS))
        d["ema20"] = close.ewm(span=20, adjust=False, min_periods=50, ignore_na=True).mean()
        d["ema50"] = close.ewm(span=50, adjust=False, min_periods=50, ignore_na=True).mean()
        # Full standard-session bars only. An incomplete observed session
        # invalidates the strict prior-window estimate; never forward-fill.
        daily = []
        for day, bars in d.groupby("day", sort=True):
            complete = tuple(bars.hm) == HOURS and bool(bars.valid.all())
            prior = daily[-15:]
            atr = None
            if len(prior) == 15 and all(item is not None for item in prior):
                tr = [max(h-l, abs(h-prev[2]), abs(l-prev[2]))
                      for prev, (h,l,_) in zip(prior[:-1], prior[1:])]
                mean = float(np.mean(tr))
                atr = mean if mean > 0 and np.isfinite(mean) else None
            for label, n_or, n_total in WINDOWS:
                if split(day) is None:
                    continue
                width, brk, aligned = _window(bars, n_or, n_total)
                # Opening range is separately observable even when later
                # morning coverage is missing. Never require future bars.
                opening = bars.iloc[:n_or]
                if tuple(opening.hm) == HOURS[:n_or] and opening.valid.all():
                    width = float(opening.high.max() - opening.low.min())
                ratio = width / atr if atr is not None and width is not None else None
                rows.append({"name": name, "day": day, "split": split(day), "window": label,
                             "complete_session": complete, "atr": atr, "width": width,
                             "ratio": ratio, "price_break": brk, "ema_break": aligned})
            daily.append((float(bars.high.max()), float(bars.low.min()), float(bars.close.iloc[-1])) if complete else None)
    return rows


def aggregate(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate only observed, known conditions, never zero-fill missing data."""
    cells = []
    for phase in ("train", "heldout"):
        for name in INDEXES:
            for window, _, _ in WINDOWS:
                sample = [r for r in rows if r["split"] == phase and r["name"] == name and r["window"] == window]
                for threshold in THRESHOLDS:
                    priced = [r for r in sample if r["ratio"] is not None]
                    morning = [r for r in sample if r["price_break"] is not None]
                    joint = [r for r in priced if r["price_break"] is not None]
                    ema_known = [r for r in morning if r["ema_break"] is not None]
                    kept = [r for r in joint if r["ratio"] >= threshold or math.isclose(r["ratio"], threshold, rel_tol=0.0, abs_tol=1e-12)]
                    cells.append({"split": phase, "index": name, "window": window, "threshold": threshold,
                                  "observed": len(sample), "full_session": sum(r["complete_session"] for r in sample),
                                  "or_atr_known": len(priced), "below_threshold": sum(r["ratio"] < threshold and not math.isclose(r["ratio"], threshold, rel_tol=0.0, abs_tol=1e-12) for r in priced) if priced else None,
                                  "morning_known": len(morning), "price_break_days": sum(r["price_break"] for r in morning) if morning else None,
                                  "ema_known": len(ema_known), "ema_break_days": sum(r["ema_break"] for r in ema_known) if ema_known else None,
                                  "joint_known": len(joint), "passing_width": len(kept) if joint else None,
                                  "passing_width_price_break_days": sum(r["price_break"] for r in kept) if joint else None,
                                  "passing_width_ema_break_days": sum(r["ema_break"] for r in kept) if joint and all(r["ema_break"] is not None for r in kept) else None})
    return cells


def write_reports(source: Path, output_dir: Path) -> list[dict[str, Any]]:
    """Write deterministic descriptive CSV and Markdown from a local archive."""
    frame = pd.read_csv(source)
    rows = analyze(frame)
    cells = aggregate(rows)
    output_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(cells).to_csv(output_dir / "index-quiet-days.csv", index=False)
    latest = frame.loc[frame.name.isin(INDEXES), "ts"].max()
    date_range = f"{frame.loc[frame.name.isin(INDEXES), 'ts'].min()} – {latest}"
    lines = [
        "# Index quiet-day price diagnostics (WP-C5 supplemental)",
        "",
        f"Source: committed spot index OHLC archive, {date_range} IST (bar starts). SHA-256: `{hashlib.sha256(source.read_bytes()).hexdigest()}`.",
        "The frozen train window is 2026-11-16 through 2026-12-10; held-out begins 2026-12-11. No observed session is synthesized. No held-out data if the archive ends before the boundary.",
        "",
        "## Method and coverage",
        "",
        "- Spot index 5-minute OHLC only (not the actual futures/OI/volume scanner inputs). Require exact valid opening bars, unique timestamps, positive finite OHLC. Full standard-day coverage means 75 bars 09:15–15:25. Prior daily ATR(14) uses 14 true ranges from the previous 15 **complete observed standard sessions**, never the evaluation day. If any of the prior 15 observed sessions is incomplete, ATR is unavailable. Missing entirely unobserved sessions cannot be detected from this archive alone; these are not independently verified exchange daily candles.",
        "- OR15: 09:15–09:30 opening range, evaluate closed candles 09:35–10:00. OR30 shadow: 09:15–09:45 range, closed candles 09:50–10:30. Price break means a close beyond OR high/low with last inside within 3 candles. EMA alignment uses spot EMA20/50 on known previous/current closed bars (50-bar warmup); no future bars. The width ratio is opening range width / prior ATR, compared at full precision (only floating-point equality tolerance of 1e-12), not rounded to match a displayed label. Below threshold is a **quiet-opening-range proxy**, not an observed no-signal session.",
        "- Compare fixed 0.35, 0.43 (existing configured threshold), 0.50. No selection or tuning. Each cell counts index-days with known evidence, not independent trades. An unknown ratio remains unavailable; an absent day is not a zero.",
        "- Morning completeness is separate from full-day coverage; the ratio itself uses only the opening bars, and price-break diagnostics require only the specified morning window. Missing or conflicting data never establishes no signal. EMA is a spot proxy, not volume-weighted VWAP or the higher-timeframe futures filter.",
        "",
        "| Split | Index | Window | Threshold | Observed days | OR/ATR known | Below width | Morning known | Price break days | EMA known | EMA-aligned break days | Joint known | Width passes | Width + price break | Width + EMA break |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for cell in cells:
        vals = [cell[k] for k in ("split","index","window","threshold","observed","or_atr_known","below_threshold",
                "morning_known","price_break_days","ema_known","ema_break_days","joint_known","passing_width",
                "passing_width_price_break_days","passing_width_ema_break_days")]
        lines.append("| " + " | ".join("unavailable" if v is None else str(v) for v in vals) + " |")
    train = [c for c in cells if c["split"] == "train" and c["window"] == "OR15" and c["threshold"] == 0.43]
    summary = "; ".join(f"{c['index']}: {c['observed']} observed, {c['or_atr_known']} valid ratio, {c['below_threshold']} below 0.43, {c['price_break_days']} price-break and {c['ema_break_days']} EMA-aligned break days" for c in train)
    lines += ["", "## Interpretation and decision", "", summary + ". The archive has no held-out observations; strict ATR coverage is limited by incomplete prior observed sessions.", "",
              "These diagnostics cannot determine why the live scanner did or did not produce any signal. The archive lacks futures volume, genuine VWAP, option-chain OI and timestamped executable ATM/expiry premiums. The separate historical candidate-feature and modeled-premium archives are not actual attempts or verified fills. No strategy trades, net INR/R, PF, win rate, equity curve, CI or evidence of positive edge have been computed here. No valid held-out strategy test is established. The exact live threshold, EMA/VWAP, position and alert rules remain unchanged. Prospective complete-session, dated lot/cost and independent price/source evidence must be gathered separately before any reviewed promotion.",
              "", "CSV: [index-quiet-days.csv](index-quiet-days.csv). Existing recorded options evidence: [master-options.md](master-options.md). Prospective preregistration: [shadow-protocol.md](shadow-protocol.md).", ""]
    (output_dir / "index-quiet-days.md").write_text("\n".join(lines), encoding="utf-8")
    return cells


def main(argv: list[str] | None = None) -> None:
    """Run the offline study from an explicitly named local archive."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("data/idxbars_research.csv.gz"))
    parser.add_argument("--output-dir", type=Path, default=Path("docs/research"))
    args = parser.parse_args(argv)
    write_reports(args.source, args.output_dir)


if __name__ == "__main__":
    main()
