"""Offline WP-C6 swing shadow study. No broker, Telegram, or live state writes."""
from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

TRAIN_START, TRAIN_END = "2026-11-16", "2026-12-10"
TEST_START = "2026-12-11"
QTY = 10
# Existing swing simulator's fixed 0.30% ROUND-TRIP assumption is a proxy,
# not a verified equity-delivery fee tariff or a value from raking.costs.
PROXY_PER_SIDE = 0.0015
MIN_SAMPLE = 20
SLIPPAGES = (0.0, 0.005, 0.01)
FIELDS = ("open", "high", "low", "close", "volume")


@dataclass(frozen=True)
class Variant:
    name: str
    min_turnover_cr: int = 10
    require_trend: bool = False
    hold: int = 10


VARIANTS = (
    Variant("shadow_baseline_wide"),
    Variant("shadow_trend50"),
    Variant("shadow_liquidity25", min_turnover_cr=25),
    Variant("shadow_hold5", hold=5),
)
# Hold variants are fixed before evaluating either window. No tuning on the holdout.


def load_panel(path: Path) -> tuple[dict[str, pd.DataFrame], str, int]:
    """Load archived observations only. Quarantine invalid/conflicting rows."""
    raw = pd.read_csv(path, usecols=["date", "sym", *FIELDS], dtype={"date": str, "sym": str})
    raw = raw.drop_duplicates()
    for name in FIELDS:
        raw[name] = pd.to_numeric(raw[name], errors="coerce")
    dates = pd.to_datetime(raw["date"], format="%Y-%m-%d", errors="coerce")
    finite = np.isfinite(raw[list(FIELDS)]).all(axis=1)
    valid = (dates.notna() & raw["sym"].notna() & finite
             & raw[list(FIELDS[:4])].gt(0).all(axis=1) & raw["volume"].ge(0)
             & raw["high"].ge(raw[["open", "close", "low"]].max(axis=1))
             & raw["low"].le(raw[["open", "close", "high"]].min(axis=1))
             & ~raw.duplicated(["date", "sym"], keep=False))
    rejected = int((~valid).sum())
    raw = raw.loc[valid]
    # Nifty provides observed session dates; stock dates outside these sessions
    # are not guessed or patched. Restrict study to captured dates.
    market = raw.loc[raw["sym"].eq("NIFTY50"), "date"]
    if market.empty:
        raise ValueError("archive has no observable NSE session benchmark")
    days = pd.Index(sorted(market.unique()), name="date")
    as_of = str(days[-1])
    names = sorted(raw.loc[~raw["sym"].eq("NIFTY50"), "sym"].unique())
    stock = raw.loc[raw["sym"].isin(names)]
    panel = {f: stock.pivot(index="date", columns="sym", values=f).reindex(index=days, columns=names)
             for f in FIELDS}
    return panel, as_of, rejected


def features(panel: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Signal-date-only indicators equivalent to frozen pullback inputs."""
    c, h, low, vol = (panel[k] for k in ("close", "high", "low", "volume"))
    sma50, sma200 = c.rolling(50).mean(), c.rolling(200).mean()
    turn = (c * vol).rolling(20).mean() / 1e7
    # Live load screens the most recent 260 daily stock observations and needs
    # >220 observed days; approximate on benchmark session calendar, no ffill.
    mature = (c * vol).rolling(260, min_periods=221).mean() >= 1e8
    ch = c.diff()
    up = ch.clip(lower=0).ewm(alpha=0.5, adjust=False).mean()
    down = (-ch.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean()
    rsi = 100 - 100 / (1 + up / down.replace(0, np.nan))
    raw_tr = np.fmax(np.fmax((h - low).values, (h - c.shift()).abs().values),
                     (low - c.shift()).abs().values)
    atr = pd.DataFrame(raw_tr, index=c.index, columns=c.columns).rolling(14).mean()
    momentum = c / c.shift(126) - 1
    # Widened >=10 cr universe; rank at signal date only, including all
    # eligible shares regardless of shadow variant under test.
    liquid = mature & turn.ge(10) & c.ge(50)
    ranked = momentum.where(liquid).rank(axis=1, pct=True).ge(0.7)
    base = (liquid & ranked & c.gt(sma200) & rsi.lt(2.0) & vol.gt(0)
            & atr.gt(0) & (atr / c * 100).le(8.0)
            & (c * 0.98 - 6 * atr).gt(0)).fillna(False)
    return {"base": base, "turn": turn, "trend": c.gt(sma50) & sma50.gt(sma200),
            "atr": atr, "rsi": rsi}


@dataclass(frozen=True)
class Outcome:
    signal_day: str
    symbol: str
    status: str
    busy_until: str
    entry: float | None = None
    exit: float | None = None
    exit_day: str | None = None
    risk: float | None = None


def observed_bar(panel: dict[str, pd.DataFrame], i: int, j: int) -> tuple[float, float, float, float] | None:
    """Return complete OHLC only, with positive actual trading volume."""
    values = tuple(float(panel[name].iat[i, j]) for name in FIELDS)
    if not all(np.isfinite(values)) or values[-1] <= 0:
        return None
    return values[:4]


def simulate_signal(panel: dict[str, pd.DataFrame], i: int, j: int, atr: float,
                    stop_at: int, hold: int) -> Outcome:
    """Next-session limit; conservative same-bar stop; censor missing evidence.

    Split boundary is strictly respected including entry, exit and censoring.
    No later bars are read when a signal's admissible window ends.
    """
    index = panel["close"].index
    symbol = str(panel["close"].columns[j])
    signal_day, end_day = str(index[i]), str(index[stop_at])
    if i + 1 > stop_at:
        return Outcome(signal_day, symbol, "entry_censored", end_day)
    lim = round(float(panel["close"].iat[i, j]) * 0.98, 2)
    sl, tp = round(lim - 6 * atr, 2), round(lim + 2 * atr, 2)
    if not 0 < sl < lim < tp:
        return Outcome(signal_day, symbol, "invalid_levels", signal_day)
    e = i + 1
    entry_day = str(index[e])
    bar = observed_bar(panel, e, j)
    if bar is None:
        return Outcome(signal_day, symbol, "entry_unobserved", entry_day)
    opening, _high, low, _close = bar
    if low > lim:
        return Outcome(signal_day, symbol, "not_filled", entry_day)
    entry = min(opening, lim)
    # A gap through both entry and stop has unknown execution; no favorable
    # stop-level exit is imputed above the actual open.
    risk = entry - sl
    if risk <= 0:
        return Outcome(signal_day, symbol, "gap_entry_unverified", end_day)
    if low <= sl:
        return Outcome(signal_day, symbol, "SL_same_day", entry_day, entry, sl, entry_day, risk)
    for k in range(e + 1, min(e + hold, stop_at) + 1):
        d = str(index[k])
        bar = observed_bar(panel, k, j)
        if bar is None:
            # A missing bar could conceal a stop or target. Do not carry
            # prices forward or select later favorable exits.
            return Outcome(signal_day, symbol, "exit_unobserved", end_day, entry=entry, risk=risk)
        op, hi, lo, cl = bar
        if op <= sl:
            xp, reason = op, "SL_gap"
        elif lo <= sl:
            xp, reason = sl, "SL"
        elif op >= tp:
            xp, reason = op, "TP_gap"
        elif hi >= tp:
            xp, reason = tp, "TP"
        elif k == e + hold:
            xp, reason = cl, "TIME"
        else:
            continue
        return Outcome(signal_day, symbol, reason, d, entry, xp, d, risk)
    return Outcome(signal_day, symbol, "exit_censored", end_day, entry=entry, risk=risk)


def run_variant(panel: dict[str, pd.DataFrame], feat: dict[str, pd.DataFrame],
                variant: Variant, start: str, end: str) -> tuple[list[Outcome], int, int]:
    """Independent splits with one pending/open trade per symbol; no capital cap."""
    dates = panel["close"].index
    indices = np.flatnonzero((dates >= start) & (dates <= end))
    if not len(indices):
        return [], 0, 0
    mask = feat["base"] & feat["turn"].ge(variant.min_turnover_cr)
    if variant.require_trend:
        mask = mask & feat["trend"]
    busy: dict[int, str] = {}
    outcomes: list[Outcome] = []
    eligible_count, busy_count = 0, 0
    stop_at = int(indices[-1])
    for raw_i in indices:
        i = int(raw_i)
        signal_day = str(dates[i])
        for raw_j in np.flatnonzero(mask.iloc[i].to_numpy()):
            j = int(raw_j)
            eligible_count += 1
            if busy.get(j, "") > signal_day:
                busy_count += 1
                continue
            outcome = simulate_signal(panel, i, j, float(feat["atr"].iat[i, j]),
                                      stop_at, variant.hold)
            busy[j] = outcome.busy_until
            outcomes.append(outcome)
    return outcomes, eligible_count, busy_count


def economics(outcome: Outcome, slip: float) -> tuple[float, float, float, float]:
    """Return gross INR (after modeled slippage), proxy INR and their R values."""
    if outcome.entry is None or outcome.exit is None or not outcome.risk or outcome.risk <= 0:
        raise ValueError("outcome lacks complete observed execution-model inputs")
    buy, sell = outcome.entry * (1 + slip), outcome.exit * (1 - slip)
    gross = (sell - buy) * QTY
    proxy = gross - (buy + sell) * QTY * PROXY_PER_SIDE
    return gross, proxy, gross / (outcome.risk * QTY), proxy / (outcome.risk * QTY)


def day_block_ci(values: list[tuple[str, float]], *, iterations: int = 2000) -> tuple[float | None, float | None]:
    """Resample whole signal days, preserving within-day trade clustering."""
    groups: dict[str, list[float]] = {}
    for day, value in values:
        groups.setdefault(day, []).append(value)
    if len(values) < MIN_SAMPLE or len(groups) < 2:
        return None, None
    totals = np.array([sum(groups[d]) for d in sorted(groups)])
    counts = np.array([len(groups[d]) for d in sorted(groups)])
    rng = np.random.default_rng(11806)
    sampled = rng.integers(len(groups), size=(iterations, len(groups)))
    means = totals[sampled].sum(axis=1) / counts[sampled].sum(axis=1)
    lo, hi = np.quantile(means, [0.025, 0.975])
    return float(lo), float(hi)


def profit_factor(values: list[float]) -> float | None:
    """Return the gain/loss ratio, or unavailable without observed losses."""
    loss = -sum(v for v in values if v < 0)
    return sum(v for v in values if v > 0) / loss if loss else None


def realized_drawdown(outcomes: list[Outcome], values: list[float]) -> float:
    """Realized day-end rupee drawdown, NOT mark-to-market portfolio drawdown."""
    by_day: dict[str, float] = {}
    for o, value in zip(outcomes, values):
        day = str(o.exit_day)
        by_day[day] = by_day.get(day, 0.0) + value
    equity = peak = drawdown = 0.0
    for day in sorted(by_day):
        equity += by_day[day]
        peak = max(peak, equity)
        drawdown = min(drawdown, equity - peak)
    return drawdown


def cell(outcomes: list[Outcome], eligible: int, busy: int, split: str,
         variant: Variant, slip: float, as_of: str) -> dict:
    """Summarize one frozen swing cohort and slippage assumption."""
    closed = [o for o in outcomes if o.exit is not None]
    unresolved = [o for o in outcomes if o.status in {
        "entry_censored", "entry_unobserved", "gap_entry_unverified",
        "exit_censored", "exit_unobserved", "invalid_levels",
    }]
    n = len(closed)
    enough = n >= MIN_SAMPLE
    vals = [economics(o, slip) for o in closed]
    gross = [v[0] for v in vals]
    proxy = [v[1] for v in vals]
    gross_r = [v[2] for v in vals]
    proxy_r = [v[3] for v in vals]
    lo, hi = day_block_ci(list(zip((o.signal_day for o in closed), proxy_r)))
    gross_lo, gross_hi = day_block_ci(list(zip((o.signal_day for o in closed), gross_r)))
    row = {
        "split": split, "variant": variant.name, "source_as_of": as_of,
        "slippage_pct_per_side": slip * 100, "eligible_signals": eligible,
        "busy_excluded": busy, "attempted": len(outcomes), "closed": n,
        "not_filled": sum(o.status == "not_filled" for o in outcomes),
        "unresolved": len(unresolved), "signal_days_closed": len({o.signal_day for o in closed}),
        "sample_status": "descriptive_only" if enough else "insufficient_data",
        # Real verified dated equity costs do not exist in current cost module.
        "verified_net_inr": None, "verified_net_r": None, "verified_net_pf": None,
        "verified_net_win_pct": None, "verified_net_drawdown": None,
        "gross_inr_after_slippage": sum(gross) if n else None,
        "gross_mean_r": float(np.mean(gross_r)) if enough else None,
        "gross_pf": profit_factor(gross) if enough else None,
        "gross_win_pct": sum(v > 0 for v in gross) / n * 100 if enough else None,
        "gross_realized_dd_inr": realized_drawdown(closed, gross) if enough else None,
        "gross_mean_r_ci_low": gross_lo, "gross_mean_r_ci_high": gross_hi,
        "legacy_cost_proxy_inr": sum(proxy) if n else None,
        "legacy_cost_proxy_mean_r": float(np.mean(proxy_r)) if enough else None,
        "legacy_cost_proxy_pf": profit_factor(proxy) if enough else None,
        "legacy_cost_proxy_win_pct": sum(v > 0 for v in proxy) / n * 100 if enough else None,
        "legacy_cost_proxy_realized_dd_inr": realized_drawdown(closed, proxy) if enough else None,
        "proxy_mean_r_ci_low": lo, "proxy_mean_r_ci_high": hi,
        "promotion": "shadow_only_no_verified_costs_or_universe",
    }
    return row


def live_audit(data_dir: Path) -> list[str]:
    """Audit only public aggregate record counts; never expose contract keys."""
    try:
        state = json.loads((data_dir / "pullback_signals.json").read_text(encoding="utf-8"))
        groups = {k: state[k] for k in ("pending", "open", "closed")}
        if not all(isinstance(rows, list) for rows in groups.values()):
            return ["- Swing record audit unavailable: unexpected state structure."]
    except (OSError, ValueError, TypeError, KeyError):
        return ["- Swing record audit unavailable: source missing or malformed."]
    lines = [
        f"- Stored state: {len(groups['pending'])} pending, {len(groups['open'])} open, {len(groups['closed'])} closed records as of {state.get('last_bar', 'unknown')}.",
        "- These observed records are a separate paper-record audit, not added to the simulated archive cohort.",
    ]
    try:
        with (data_dir / "swing_events.csv").open(encoding="utf-8") as file:
            events = list(csv.DictReader(file))
        count = lambda label: sum(e.get("event") == label for e in events)
        dates = [e["date"] for e in events if e.get("date")]
        if dates:
            lines.append(f"- Event archive {min(dates)}–{max(dates)}: {count('SIGNAL')} SIGNAL, {count('BOUGHT')} BOUGHT, {count('NOT FILLED')} NOT FILLED. Logs are not exhaustive before their start date.")
    except (OSError, ValueError, TypeError):
        lines.append("- Event archive unavailable.")
    lines.append("- Record/event logs do not store daily pre-entry turnover, SMA50/200 or complete price paths. They cannot independently establish trend/hold counterfactuals. The 19 Dec universe widening is later than the daily archive endpoint; this is a retrospective fixed-rule shadow, not a reconstruction of then-live settings.")
    return lines


def generate(data_dir: Path, output_dir: Path) -> list[dict]:
    """Generate deterministic reports using the committed OHLCV archive only."""
    panel, as_of, rejected = load_panel(data_dir / "swingbars_research.csv.gz")
    feat = features(panel)
    rows = []
    for split, start, end in (("train", TRAIN_START, TRAIN_END), ("holdout", TEST_START, as_of)):
        for variant in VARIANTS:
            outcomes, eligible, busy = run_variant(panel, feat, variant, start, end)
            rows.extend(cell(outcomes, eligible, busy, split, variant, slip, as_of) for slip in SLIPPAGES)
    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / "master-swing.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: f"{v:.6f}" if isinstance(v, float) else "" if v is None else v
                             for k, v in row.items()})
    lines = [
        "# WP-C6 swing shadow study", "",
        f"- Committed daily archive as of **{as_of}**; {rejected:,} malformed/conflicting rows excluded.",
        f"- Fixed train {TRAIN_START}–{TRAIN_END}; independent held-out {TEST_START}–{as_of}.",
        "- No future bar may cross a split boundary; pending/open/unknown trades are censored, not assumed closed.",
        "- No point-in-time constituent history: archive selected current-listed shares on full-history average turnover; survivorship and selection bias remain. Historical scores are descriptive only.",
        "- Frozen wide baseline: 10 cr trailing 20-day turnover, price ≥ ₹50, positive signal-day volume, current-universe maturity proxy ≥221 bars and ≥10 cr rolling up to 260 sessions, above SMA200, top 30% 126-session momentum, RSI2 < 2, ATR% ≤8. All indicators use signal-date information only.",
        "- Fixed shadows (no alert or live code): trend above SMA50 with SMA50>SMA200, turnover ≥25 cr, or 5-day time exit; one pending/open per symbol and no capital cap. Entry limit 2% below close next session, 6 ATR stop, 2 ATR target, baseline time exit 10 observed sessions after entry. Gap through entry and stop remains unverified; same-day stop wins, no same-day target assumption.",
        "- Daily candles do not verify actual intraday execution or spread; missing/zero-volume entry or exit bars are unresolved; no forward fill.",
        "- 10 shares; slippage 0/0.5/1% **per side**, adverse both directions. Existing swing COST=0.003 is only a hypothetical 0.15% per-side turnover deduction. raking.costs supports options/futures, not dated equity delivery charges; verified net P&L, net PF/win/drawdown are unavailable. No option-leg prices studied.",
        "- Proxy R uses initial observed entry minus frozen stop; count, unresolved and not-filled are separate. Rate/PF/CI/drawdown withheld below 20 closed; CI resamples 2,000 whole signal-day blocks, not independent trade rows. Day clusters still share overlapping holdings. Drawdown is realized exit-day rupees, not mark-to-market.",
        "", "## Baseline slippage 0% and variants (legacy cost proxy only)", "",
        "| Split | Variant | Eligible | Busy | Attempts | Closed | Not filled | Unresolved | Gross ₹ | Legacy proxy ₹ | Proxy mean R / 95% CI |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    def money(v):
        return "N/A" if v is None else f"{v:,.2f}"
    for r in rows:
        if r["slippage_pct_per_side"] != 0:
            continue
        ci = ("insufficient data" if r["legacy_cost_proxy_mean_r"] is None else
              f"{r['legacy_cost_proxy_mean_r']:+.3f} R" +
              (f" [{r['proxy_mean_r_ci_low']:+.3f}, {r['proxy_mean_r_ci_high']:+.3f}]" if r["proxy_mean_r_ci_low"] is not None else " (CI unavailable)"))
        lines.append(f"| {r['split']} | {r['variant']} | {r['eligible_signals']} | {r['busy_excluded']} | {r['attempted']} | {r['closed']} | {r['not_filled']} | {r['unresolved']} | {money(r['gross_inr_after_slippage'])} | {money(r['legacy_cost_proxy_inr'])} | {ci} |")
    lines += ["", "Full slippage sensitivities and coverage: [master-swing.csv](master-swing.csv).",
              "", "## Separate stored-record audit", "", *live_audit(data_dir),
              "", "## Decision", "", "**Shadow only.** Missing complete held-out follow-up, a point-in-time universe, executable fill evidence and verified dated equity costs preclude promotion. Preserve the widened universe and the existing Strong-only RSI2<2 Telegram rule. No strategy changes are proposed or applied.", ""]
    (output_dir / "master-swing.md").write_text("\n".join(lines), encoding="utf-8")
    return rows


def main() -> int:
    """Generate deterministic offline swing study reports from the local archive."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--output-dir", type=Path, default=Path("docs/research"))
    args = parser.parse_args()
    generate(args.data_dir, args.output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
