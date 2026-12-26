"""Index-futures strategy research (issue #165, brief #164). Research only.

Underlying-proxy model: cached intraday index bars are resampled to daily
bars; there are no contract-wise futures bars in the repo, so fills are
next-day-open index levels plus futures charges/slippage/roll allowance.
These are NOT traded futures fills and basis is unverifiable from cache.

Pre-registered in issue #165 comment 8090262020 before results: signal on
day T close (data to T only), entry T+1 open, holds 2/3/5/10 trading days
(entry day = day 1), 2xATR14 stop, R = net points / stop distance points,
futures charges via raking.costs.fut_charges_detail, slippage 0.02%/0.05%
per side, roll allowance across a month-end expiry, walk-forward train
2022-2024 / test 2025-2026, month-block bootstrap 95%, every candidate
reported including failures. Pass bar: test net bootstrap lower bound > 0
under conservative (0.05%) costs; otherwise shadow/drop. Paper only.
"""
from __future__ import annotations

import csv
import gzip
import math
import random
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from raking.costs import fut_charges_detail

SYMBOLS = ("NIFTY", "BANKNIFTY", "SENSEX")
HOLDS = (2, 3, 5, 10)
# Fixed-lot SENSITIVITY for rupee reporting across all years. Dated lot
# history in raking.costs covers only 2026+ (NIFTY 65, BANKNIFTY 30,
# SENSEX 20); applying these to earlier years is a labelled sensitivity,
# never a claim about the lot that actually traded then.
LOT_SENSITIVITY = {"NIFTY": 65, "BANKNIFTY": 30, "SENSEX": 20}
MARGIN_RATE = 0.12  # approximate SPAN+ELM sensitivity, not verified margin
ROLL_ALLOWANCE = 0.0002  # fraction of entry level, plus roll-leg charges
DATA = Path(__file__).parent / "data" / "idxbars_research.csv.gz"
OUT = Path(__file__).parent / "data" / "futures_research.txt"


@dataclass(frozen=True)
class Bar:
    day: date
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True)
class Trade:
    symbol: str
    candidate: str
    direction: str  # "long" | "short"
    hold: int
    entry_day: date
    exit_day: date
    entry: float
    exit: float
    stop_distance: float
    gross_points: float
    net_points: float  # conservative 0.05% slippage + roll allowance
    net_points_base: float  # 0.02% slippage + roll allowance
    net_rupees: float  # conservative, fixed-lot sensitivity
    margin_rupees: float  # approximate sensitivity
    rolled: bool

    @property
    def r_multiple(self) -> float:
        return self.net_points / self.stop_distance


def load_daily(path: Path = DATA) -> dict[str, list[Bar]]:
    """Resample cached intraday index bars to daily OHLC per symbol."""
    acc: dict[tuple[str, date], list[float]] = {}
    with gzip.open(path, "rt", newline="") as fh:
        for row in csv.DictReader(fh):
            name = row["name"].strip().upper()
            if name not in SYMBOLS:
                continue
            day = date.fromisoformat(row["ts"][:10])
            o, h, lo, c = (float(row[k]) for k in ("open", "high", "low", "close"))
            cur = acc.get((name, day))
            if cur is None:
                acc[(name, day)] = [o, h, lo, c]
            else:
                cur[1] = max(cur[1], h)
                cur[2] = min(cur[2], lo)
                cur[3] = c
    out: dict[str, list[Bar]] = {s: [] for s in SYMBOLS}
    for (name, day), (o, h, lo, c) in sorted(acc.items()):
        if min(o, h, lo, c) > 0 and h >= max(o, c) and lo <= min(o, c):
            out[name].append(Bar(day, o, h, lo, c))
    return out


def ema_series(values: list[float], span: int) -> list[float]:
    k = 2.0 / (span + 1)
    out, cur = [], values[0]
    for v in values:
        cur = v if not out else cur + k * (v - cur)
        out.append(cur)
    return out


def atr14(bars: list[Bar], i: int) -> float | None:
    if i < 14:
        return None
    trs = []
    for j in range(i - 13, i + 1):
        b, prev = bars[j], bars[j - 1]
        trs.append(max(b.high - b.low, abs(b.high - prev.close),
                       abs(b.low - prev.close)))
    return statistics.fmean(trs)


def rsi2(bars: list[Bar], i: int) -> float | None:
    if i < 2:
        return None
    gains = losses = 0.0
    for j in (i - 1, i):
        d = bars[j].close - bars[j - 1].close
        gains += max(d, 0.0)
        losses += max(-d, 0.0)
    if losses == 0:
        return 100.0 if gains > 0 else 50.0
    return 100.0 - 100.0 / (1.0 + (gains / 2) / (losses / 2))


def signals(bars: list[Bar], i: int) -> dict[str, str]:
    """Candidate -> direction for a signal on close of bar i (causal)."""
    if i < 50:
        return {}
    closes = [b.close for b in bars[: i + 1]]
    ema20 = ema_series(closes, 20)[-1]
    ema50 = ema_series(closes, 50)[-1]
    close, rsi = bars[i].close, rsi2(bars, i)
    out: dict[str, str] = {}
    if rsi is not None:
        if close > ema50 and rsi < 10:
            out["A_rsi2_pullback"] = "long"
        elif close < ema50 and rsi > 90:
            out["A_rsi2_pullback"] = "short"
    prior = bars[i - 20 : i]
    if close > max(b.high for b in prior):
        out["B_breakout20"] = "long"
    elif close < min(b.low for b in prior):
        out["B_breakout20"] = "short"
    for cand in list(out):
        d = out[cand]
        if (d == "long" and ema20 > ema50) or (d == "short" and ema20 < ema50):
            out[cand + "+C_ema"] = d
    return out


def last_thursday(year: int, month: int) -> date:
    d = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    while d.weekday() != 3:
        d -= timedelta(days=1)
    return d


def crosses_expiry(entry_day: date, exit_day: date) -> bool:
    """True if a month-end (last-Thursday) expiry falls in (entry, exit]."""
    y, m = entry_day.year, entry_day.month
    while (y, m) <= (exit_day.year, exit_day.month):
        if entry_day < last_thursday(y, m) <= exit_day:
            return True
        y, m = y + (m == 12), m % 12 + 1
    return False


def simulate(symbol: str, bars: list[Bar], candidate: str, direction: str,
             hold: int, sig_i: int) -> Trade | None:
    atr = atr14(bars, sig_i)
    entry_i = sig_i + 1
    exit_i = entry_i + hold - 1
    if atr is None or atr <= 0 or exit_i >= len(bars):
        return None
    entry = bars[entry_i].open
    stop_dist = 2.0 * atr
    long = direction == "long"
    stop = entry - stop_dist if long else entry + stop_dist
    exit_price, exit_day = bars[exit_i].close, bars[exit_i].day
    for j in range(entry_i, exit_i + 1):
        b = bars[j]
        if long and b.open <= stop:
            exit_price, exit_day = b.open, b.day
            break
        if not long and b.open >= stop:
            exit_price, exit_day = b.open, b.day
            break
        if long and b.low <= stop:
            exit_price, exit_day = stop, b.day
            break
        if not long and b.high >= stop:
            exit_price, exit_day = stop, b.day
            break
    gross = (exit_price - entry) if long else (entry - exit_price)
    lot = LOT_SENSITIVITY[symbol]
    buy, sell = (entry, exit_price) if long else (exit_price, entry)
    charges = fut_charges_detail(buy, sell, lot, bars[entry_i].day)["total"]
    rolled = crosses_expiry(bars[entry_i].day, exit_day)
    roll_pts = 0.0
    if rolled:
        roll_charges = fut_charges_detail(entry, entry, lot,
                                          bars[entry_i].day)["total"]
        roll_pts = ROLL_ALLOWANCE * entry + roll_charges / lot

    def net(slippage: float) -> float:
        slip_pts = slippage * (entry + exit_price)
        return gross - charges / lot - slip_pts - roll_pts

    net_cons, net_base = net(0.0005), net(0.0002)
    return Trade(symbol, candidate, direction, hold, bars[entry_i].day,
                 exit_day, entry, exit_price, stop_dist, gross, net_cons,
                 net_base, net_cons * lot, MARGIN_RATE * entry * lot, rolled)


def run_all(daily: dict[str, list[Bar]]) -> list[Trade]:
    trades: list[Trade] = []
    for symbol, bars in daily.items():
        busy_until: dict[tuple[str, int], date] = {}
        for i in range(len(bars) - 1):
            for candidate, direction in signals(bars, i).items():
                for hold in HOLDS:
                    key = (candidate, hold)
                    if bars[i + 1].day <= busy_until.get(key, date.min):
                        continue  # non-overlapping per symbol/candidate/hold
                    t = simulate(symbol, bars, candidate, direction, hold, i)
                    if t is not None:
                        trades.append(t)
                        busy_until[key] = t.exit_day
    return trades


def bootstrap_total_ci(trades: list[Trade], seed: int = 20261226,
                       reps: int = 2000) -> tuple[float, float] | None:
    """95% CI for total net rupees, resampling entry-month blocks."""
    if not trades:
        return None
    blocks: dict[tuple[int, int], float] = defaultdict(float)
    for t in trades:
        blocks[(t.entry_day.year, t.entry_day.month)] += t.net_rupees
    vals = list(blocks.values())
    rng = random.Random(seed)
    totals = sorted(sum(rng.choice(vals) for _ in vals) for _ in range(reps))
    return totals[int(0.025 * reps)], totals[int(0.975 * reps) - 1]


def summarise(trades: list[Trade]) -> dict:
    if not trades:
        return {"n": 0}
    nets = [t.net_rupees for t in trades]
    wins = [x for x in nets if x > 0]
    losses = [x for x in nets if x < 0]
    ordered = sorted(trades, key=lambda t: (t.exit_day, t.symbol))
    cum = peak = max_dd = 0.0
    for t in ordered:
        cum += t.net_rupees
        peak = max(peak, cum)
        max_dd = min(max_dd, cum - peak)
    ci = bootstrap_total_ci(trades)
    return {
        "n": len(trades),
        "win_pct": 100.0 * len(wins) / len(trades),
        "pf": (sum(wins) / -sum(losses)) if losses else math.inf,
        "avg_r": statistics.fmean(t.r_multiple for t in trades),
        "total_r": sum(t.r_multiple for t in trades),
        "total_net": sum(nets),
        "total_net_base": sum(t.net_points_base * LOT_SENSITIVITY[t.symbol]
                              for t in trades),
        "max_dd": max_dd,
        "ci_lo": ci[0] if ci else None,
        "ci_hi": ci[1] if ci else None,
        "ex_best3": sum(sorted(nets)[:-3]) if len(nets) > 3 else None,
        "avg_margin": statistics.fmean(t.margin_rupees for t in trades),
        "rolls": sum(t.rolled for t in trades),
    }


def period_of(t: Trade) -> str:
    return "train22-24" if t.entry_day.year <= 2024 else "test25-26"


def fmt(s: dict) -> str:
    if not s["n"]:
        return "n=0 (unavailable, not zero)"
    pf = "inf" if math.isinf(s["pf"]) else f"{s['pf']:.2f}"
    ex = "n/a" if s["ex_best3"] is None else f"{s['ex_best3']:+,.0f}"
    return (f"n={s['n']} win={s['win_pct']:.1f}% PF={pf} "
            f"avgR={s['avg_r']:+.3f} totR={s['total_r']:+.2f} "
            f"netRs={s['total_net']:+,.0f} (base-slip {s['total_net_base']:+,.0f}) "
            f"maxDD={s['max_dd']:,.0f} boot95=[{s['ci_lo']:+,.0f},{s['ci_hi']:+,.0f}] "
            f"exBest3={ex} avgMargin~{s['avg_margin']:,.0f} rolls={s['rolls']}")


def report(daily: dict[str, list[Bar]], trades: list[Trade]) -> str:
    lines = [
        "Index futures research (#165) - underlying-proxy, NOT futures fills",
        "Signal T close, entry T+1 open, 2xATR14 stop, holds 2/3/5/10d,",
        "non-overlapping per symbol/candidate/hold, long/short separate.",
        "Net = futures charges (raking.costs) + slippage + roll allowance;",
        "headline conservative 0.05%/side, base 0.02%/side in brackets.",
        "Rupees use fixed-lot sensitivity NIFTY65/BANKNIFTY30/SENSEX20 for",
        "all years (dated lot history only 2026+); margin ~12% sensitivity.",
        "Basis unverifiable from cached bars. Paper only, edge not proven",
        "unless test boot95 lower bound > 0 under conservative costs.",
        "",
    ]
    for sym in SYMBOLS:
        bars = daily[sym]
        lines.append(f"{sym}: {len(bars)} daily bars "
                     f"{bars[0].day}..{bars[-1].day}")
    lines.append("")
    candidates = sorted({t.candidate for t in trades})
    passed = []
    for cand in candidates:
        for direction in ("long", "short"):
            for hold in HOLDS:
                sel = [t for t in trades if t.candidate == cand
                       and t.direction == direction and t.hold == hold]
                for period in ("train22-24", "test25-26", "full"):
                    part = sel if period == "full" else [
                        t for t in sel if period_of(t) == period]
                    s = summarise(part)
                    lines.append(f"{cand} {direction} hold{hold} {period}: {fmt(s)}")
                    if (period == "test25-26" and s["n"]
                            and s["ci_lo"] is not None and s["ci_lo"] > 0):
                        passed.append(f"{cand} {direction} hold{hold}")
            lines.append("")
    lines.append("Per-index, test25-26 only (candidate/hold cells pooled; overlapping cells, NOT a portfolio):")
    for sym in SYMBOLS:
        for direction in ("long", "short"):
            part = [t for t in trades if t.symbol == sym
                    and t.direction == direction and period_of(t) == "test25-26"]
            lines.append(f"{sym} {direction}: {fmt(summarise(part))}")
    lines += ["", "PASS BAR (test boot95 lower > 0, conservative): "
              + (", ".join(passed) if passed else "none passed")]
    lines.append("Verdict: " + (
        "shadow-test only the passed cells; no promotion from backtest."
        if passed else
        "drop / shadow only - no candidate passed; edge not proven."))
    return "\n".join(lines) + "\n"


def main() -> None:
    daily = load_daily()
    text = report(daily, run_all(daily))
    OUT.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
