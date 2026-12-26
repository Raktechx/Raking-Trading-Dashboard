"""Stock-futures swing research (issue #165 follow-up, Claude memo
8095214114). Research only, paper only.

Underlying-proxy model: cached daily stock bars, current top-50 F&O
whitelist (survivorship/current-list proxy, no point-in-time F&O
membership in repo). No contract-wise stock-futures bars exist yet
(#167 logger collects them prospectively), so fills are next-day-open
underlying levels plus futures charges/slippage/roll allowance.
These are NOT traded futures fills; basis is unverifiable.

Pre-registered in issue #165 comment 8095282801 before results:
signal T close, entry T+1 open; long = swing leader pullback
(turnover20 >= Rs10cr, price >= Rs50, ATR% <= 8, close > SMA200,
126d momentum top 30% of universe, RSI2 < 2), short = exact mirror
(RSI2 > 98); 2xATR14 stop (gap-through at open, stop-first same day),
2xATR target, holds 3/5/10 (entry day = day 1); non-overlapping per
symbol/direction/hold/filter; costs via raking.costs on Rs5,00,000
notional sensitivity (stock lots unknown -> % and R headline),
slippage 0.05%/side conservative (0.02% base), roll allowance across
month-end expiry; cost filter = 2xATR target >= 5x round-trip cost,
reported with and without; train 2022-2024 / test 2025-2026;
month-block bootstrap 95%. Pass: test bootstrap lower bound > 0 under
conservative costs, else shadow/drop. No promotion on proxy data.
"""
from __future__ import annotations

import csv
import gzip
import random
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from raking.costs import fut_charges_detail

HOLDS = (3, 5, 10)
NOTIONAL = 500_000.0
ROLL_ALLOWANCE = 0.0002
DATA = Path(__file__).parent / "data" / "swingbars_research.csv.gz"
OUT = Path(__file__).parent / "data" / "stock_futures_research.txt"


def universe() -> tuple[str, ...]:
    """Current top-50 F&O whitelist parsed from raking/config.py.

    Parsed, not imported: config imports dotenv, which research/CI
    fixture runs should not need. Fails loudly if the list moves.
    """
    import re
    text = (Path(__file__).parent / "raking" / "config.py").read_text()
    m = re.search(r'"whitelist":\s*\[(.*?)\]', text, re.S)
    if not m:
        raise RuntimeError("top-50 whitelist not found in raking/config.py")
    syms = tuple(re.findall(r'"([A-Z0-9&\-]+)"', m.group(1)))
    if len(syms) != 50:
        raise RuntimeError(f"expected 50 whitelist symbols, got {len(syms)}")
    return syms


@dataclass(frozen=True)
class Bar:
    day: date
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass(frozen=True)
class Trade:
    symbol: str
    direction: str
    hold: int
    cost_filter: bool
    entry_day: date
    exit_day: date
    net_pct: float        # conservative, % of entry notional
    net_pct_base: float   # 0.02% slippage
    r_multiple: float     # conservative net / stop distance
    exit_reason: str


def load_bars(path: Path = DATA) -> dict[str, list[Bar]]:
    want = set(universe())
    out: dict[str, list[Bar]] = defaultdict(list)
    with gzip.open(path, "rt", newline="") as fh:
        for row in csv.DictReader(fh):
            sym = row["sym"].strip().upper()
            if sym not in want:
                continue
            o, h, lo, c = (float(row[k]) for k in
                           ("open", "high", "low", "close"))
            if min(o, h, lo, c) <= 0 or h < max(o, c) or lo > min(o, c):
                continue
            out[sym].append(Bar(date.fromisoformat(row["date"]), o, h, lo,
                                c, float(row["volume"] or 0)))
    for sym in out:
        out[sym].sort(key=lambda b: b.day)
    return dict(out)


def rsi2_series(closes: list[float]) -> list[float | None]:
    """Wilder RSI(2) for every bar, signal-time data only."""
    out: list[float | None] = [None] * len(closes)
    ag = al = None
    for j in range(1, len(closes)):
        d = closes[j] - closes[j - 1]
        g, l = max(d, 0.0), max(-d, 0.0)
        ag, al = (g, l) if ag is None else ((ag + g) / 2, (al + l) / 2)
        if j >= 2:
            out[j] = 100.0 if al == 0 and ag else \
                50.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def atr14(bars: list[Bar], i: int) -> float | None:
    if i < 14:
        return None
    trs = [max(bars[j].high - bars[j].low,
               abs(bars[j].high - bars[j - 1].close),
               abs(bars[j].low - bars[j - 1].close))
           for j in range(i - 13, i + 1)]
    return statistics.fmean(trs)


def last_thursday(year: int, month: int) -> date:
    d = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    while d.weekday() != 3:
        d -= timedelta(days=1)
    return d


def crosses_expiry(entry: date, exit_: date) -> bool:
    y, m = entry.year, entry.month
    for _ in range(3):
        if entry < last_thursday(y, m) <= exit_:
            return True
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return False


def round_trip_cost_pct(entry: float, exit_: float, direction: str,
                        sell_day: date, slippage: float,
                        rolled: bool) -> float:
    qty = NOTIONAL / entry
    buy, sell = (entry, exit_) if direction == "long" else (exit_, entry)
    charges = fut_charges_detail(buy, sell, qty, sell_day)["total"]
    pct = charges / NOTIONAL + 2 * slippage
    if rolled:
        pct += ROLL_ALLOWANCE + charges / NOTIONAL  # roll legs approx
    return pct


def signals(bars_by_sym: dict[str, list[Bar]]):
    """Yield (symbol, direction, signal_index, atr) frozen-rule signals."""
    # momentum rank per day across universe
    mom: dict[date, dict[str, float]] = defaultdict(dict)
    prep = {}
    for sym, bars in bars_by_sym.items():
        closes = [b.close for b in bars]
        prep[sym] = closes
        for i, b in enumerate(bars):
            if i >= 126 and closes[i - 126] > 0:
                mom[b.day][sym] = closes[i] / closes[i - 126] - 1
    rank_pct: dict[tuple[date, str], float] = {}
    for day, vals in mom.items():
        ordered = sorted(vals.values())
        n = len(ordered)
        for sym, v in vals.items():
            rank_pct[(day, sym)] = (ordered.index(v) + 1) / n if n else 0
    for sym, bars in bars_by_sym.items():
        closes = prep[sym]
        rsi = rsi2_series(closes)
        for i, b in enumerate(bars):
            if i < 200 or i + 1 >= len(bars):
                continue
            atr = atr14(bars, i)
            if not atr or b.close < 50 or atr / b.close > 0.08:
                continue
            turn = statistics.fmean(
                bars[j].close * bars[j].volume for j in range(i - 19, i + 1))
            if turn < 10e7:  # Rs10 crore
                continue
            sma200 = statistics.fmean(closes[i - 199:i + 1])
            r = rsi[i]
            rp = rank_pct.get((b.day, sym))
            if r is None or rp is None:
                continue
            if b.close > sma200 and rp >= 0.70 and r < 2:
                yield sym, "long", i, atr
            elif b.close < sma200 and rp <= 0.30 and r > 98:
                yield sym, "short", i, atr


def simulate(bars_by_sym) -> list[Trade]:
    trades: list[Trade] = []
    busy: dict[tuple, date] = {}
    sigs = sorted(signals(bars_by_sym),
                  key=lambda s: bars_by_sym[s[0]][s[2]].day)
    for sym, direction, i, atr in sigs:
        bars = bars_by_sym[sym]
        entry_i = i + 1
        entry = bars[entry_i].open
        stop_dist = 2 * atr
        sign = 1 if direction == "long" else -1
        stop = entry - sign * stop_dist
        target = entry + sign * stop_dist
        # cost-filter estimate at signal time (entry approx = signal close
        # for the filter decision; charges on notional, conservative slip)
        est_cost = round_trip_cost_pct(
            bars[i].close, bars[i].close, direction, bars[i].day, 0.0005,
            False)
        passes_filter = (stop_dist / bars[i].close) >= 5 * est_cost
        for hold in HOLDS:
            for use_filter in (False, True):
                if use_filter and not passes_filter:
                    continue
                key = (sym, direction, hold, use_filter)
                if busy.get(key, date.min) >= bars[entry_i].day:
                    continue
                exit_price = exit_day = reason = None
                last_i = min(entry_i + hold - 1, len(bars) - 1)
                for j in range(entry_i, last_i + 1):
                    b = bars[j]
                    if sign > 0:
                        if b.open <= stop:
                            exit_price, reason = b.open, "stop-gap"
                        elif b.low <= stop:
                            exit_price, reason = stop, "stop"
                        elif b.high >= target:
                            exit_price, reason = target, "target"
                    else:
                        if b.open >= stop:
                            exit_price, reason = b.open, "stop-gap"
                        elif b.high >= stop:
                            exit_price, reason = stop, "stop"
                        elif b.low <= target:
                            exit_price, reason = target, "target"
                    if exit_price is not None:
                        exit_day = b.day
                        break
                if exit_price is None:
                    if last_i < entry_i + hold - 1:
                        continue  # incomplete hold at data end
                    exit_price, exit_day, reason = \
                        bars[last_i].close, bars[last_i].day, "time"
                rolled = crosses_expiry(bars[entry_i].day, exit_day)
                sell_day = exit_day if direction == "long" else bars[entry_i].day
                gross_pct = sign * (exit_price - entry) / entry
                net = gross_pct - round_trip_cost_pct(
                    entry, exit_price, direction, sell_day, 0.0005, rolled)
                net_base = gross_pct - round_trip_cost_pct(
                    entry, exit_price, direction, sell_day, 0.0002, rolled)
                trades.append(Trade(sym, direction, hold, use_filter,
                                    bars[entry_i].day, exit_day, net,
                                    net_base, net * entry / stop_dist,
                                    reason))
                busy[key] = exit_day
    return trades


def bootstrap_months(trades: list[Trade], seed: int = 7) -> tuple[float, float]:
    by_month: dict[str, float] = defaultdict(float)
    for t in trades:
        by_month[t.entry_day.strftime("%Y-%m")] += t.net_pct
    vals = list(by_month.values())
    if len(vals) < 3:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    totals = sorted(sum(rng.choice(vals) for _ in vals) for _ in range(2000))
    return totals[50], totals[1949]


def summarise(trades: list[Trade]) -> dict:
    n = len(trades)
    if not n:
        return {"n": 0}
    wins = [t for t in trades if t.net_pct > 0]
    gp = sum(t.net_pct for t in wins)
    gl = -sum(t.net_pct for t in trades if t.net_pct <= 0)
    ordered = sorted(trades, key=lambda t: t.entry_day)
    cum = peak = dd = 0.0
    for t in ordered:
        cum += t.r_multiple
        peak = max(peak, cum)
        dd = min(dd, cum - peak)
    best3 = sum(sorted((t.net_pct for t in trades), reverse=True)[:3])
    lo, hi = bootstrap_months(trades)
    return {"n": n, "win": 100 * len(wins) / n,
            "pf": gp / gl if gl else float("inf"),
            "avg_r": statistics.fmean(t.r_multiple for t in trades),
            "total_r": sum(t.r_multiple for t in trades),
            "total_pct": 100 * sum(t.net_pct for t in trades),
            "ex_best3_pct": 100 * (sum(t.net_pct for t in trades) - best3),
            "max_dd_r": dd, "boot_lo": 100 * lo, "boot_hi": 100 * hi}


def main() -> None:
    bars_by_sym = load_bars()
    trades = simulate(bars_by_sym)
    # market context: median ATR% and cost drag
    atr_pcts = []
    for bars in bars_by_sym.values():
        for i in range(200, len(bars), 20):
            a = atr14(bars, i)
            if a:
                atr_pcts.append(100 * a / bars[i].close)
    lines = [
        "Stock-futures swing research (issue #165 follow-up) - proxy model",
        f"Universe: current top-50 F&O whitelist, {len(bars_by_sym)} symbols "
        "with cached bars; underlying-proxy, not futures fills.",
        f"Median sampled ATR% (every 20th bar): "
        f"{statistics.median(atr_pcts):.2f}% of price.",
        "Conservative round-trip cost at Rs5L notional, post-Apr-2026 STT: "
        f"{100 * round_trip_cost_pct(1000, 1000, 'long', date(2026, 5, 1), 0.0005, False):.3f}% "
        f"(base slippage {100 * round_trip_cost_pct(1000, 1000, 'long', date(2026, 5, 1), 0.0002, False):.3f}%).",
        "",
        "dir hold filter period n win% PF avgR totalR total% exBest3% maxDDR boot95%[lo,hi]",
    ]
    for direction in ("long", "short"):
        for hold in HOLDS:
            for use_filter in (False, True):
                cell = [t for t in trades if t.direction == direction
                        and t.hold == hold and t.cost_filter == use_filter]
                for label, lo_y, hi_y in (("train22-24", 2022, 2024),
                                          ("test25-26", 2025, 2026),
                                          ("full", 2021, 2026)):
                    sub = [t for t in cell if lo_y <= t.entry_day.year <= hi_y]
                    s = summarise(sub)
                    if not s["n"]:
                        lines.append(f"{direction} {hold} "
                                     f"{'5x' if use_filter else 'off'} "
                                     f"{label} n=0")
                        continue
                    lines.append(
                        f"{direction} {hold} {'5x' if use_filter else 'off'} "
                        f"{label} n={s['n']} win={s['win']:.1f} "
                        f"PF={s['pf']:.2f} avgR={s['avg_r']:+.3f} "
                        f"totalR={s['total_r']:+.1f} "
                        f"total%={s['total_pct']:+.1f} "
                        f"exBest3%={s['ex_best3_pct']:+.1f} "
                        f"maxDDR={s['max_dd_r']:.1f} "
                        f"boot95=[{s['boot_lo']:+.1f},{s['boot_hi']:+.1f}]")
    OUT.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
