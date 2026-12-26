"""Corporate-action correction for #169 stock-futures proxy (Muse, #165).

Research only, paper only. Implements exactly the pre-registration in
docs/strategy/CORP_ACTION_CORRECTION_PREREG.md (merged PR #171), registered
before any corrected result was computed. No parameter, universe, target or
filter change.

Primary = causal re-simulation: a symbol is ineligible while a suspect
session (|open/prev close - 1| > 20%) sits in its 60-session formation
window [signal-59, signal] as of the signal date (past information only),
so the per-symbol busy window is recomputed. Holding-window suspects
(flag A, unknowable at entry) are marked contaminated/unpriced, kept in
the opportunity denominator, P&L shown separately, never counted clean.
Trades whose holding window crosses the 2025-01-01 train/test split are
purged from both periods and counted. The full original grid is reported;
the decision cell is only long RSI2<2, 10-session hold. Adjusted bars are
preferred but unavailable; this exclusion proxy cannot promote anything
beyond shadow. Executable P&L still needs as-traded futures contracts.
"""
from __future__ import annotations

import sys
from datetime import date

import numpy as np
import pandas as pd

from run_stockfut_research import NOTIONAL, RSI_CUTS, HOLDS, SKIP, atr14, cost_pct, rsi2

SPLIT = date(2025, 1, 1)
SLIP = 0.0005


def run_causal(df: pd.DataFrame) -> pd.DataFrame:
    out = []
    b_blocked = []
    for sym, g in df.groupby("sym"):
        if sym in SKIP or len(g) < 260:
            continue
        g = g.sort_values("date")
        days = pd.to_datetime(g["date"]).dt.date.to_numpy()
        o, h, l, c = (g[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        v = g["volume"].to_numpy(float)
        ema50 = pd.Series(c).ewm(span=50, adjust=False).mean().to_numpy()
        r2, at = rsi2(c), atr14(h, l, c)
        turn = pd.Series(c * v).rolling(60).median().to_numpy()
        suspect = np.zeros(len(c), dtype=int)
        suspect[1:] = (np.abs(o[1:] / c[:-1] - 1) > 0.20).astype(int)
        pref = np.concatenate([[0], np.cumsum(suspect)])
        n = len(c)
        for direction in ("long", "short"):
            for cut in RSI_CUTS:
                for hold in HOLDS:
                    busy = -1
                    for i in range(200, n - hold - 2):
                        if i <= busy or not (turn[i] >= 1e9) or np.isnan(at[i]):
                            continue
                        if direction == "long":
                            ok = c[i] > ema50[i] and r2[i] < cut
                        else:
                            ok = c[i] < ema50[i] and r2[i] > 100 - cut
                        if not ok:
                            continue
                        # Flag B eligibility: suspect in [i-59, i] (date-known).
                        if pref[i + 1] - pref[max(0, i - 59)] > 0:
                            b_blocked.append((direction, cut, hold, days[i]))
                            continue
                        e = o[i + 1]
                        stop = e - 2 * at[i] if direction == "long" else e + 2 * at[i]
                        x, j = c[i + hold], i + hold
                        for k in range(i + 1, i + hold + 1):
                            if direction == "long" and l[k] <= stop:
                                x, j = min(o[k], stop) if k > i + 1 else stop, k
                                break
                            if direction == "short" and h[k] >= stop:
                                x, j = max(o[k], stop) if k > i + 1 else stop, k
                                break
                        gross = (x - e) / e if direction == "long" else (e - x) / e
                        cp = cost_pct(e, x, days[j], direction)
                        flag_a = pref[j + 1] - pref[i + 1] > 0
                        out.append((sym, direction, cut, hold, days[i + 1], days[j],
                                    gross - cp, cp, bool(flag_a)))
                        busy = j
    trades = pd.DataFrame(out, columns=["sym", "dir", "cut", "hold", "day", "exit_day",
                                        "net", "cost", "flag_a"])
    trades.attrs["b_blocked"] = pd.DataFrame(b_blocked, columns=["dir", "cut", "hold", "day"])
    return trades


def boot_lo(x: np.ndarray, blocks: np.ndarray, n=2000, seed=7):
    rng = np.random.default_rng(seed)
    bs = np.unique(blocks)
    sums = np.array([x[blocks == b].sum() for b in bs])
    tot = np.array([sums[rng.integers(0, len(bs), len(bs))].sum() for _ in range(n)])
    return float(np.percentile(tot, 2.5))


def max_concurrent(s: pd.DataFrame) -> int:
    events = []
    for _, r in s.iterrows():
        events.append((r.day, 1))
        events.append((r.exit_day, -1))
    cur = best = 0
    for _, d in sorted(events, key=lambda t: (t[0], -t[1])):
        cur += d
        best = max(best, cur)
    return best


def cell_metrics(s: pd.DataFrame) -> dict:
    net_rs = s.net.to_numpy() * NOTIONAL
    wins = net_rs[net_rs > 0].sum()
    losses = -net_rs[net_rs < 0].sum()
    srt = np.sort(net_rs)[::-1]
    return {
        "n_clean": len(s),
        "win_pct": 100 * (s.net > 0).mean() if len(s) else np.nan,
        "avg_pct": 100 * s.net.mean() if len(s) else np.nan,
        "net_rs": net_rs.sum(),
        "pf": wins / losses if losses > 0 else np.nan,
        "ex_best3_rs": net_rs.sum() - srt[:3].sum(),
        "best3_share_pct": 100 * srt[:3].sum() / net_rs.sum() if net_rs.sum() != 0 else np.nan,
        "max_concurrent": max_concurrent(s) if len(s) else 0,
        "month_boot95_lo_rs": boot_lo(net_rs, pd.to_datetime(s.day).dt.strftime("%Y-%m").to_numpy()) if len(s) else np.nan,
        "day_boot95_lo_rs": boot_lo(net_rs, s.day.astype(str).to_numpy()) if len(s) else np.nan,
        "net_rs_2x_slip": net_rs.sum() - len(s) * 2 * SLIP * NOTIONAL,
    }


def main():
    df = pd.read_csv("data/swingbars_research.csv.gz")
    t = run_causal(df)
    t["crosses_split"] = (t.day < SPLIT) & (t.exit_day >= SPLIT)
    t["period"] = np.where(t.day < SPLIT, "train", "test")
    lines = ["Corporate-action correction (pre-registered #171), causal re-simulation",
             "Proxy on unadjusted bars with symmetric exclusion; shadow only, not proof.", ""]

    lines.append("== Full grid, clean trades only (flag A excluded, split-crossers purged) ==")
    rows = []
    for (d, cut, hold), g in t.groupby(["dir", "cut", "hold"]):
        for per in ("train", "test"):
            s = g[(g.period == per) & ~g.flag_a & ~g.crosses_split]
            a = g[(g.period == per) & g.flag_a & ~g.crosses_split]
            rows.append((d, cut, hold, per, len(s), len(a),
                         100 * (s.net > 0).mean() if len(s) else np.nan,
                         100 * s.net.mean() if len(s) else np.nan,
                         s.net.sum() * NOTIONAL))
    r = pd.DataFrame(rows, columns=["dir", "rsi<", "hold", "period", "n_clean", "n_flagA",
                                    "win_%", "avg_%", "net_rs"])
    lines.append(r.to_string(index=False, float_format=lambda v: f"{v:,.2f}"))
    lines.append("")

    lines.append("== Decision cell: long RSI2<2, 10-session hold ==")
    g = t[(t.dir == "long") & (t.cut == 2) & (t.hold == 10)]
    for per in ("train", "test"):
        s = g[(g.period == per) & ~g.flag_a & ~g.crosses_split]
        a = g[(g.period == per) & g.flag_a & ~g.crosses_split]
        m = cell_metrics(s)
        lines.append(f"{per}: opportunity n={len(s) + len(a)} clean n={m['n_clean']} "
                     f"flagA n={len(a)} flagA modelled net Rs {a.net.sum() * NOTIONAL:,.0f} "
                     f"(separate, unpriced)")
        lines.append(f"  win {m['win_pct']:.1f}% avg {m['avg_pct']:+.2f}%/trade "
                     f"net Rs {m['net_rs']:,.0f} PF {m['pf']:.2f} "
                     f"ex-best3 Rs {m['ex_best3_rs']:,.0f} best3 share {m['best3_share_pct']:.1f}% "
                     f"max concurrent {m['max_concurrent']}")
        lines.append(f"  month-block boot95 lower Rs {m['month_boot95_lo_rs']:,.0f}; "
                     f"day-block boot95 lower Rs {m['day_boot95_lo_rs']:,.0f}; "
                     f"net at 2x slippage Rs {m['net_rs_2x_slip']:,.0f}")
    purged = g[g.crosses_split]
    lines.append(f"split-crossing purged (decision cell): n={len(purged)} "
                 f"(flagA among them: {int(purged.flag_a.sum())})")
    lines.append("")
    lines.append("Flagged counts per split/direction (all grid cells, incl. zeros in grid above):")
    for (d, per), gg in t[~t.crosses_split].groupby(["dir", "period"]):
        lines.append(f"  {d} {per}: flagA {int(gg.flag_a.sum())} of {len(gg)} opportunities")
    bb = t.attrs["b_blocked"]
    dec_bb = bb[(bb.dir == "long") & (bb.cut == 2) & (bb.hold == 10)]
    lines.append(f"Flag-B-blocked would-be signals (all grid): {len(bb)}; "
                 f"decision cell: {len(dec_bb)} "
                 f"(train {int((dec_bb.day < SPLIT).sum())}, test {int((dec_bb.day >= SPLIT).sum())})")
    txt = "\n".join(lines) + "\n"
    open("data/corp_action_correction.txt", "w").write(txt)
    print(txt)


if __name__ == "__main__":
    sys.exit(main())
