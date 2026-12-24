"""Segment reports for the dashboard page: Index options, Stock options, Swing. Pure HTML strings, no network."""
from __future__ import annotations

import html
import json
import math

import pandas as pd

from . import analysis, config

CLOSED = ("TP", "SL", "TIME")


def _trades(saved: dict, segment: str) -> pd.DataFrame:
    rows = []
    for s in saved.values():
        if s.get("blocked") or s.get("result") not in CLOSED:
            continue
        is_idx = s["index"] in config.INDICES
        if (segment == "Index options") != is_idx:
            continue
        raw_r = s.get("r")
        try:
            r = float(raw_r) if raw_r is not None else None
            if r is not None and not math.isfinite(r):
                r = None
        except (TypeError, ValueError, OverflowError):
            r = None
        try:
            p = analysis.net_pnl(s)
        except Exception:
            p = None
        rows.append(dict(day=s["day"], name=s["index"], side=s["side"], r=r, pnl=p, tier=s.get("tier") or "—",
                         result=s["result"]))
    return pd.DataFrame(rows)


def _swing_trades() -> pd.DataFrame:
    try:
        d = json.loads((config.DATA_DIR / "pullback_signals.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return pd.DataFrame()
    rows = []
    for t in d.get("closed") or []:
        raw_ret = t.get("ret")
        try:
            ret = float(raw_ret) if raw_ret is not None else None
            if ret is not None and not math.isfinite(ret):
                ret = None
        except (TypeError, ValueError, OverflowError):
            ret = None
        risk = (t["entry"] - t["sl"]) / t["entry"] if t.get("entry") and t.get("sl") else None
        rows.append(dict(day=t.get("exit_date") or t.get("signal"), name=t["sym"], side="BUY",
                         r=(ret / risk if ret is not None and risk else None),
                         pnl=None, tier="—", result={"TARGET": "TP", "STOP": "SL"}.get(t.get("why"), "TIME")))
    return pd.DataFrame(rows)


def _inr(x) -> str:
    return "—" if x is None or pd.isna(x) else f"₹{x:+,.0f}"


def _c(x) -> str:
    return "" if x is None or pd.isna(x) or x == 0 else ("g" if x > 0 else "r")


def _kpi(label: str, val: str, cls: str = "") -> str:
    return f"<div class='kpi'><div class='l'>{label}</div><div class='v {cls}'>{val}</div></div>"


def _curve(y: list[float], unit: str) -> str:
    if len(y) < 2:
        return "<div class='empty'>The curve appears after a few closed trades.</div>"
    w, h, pad = 1000, 150, 22
    lo, hi = min(0, min(y)), max(0, max(y))
    span = (hi - lo) or 1.0
    pts = [(pad + i * (w - 2 * pad) / (len(y) - 1), h - pad - (v - lo) / span * (h - 2 * pad)) for i, v in enumerate(y)]
    z = h - pad - (0 - lo) / span * (h - 2 * pad)
    line = " ".join(f"{x:.1f},{v:.1f}" for x, v in pts)
    col = "#22c58b" if y[-1] >= 0 else "#f0556a"
    gid = "g" + str(abs(hash(unit + str(len(y)))) % 99999)
    return (f"<svg viewBox='0 0 {w} {h}' width='100%' preserveAspectRatio='none' style='height:150px'>"
            f"<defs><linearGradient id='{gid}' x1='0' y1='0' x2='0' y2='1'><stop offset='0' stop-color='{col}' stop-opacity='.33'/>"
            f"<stop offset='1' stop-color='{col}' stop-opacity='0'/></linearGradient></defs>"
            f"<line x1='{pad}' x2='{w - pad}' y1='{z:.1f}' y2='{z:.1f}' stroke='#26324f' stroke-dasharray='4 4'/>"
            f"<polygon points='{pad},{z:.1f} {line} {w - pad},{z:.1f}' fill='url(#{gid})'/>"
            f"<polyline points='{line}' fill='none' stroke='{col}' stroke-width='2.3' stroke-linejoin='round'/>"
            f"<text x='{pad}' y='13'>cumulative {unit} · now {y[-1]:+,.1f}</text></svg>")


def _table(df: pd.DataFrame, by: str, title: str, top: int = 8) -> str:
    if df.empty:
        return ""
    g = df.groupby(by)
    t = pd.DataFrame({"n": g.size(), "r_n": g.r.count(), "win": g.r.apply(lambda x: (x.dropna() > 0).mean() * 100), "r": g.r.sum(min_count=1), "pnl": g.pnl.apply(lambda x: x.sum() if x.notna().all() else float("nan"))})
    t = t.sort_values("pnl" if t.pnl.notna().any() else "r", ascending=False)
    if len(t) > top:
        t = pd.concat([t.head(top // 2), t.tail(top // 2)])
    rows = "".join(
        f"<tr><td><b>{html.escape(str(k))}</b></td><td>{int(v.n)}</td><td>{int(v.r_n)}/{int(v.n)}</td>"
        f"<td>{f'{v.win:.0f}%' if pd.notna(v.win) else '—'}</td>"
        f"<td class='{_c(v.r)}'>{f'{v.r:+.1f}' if pd.notna(v.r) else '—'}</td>"
        f"<td class='{_c(v.pnl)}'>{_inr(v.pnl)}</td></tr>"
        for k, v in t.iterrows()
    )
    return (f"<div class='card box'><div class='mute' style='margin:2px 8px 4px'>{title}</div><table><tr><th>{by if by != 'name' else 'Instrument'}"
            f"</th><th>Trades</th><th>R coverage</th><th>Win (R-valid)</th><th>R (R-valid)</th><th>Modelled net P&amp;L</th></tr>{rows}</table></div>")


def segment(saved: dict, name: str) -> str:
    """Render the report segment for the requested cohort."""
    df = _swing_trades() if name == "Swing trades" else _trades(saved, name)
    if df.empty:
        return f"<div class='card'><div class='empty'>No closed {name.lower()} yet.</div></div>"
    df = df.sort_values("day").reset_index(drop=True)
    df["month"] = df.day.str[:7]
    r = df.r
    pnl = df.pnl
    valid_r = r.dropna()
    wins, loss = valid_r[valid_r > 0].sum(), -valid_r[valid_r < 0].sum()
    eq = valid_r.cumsum()
    # Include initial zero equity so a first-trade loss is a drawdown.
    peak = eq.cummax().clip(lower=0)
    dd = float((eq - peak).min()) if len(eq) else None
    win = f"{(valid_r > 0).mean() * 100:.0f}%" if len(valid_r) else "—"
    avg = f"{valid_r.mean():+.2f}" if len(valid_r) else "—"
    total = f"{valid_r.sum():+.1f}" if len(valid_r) else "—"
    # Never turn missing costs or partial coverage into a net P&L headline.
    complete_pnl = pnl.notna().all()
    net = _inr(pnl.sum()) if complete_pnl else "—"
    best = f"{valid_r.max():+.1f}/{valid_r.min():+.1f}" if len(valid_r) else "—"
    kp = "".join([
        _kpi("Trades", str(len(df))), _kpi("Win rate", win),
        _kpi("Profit factor", f"{wins / loss:.2f}" if loss > 0 else "—"), _kpi("Avg R", avg, _c(r.mean())),
        _kpi("Total R", total, _c(r.sum())), _kpi("Modelled net P&L", net, _c(pnl.sum()) if complete_pnl else ""),
        _kpi("Max drawdown", f"{dd:.1f} R" if dd is not None else "—", "r" if dd is not None and dd < 0 else ""),
        _kpi("Best / worst", best)])
    use_inr = bool(complete_pnl)
    curve = _curve(list(pnl.cumsum()) if use_inr else list(eq), "₹" if use_inr else "R")
    tabs = [_table(df, "month", "By month")]
    if name == "Index options":
        tabs += [_table(df, "name", "By index"), _table(df, "side", "Calls vs puts")]
    elif name == "Stock options":
        tabs += [_table(df[df.tier != "—"], "tier", "By tier (new method)"), _table(df, "side", "Calls vs puts"),
                 _table(df, "name", "Best and worst stocks")]
    else:
        tabs += [_table(df, "name", "By stock"), _table(df, "result", "By exit")]
    return (f"<div class='mute'>Paper report · R-based win rate and profit factor · "
            f"{int(valid_r.size)}/{len(df)} trades with R · "
            f"{int(pnl.notna().sum())}/{len(df)} with modelled net P&amp;L. "
            f"{'Swing costs are not verified; net P&amp;L is unavailable.' if name == 'Swing trades' else 'Option P&amp;L uses legacy analysis.COSTS assumptions (including fixed charges and slippage), not date-aware verified costs; estimates are not confirmed fills.'}</div>"
            f"<div class='kpis' style='margin-top:6px;grid-template-columns:repeat(auto-fit,minmax(125px,1fr))'>{kp}</div><div class='card'>{curve}</div>"
            f"<div class='grid'>{''.join(t for t in tabs if t)}</div>")


SEGMENTS = ("Index options", "Stock options", "Swing trades")


def section(saved: dict) -> str:
    """Render the existing segmented reporting section."""
    btn = "".join(f"<button class='tb{' on' if i == 0 else ''}' onclick=\"seg({i})\">{n}</button>" for i, n in enumerate(SEGMENTS))
    body = "".join(f"<div class='sg' style='display:{'block' if i == 0 else 'none'}'>{segment(saved, n)}</div>"
                   for i, n in enumerate(SEGMENTS))
    js = ("<script>function seg(i){document.querySelectorAll('.sg').forEach((e,k)=>e.style.display=k==i?'block':'none');"
          "document.querySelectorAll('.tb').forEach((e,k)=>e.classList.toggle('on',k==i));}</script>")
    return f"<div class='tbs'>{btn}</div>{body}{js}"
