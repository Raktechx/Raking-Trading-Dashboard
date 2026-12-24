"""Static live dashboard for GitHub (docs/index.html + LIVE.md), rebuilt on every scheduled scan.
View it any time on your phone: LIVE.md in the repo, or docs/index.html through GitHub Pages."""
from __future__ import annotations

import html
import json
from pathlib import Path

import pandas as pd

from . import analysis, config, reports, store, journal
from .config import STRATEGY as S

DOCS = config.ROOT / "docs"


def _paper_stats(saved: dict) -> dict:
    df = pd.DataFrame(saved.values())
    if df.empty:
        return {"signals": 0}
    done = df[df["result"].isin(["TP", "SL", "TIME"])].sort_values(["day", "signal_time"])
    out = {"signals": len(df), "closed": len(done), "since": df["day"].min()}
    if len(done):
        r = pd.to_numeric(done["r"])
        eq = r.cumsum()
        out.update(win_rate=round((r > 0).mean() * 100, 1), total_r=round(r.sum(), 2),
                   max_dd=round(float((eq - eq.cummax()).min()), 2))
    return out


CSS = """
:root{--bg:#070b14;--panel:#0e1524;--panel2:#121b2e;--line:#1f2a42;--tx:#e8edf7;--mute:#8793ab;--gold:#d9b46a;
--g:#22c58b;--r:#f0556a;--b:#5b8def;--y:#e8b84a}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(1200px 600px at 10% -10%,#14213d 0,#070b14 55%);color:var(--tx);
font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,sans-serif;-webkit-font-smoothing:antialiased}
.wrap{max-width:1180px;margin:0 auto;padding:18px 16px 40px}
header{display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap;margin-bottom:16px}
.brand{display:flex;align-items:center;gap:12px}.logo{width:42px;height:42px;border-radius:12px;display:grid;place-items:center;font-size:22px;
background:linear-gradient(135deg,#d9b46a,#8a6a2b);color:#1a1305;box-shadow:0 6px 20px #d9b46a33}
h1{margin:0;font-size:1.25rem;letter-spacing:.3px}.sub{color:var(--mute);font-size:.78rem;margin-top:2px}
.pill{display:inline-flex;align-items:center;gap:7px;padding:6px 12px;border-radius:99px;background:#0e1829;border:1px solid var(--line);font-size:.8rem}
.dot{width:8px;height:8px;border-radius:50%;background:var(--mute)}.dot.on{background:var(--g);box-shadow:0 0 0 4px #22c58b22}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:18px}
.kpi{background:linear-gradient(180deg,var(--panel2),var(--panel));border:1px solid var(--line);border-radius:16px;padding:14px 16px}
.kpi .l{color:var(--mute);font-size:.72rem;text-transform:uppercase;letter-spacing:.9px}.kpi .v{font-size:1.55rem;font-weight:700;margin-top:6px}
.kpi .s{color:var(--mute);font-size:.74rem;margin-top:2px}
.sec{display:flex;align-items:center;gap:10px;margin:26px 2px 10px;font-size:.78rem;text-transform:uppercase;letter-spacing:1.4px;color:var(--gold)}
.sec:after{content:"";flex:1;height:1px;background:linear-gradient(90deg,var(--line),transparent)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(330px,1fr));gap:14px}
.card{background:linear-gradient(180deg,var(--panel2),var(--panel));border:1px solid var(--line);border-radius:16px;padding:14px 16px}
.card h3{margin:0 0 4px;font-size:1rem;display:flex;justify-content:space-between;align-items:center}
.px{font-weight:700}.mute{color:var(--mute);font-size:.78rem}.g{color:var(--g)}.r{color:var(--r)}.y{color:var(--y)}.b{color:var(--b)}
.bar{height:6px;border-radius:9px;background:#1a2540;overflow:hidden;margin:8px 0 6px}.bar i{display:block;height:100%;background:linear-gradient(90deg,var(--b),var(--g))}
.chips{display:flex;flex-wrap:wrap;gap:5px;margin-top:6px}.chip{padding:3px 9px;border-radius:99px;font-size:.7rem;border:1px solid var(--line);color:var(--mute)}
.chip.ok{color:var(--g);border-color:#22c58b55;background:#22c58b12}
.sig{border-left:4px solid var(--b);margin-top:10px;padding:10px 12px;background:#0a1120;border-radius:12px}
.sig.ce{border-left-color:var(--g)}.sig.pe{border-left-color:var(--r)}
.buy{font-weight:700;font-size:1rem}.tier{display:inline-block;padding:2px 9px;border-radius:99px;font-size:.7rem;font-weight:700;margin-left:6px}
.tier.Strong{background:#22c58b22;color:var(--g)}.tier.Average{background:#e8b84a22;color:var(--y)}.tier.Weak{background:#8793ab22;color:var(--mute)}
.lvls{display:flex;gap:16px;flex-wrap:wrap;margin-top:6px;font-size:.82rem}.lvls b{font-weight:600}
.empty{color:var(--mute);font-size:.85rem;padding:10px 2px}
table{width:100%;border-collapse:collapse;font-size:.8rem}th{color:var(--mute);font-weight:500;text-align:left;font-size:.7rem;text-transform:uppercase;letter-spacing:.8px}
td,th{padding:9px 8px;border-bottom:1px solid #16203a}tr:last-child td{border-bottom:0}.box{overflow-x:auto;padding:6px 10px}
.res{padding:2px 9px;border-radius:99px;font-size:.7rem;font-weight:700}.res.TP{background:#22c58b22;color:var(--g)}.res.SL{background:#f0556a22;color:var(--r)}
.res.TIME{background:#5b8def22;color:var(--b)}.res.OPEN{background:#e8b84a22;color:var(--y)}

.tbs{display:flex;gap:8px;margin-bottom:10px;flex-wrap:wrap}.tb{background:#0e1829;color:var(--mute);border:1px solid var(--line);border-radius:99px;padding:7px 16px;font-weight:600;cursor:pointer;font-size:.85rem}
.tb.on{background:#d9b46a1f;color:var(--gold);border-color:#d9b46a55}
.nav{position:sticky;top:0;z-index:5;display:flex;gap:8px;overflow-x:auto;padding:10px 2px;margin:0 -2px 14px;background:#070b14ee;backdrop-filter:blur(8px);-webkit-overflow-scrolling:touch}
.nav .tb{white-space:nowrap;flex:0 0 auto}
.pn{display:none}.pn h2{margin:4px 2px 2px;font-size:1.1rem}.lead{color:var(--mute);font-size:.82rem;margin:0 2px 8px}
.sc{cursor:pointer}.sc:hover{border-color:#d9b46a66}.sc .row{display:flex;justify-content:space-between;font-size:.82rem;padding:5px 0;border-bottom:1px solid #16203a}
.sc .row:last-child{border-bottom:0}.sc .row span:first-child{color:var(--mute)}.leg{font-size:.82rem;line-height:1.9}
footer{color:var(--mute);font-size:.72rem;margin-top:24px;line-height:1.6}
svg text{fill:var(--mute);font-size:10px}
""" + journal.CSS


def _inr(x) -> str:
    return "—" if x is None else f"₹{x:+,.0f}"


def _cls(x) -> str:
    return "" if x is None else ("g" if x > 0 else "r" if x < 0 else "")


def _pnl(s: dict):
    try:
        return analysis.net_pnl(s)
    except Exception:
        return None


def _kpi(label: str, value: str, sub: str = "", cls: str = "") -> str:
    return f"<div class='kpi'><div class='l'>{label}</div><div class='v {cls}'>{value}</div><div class='s'>{sub}</div></div>"


def _curve(saved: dict) -> str:
    done = sorted((s for s in saved.values() if s.get("result") in ("TP", "SL", "TIME") and s.get("r") is not None),
                  key=lambda s: (s["day"], s["signal_time"]))
    if len(done) < 2:
        return "<div class='empty'>The equity curve appears after a few closed trades.</div>"
    ys, c = [], 0.0
    for s in done:
        c += float(s["r"]); ys.append(c)
    w, h, pad = 1000, 190, 24
    lo, hi = min(0, min(ys)), max(0, max(ys))
    span = (hi - lo) or 1.0
    pts = [(pad + i * (w - 2 * pad) / (len(ys) - 1), h - pad - (y - lo) / span * (h - 2 * pad)) for i, y in enumerate(ys)]
    z = h - pad - (0 - lo) / span * (h - 2 * pad)
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    col = "#22c58b" if ys[-1] >= 0 else "#f0556a"
    return (f"<svg viewBox='0 0 {w} {h}' width='100%' preserveAspectRatio='none' style='height:190px'>"
            f"<defs><linearGradient id='ga' x1='0' y1='0' x2='0' y2='1'><stop offset='0' stop-color='{col}' stop-opacity='.35'/>"
            f"<stop offset='1' stop-color='{col}' stop-opacity='0'/></linearGradient></defs>"
            f"<line x1='{pad}' x2='{w - pad}' y1='{z:.1f}' y2='{z:.1f}' stroke='#26324f' stroke-dasharray='4 4'/>"
            f"<polygon points='{pad},{z:.1f} {line} {w - pad},{z:.1f}' fill='url(#ga)'/>"
            f"<polyline points='{line}' fill='none' stroke='{col}' stroke-width='2.4' stroke-linejoin='round'/>"
            f"<text x='{pad}' y='14'>cumulative R · {len(ys)} closed trades · now {ys[-1]:+.1f}R</text></svg>")


def _sig(s: dict) -> str:
    cls = "ce" if s["side"] == "CE" else "pe"
    res = s.get("result") or ""
    tier = f"<span class='tier {s['tier']}'>{s['tier']}</span>" if s.get("tier") else ""
    star = "<span class='tier Strong'>Strong range</span>" if s.get("or_width_atr") and s["or_width_atr"] >= S.get("strong_or_width_atr", 9) else ""
    warn = "<span class='tier Weak'>Low VIX</span>" if s.get("low_vix") else ""
    main = s.get("itm_option") or s["option"]
    prem = s.get("itm_premium") if s.get("itm_option") else s.get("opt_entry")
    lv = f"<span>Premium <b>₹{prem}</b></span>" if prem else ""
    if not s.get("itm_option") and s.get("opt_sl"):
        lv += f"<span>SL <b class='r'>₹{s['opt_sl']}</b></span><span>Target <b class='g'>₹{s.get('opt_tp')}</b></span>"
    elif s.get("sl"):
        lv += f"<span>Stock SL <b class='r'>{s['sl']}</b></span><span>Target <b class='g'>{s['tp']}</b></span>"
    p = _pnl(s) if res in ("TP", "SL", "TIME") else None
    out = (f"<span class='res {res}'>{res}</span> <b class='{_cls(p)}'>{_inr(p)}</b>" if res else "")
    return (f"<div class='sig {cls}'><div class='buy'>BUY {html.escape(main)}{tier}{star}{warn}</div>"
            f"<div class='mute'>{s['day']} {s['signal_time']} · exp {s.get('expiry')} · {out}</div><div class='lvls'>{lv}</div></div>")


def _checks(label: str, chk: dict | None, status: str) -> str:
    if not chk:
        return f"<div class='card'><h3>{label}</h3><div class='empty'>{html.escape(status or 'No data yet.')}</div></div>"
    side = {}
    for sd in ("CE", "PE"):
        items = chk[sd]
        side[sd] = (sum(1 for v in items.values() if v), len(items), items)
    best = max(side, key=lambda k: side[k][0])
    n, m, items = side[best]
    chips = "".join(f"<span class='chip {'ok' if v else ''}'>{'✓' if v else '·'} {html.escape(k)}</span>" for k, v in items.items())
    return (f"<div class='card'><h3>{label}<span class='px'>{chk['price']:,.1f}</span></h3>"
            f"<div class='mute'>VWAP {chk['vwap']:,.1f} · EMA20 {chk['ema20']:,.1f} · EMA50 {chk['ema50']:,.1f} · {chk['time']}</div>"
            f"<div class='bar'><i style='width:{n / m * 100:.0f}%'></i></div>"
            f"<div class='mute'>Closest setup: <b>{best}</b> · {n}/{m} conditions</div><div class='chips'>{chips}</div></div>")


def _why(saved: dict, today: str) -> str:
    """Why no signal: every breakout that was skipped, with the exact filter that blocked it (latest session with any)."""
    days = sorted({s["day"] for s in saved.values() if s.get("blocked") and s["day"] <= today})
    if not days:
        return "<div class='card'><div class='empty'>No skipped breakouts recorded yet.</div></div>"
    day = days[-1]
    bl = [s for s in saved.values() if s.get("blocked") and s["day"] == day]
    kind = lambda r: ("Weak vs Nifty" if "vs Nifty" in r else "Stop too tight" if "too tight" in r else "Chasing / late move"
                      if ("chasing" in r or "late move" in r) else "Quality grade" if "grade" in r else "Nifty trend / range" if
                      ("Nifty" in r or "trend" in r) else "Narrow opening range" if "range" in r else "Other filter")
    cnt: dict = {}
    for s in bl:
        cnt[kind(str(s.get("block_reason") or ""))] = cnt.get(kind(str(s.get("block_reason") or "")), 0) + 1
    chips = "".join(f"<span class='chip ok'>{html.escape(k)} · {v}</span>" for k, v in sorted(cnt.items(), key=lambda x: -x[1]))
    rows = "".join(f"<tr><td>{s['signal_time']}</td><td><b>{html.escape(s['option'])}</b></td>"
                   f"<td class='mute'>{html.escape(str(s.get('block_reason') or ''))[:90]}</td></tr>"
                   for s in sorted(bl, key=lambda x: x["signal_time"])[:14])
    more = f"<div class='mute' style='margin:6px 8px'>… and {len(bl) - 14} more</div>" if len(bl) > 14 else ""
    note = "" if day == today else f" <span class='mute'>(latest session with breakouts: {day})</span>"
    return (f"<div class='card'><div class='mute'>{len(bl)} breakouts were skipped by the filters{note}</div>"
            f"<div class='chips' style='margin-bottom:8px'>{chips}</div><div class='box'><table><tr><th>Time</th><th>Option</th>"
            f"<th>Reason it was skipped</th></tr>{rows}</table>{more}</div></div>")


def _swing() -> str:
    try:
        d = json.loads((config.DATA_DIR / "pullback_signals.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "<div class='empty'>No swing data yet.</div>"
    rows = ""
    for t in d.get("open") or []:
        pl = (t["last"] / t["entry"] - 1) * 100 if t.get("entry") and t.get("last") else None
        rows += (f"<tr><td><b>{html.escape(t['sym'])}</b></td><td>{t.get('entry')}</td><td>{t.get('last', '—')}</td>"
                 f"<td class='{_cls(pl)}'>{'' if pl is None else f'{pl:+.1f}%'}</td><td class='r'>{t['sl']}</td><td class='g'>{t['tp']}</td>"
                 f"<td>{t.get('exit_by', '')}</td></tr>")
    for t in d.get("pending") or []:
        rows += (f"<tr><td><b>{html.escape(t['sym'])}</b> <span class='tier Average'>Limit</span></td><td>{t['limit']}</td><td>—</td><td></td>"
                 f"<td class='r'>{t['sl']}</td><td class='g'>{t['tp']}</td><td>valid {t.get('valid', '')}</td></tr>")
    if not rows:
        return "<div class='empty'>No open swing trades.</div>"
    return ("<div class='card box'><table><tr><th>Stock</th><th>Entry / limit</th><th>Last</th><th>P&amp;L</th><th>Stop</th><th>Target</th>"
            f"<th>Exit by</th></tr>{rows}</table></div>")


def _segcard(tab: str, title: str, icon: str, df: pd.DataFrame, today_n: int, open_n: int, blurb: str) -> str:
    if df.empty:
        rec = "<div class='row'><span>Closed trades</span><span>0</span></div>"
    else:
        r, p = df.r, df.pnl.fillna(0)
        rec = (f"<div class='row'><span>Closed trades</span><span>{len(df)}</span></div>"
               f"<div class='row'><span>Win rate</span><span>{(r > 0).mean() * 100:.0f}%</span></div>"
               f"<div class='row'><span>Total R</span><span class='{_cls(r.sum())}'>{r.sum():+.1f}</span></div>"
               f"<div class='row'><span>Net P&amp;L (1 lot)</span><span class='{_cls(p.sum())}'>{_inr(p.sum())}</span></div>")
    return (f"<div class='card sc' onclick=\"show('{tab}',1)\"><h3>{icon} {title}<span class='mute'>open &rsaquo;</span></h3>"
            f"<div class='mute' style='margin-bottom:6px'>{blurb}</div>"
            f"<div class='row'><span>Signals today</span><span><b>{today_n}</b></span></div>"
            f"<div class='row'><span>Open now</span><span>{open_n}</span></div>{rec}</div>")


def _legend() -> str:
    return ("<div class='card leg'><span class='tier Strong'>Strong</span> take it, normal size (best results in the tests)<br>"
            "<span class='tier Average'>Average</span> optional, half size at most (about break-even)<br>"
            "<span class='tier Weak'>Weak</span> not sent as an alert, tracked here only<br>"
            "<span class='mute'>Buy the option 2 strikes in the money; exit at the stock stop or target, else next day 15:15.</span></div>")


def _swing_open_n() -> int:
    try:
        d = json.loads((config.DATA_DIR / "pullback_signals.json").read_text(encoding="utf-8"))
        return len(d.get("open") or []) + len(d.get("pending") or [])
    except (OSError, ValueError):
        return 0


def _health(out: dict | None, market_status: str, now: pd.Timestamp) -> str:
    """System status card: is the scanner alive, and what gets sent to Telegram."""
    ts = (out or {}).get("time")
    try:
        age = (now - (ts if ts.tzinfo else ts.tz_localize(config.TZ))).total_seconds() / 60 if ts is not None else None
    except Exception:
        age = None
    is_open = "open" in market_status.lower()
    if age is None:
        dot, txt = "⚪", "No scan data yet"
    elif is_open and age > 15:
        dot, txt = "🔴", f"Scanner looks stalled: last scan {age:.0f} min ago (the guard restarts it)"
    elif is_open:
        dot, txt = "🟢", f"Scanner live: last scan {age:.0f} min ago"
    else:
        dot, txt = "⚪", f"Market closed: last scan {ts:%d %b %H:%M} IST"
    rows = [("Scanner", f"{dot} {txt}"),
            ("Telegram alerts", "Index options (all) · Stock options Strong and Average · Swing Strong"),
            ("Not sent", "Weak stock options · anything a filter blocked (kept in Trades → Skipped)"),
            ("Mode", "Paper trading only. No real orders.")]
    return ("<div class='card sc' style='cursor:default'>" + "".join(
        f"<div class='row'><span>{k}</span><span style='text-align:right;max-width:70%'>{v}</span></div>" for k, v in rows) + "</div>")


def _open_positions(saved: dict) -> str:
    rows = ""
    for s in saved.values():
        if s.get("result") == "OPEN" and journal.status_of(s) == "Sent":   # blocked or Weak-not-sent signals are not positions
            rows += (f"<tr><td><b>{html.escape(s['option'])}</b><div class='mute'>{'Index' if s['index'] in config.INDICES else 'Stock'} · {s['day'][5:]} "
                     f"{s['signal_time']}</div></td><td>{s.get('opt_entry') or '—'}</td><td class='r'>{s.get('opt_sl') or '—'}</td>"
                     f"<td class='g'>{s.get('opt_tp') or '—'}</td></tr>")
    try:
        d = json.loads((config.DATA_DIR / "pullback_signals.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    for t in d.get("open") or []:
        pl = (t["last"] / t["entry"] - 1) * 100 if t.get("entry") and t.get("last") else None
        rows += (f"<tr><td><b>{html.escape(t['sym'])}</b><div class='mute'>Swing · day {t.get('days', '')} of 10</div></td>"
                 f"<td>{t.get('entry')}<div class='mute {_cls(pl)}'>{'' if pl is None else f'{pl:+.1f}%'}</div></td>"
                 f"<td class='r'>{t['sl']}</td><td class='g'>{t['tp']}</td></tr>")
    for t in d.get("pending") or []:
        rows += (f"<tr><td><b>{html.escape(t['sym'])}</b> <span class='tier Average'>Limit</span><div class='mute'>Swing · valid {t.get('valid', '')}</div></td>"
                 f"<td>{t['limit']}</td><td class='r'>{t['sl']}</td><td class='g'>{t['tp']}</td></tr>")
    if not rows:
        return "<div class='card'><div class='empty'>No open positions.</div></div>"
    return ("<div class='card box'><table><tr><th>Position</th><th>Entry</th><th>Stop</th><th>Target</th></tr>" + rows + "</table></div>")


def build(out: dict | None, saved: dict, market_status: str) -> Path:
    DOCS.mkdir(exist_ok=True)
    now = pd.Timestamp.now(tz=config.TZ)
    today = str(now.date())
    upd = (out or {}).get("time")
    upd = upd.strftime("%d %b %Y, %H:%M:%S") if upd is not None else now.strftime("%d %b %Y, %H:%M:%S")
    st = _paper_stats({k: v for k, v in saved.items() if not v.get("blocked")})   # skipped breakouts are not trades
    checks = (out or {}).get("checks") or {}
    cards, md_today = "", []
    for idx, c in config.INDICES.items():
        sigs = store.today_signals(saved, today, idx)
        status = ((out or {}).get("status") or {}).get(idx, "")
        body = _checks(c["label"], checks.get(idx), status)
        if sigs:
            body += "".join(f"<div class='card' style='margin-top:10px'>{_sig(s)}</div>" for s in reversed(sigs))
        cards += body
        for s in sigs:
            md_today.append(f"| {s['signal_time']} | **BUY {s['option']}** | {s.get('opt_entry') or '-'} | "
                            f"{s.get('opt_sl') or '-'} | {s.get('opt_tp') or '-'} | {s.get('result')} |")
    stock_sigs = [x for x in store.today_signals(saved, today) if x["index"] not in config.INDICES and not x.get("blocked")]
    blocked = [x for x in store.today_signals(saved, today) if x["index"] not in config.INDICES and x.get("blocked")]
    cand = ", ".join((out or {}).get("candidates") or []) or "—"
    stock_html = "".join(_sig(x) for x in reversed(stock_sigs)) or "<div class='empty'>No stock option signal yet today.</div>"
    for s in stock_sigs:
        md_today.append(f"| {s['signal_time']} | **BUY {s['option']}** | {s.get('opt_entry') or '-'} | "
                        f"{s.get('opt_sl') or '-'} | {s.get('opt_tp') or '-'} | {s.get('result')} |")
    done = [s for s in saved.values() if s.get("result") in ("TP", "SL", "TIME") and not s.get("blocked")]
    pn = [_pnl(s) for s in done]
    total = sum(p for p in pn if p is not None)
    today_sigs = [s for s in store.today_signals(saved, today) if not s.get("blocked")]
    opn = sum(1 for s in saved.values() if s.get("result") == "OPEN" and journal.status_of(s) == "Sent") + _swing_open_n()
    kpis = "".join([
        _kpi("Signals today", str(len(today_sigs)), f"{len(blocked)} stock breakouts skipped by filters"),
        _kpi("Open / waiting", str(opn), "options and swing, paper"),
        _kpi("Win rate", f"{st.get('win_rate', '—')}%", f"{st.get('closed', 0)} closed trades"),
        _kpi("Total R", f"{st.get('total_r', '—')}", f"max drawdown {st.get('max_dd', '—')} R", _cls(st.get("total_r"))),
        _kpi("Net P&L", _inr(total), "1 lot, after costs", _cls(total)),
    ])
    stats = (f"Signals {st.get('signals', 0)} · closed {st.get('closed', 0)} · win rate {st.get('win_rate', '—')}% · "
             f"total {st.get('total_r', '—')} R · max drawdown {st.get('max_dd', '—')} R · since {st.get('since', '—')}")
    live = "on" if "open" in market_status.lower() else ""
    nav = "".join(f"<button class='tb' data-t='{t}' onclick=\"show('{t}',1)\">{n}</button>" for t, n in
                  (("ov", "🏠 Overview"), ("idx", "📈 Index"), ("stk", "🏢 Stocks"), ("swg", "🌱 Swing"), ("trd", "🧾 Trades"),
                   ("jrn", "📓 Journal"), ("rep", "📊 Reports"), ("flt", "🔍 Filters"), ("pbk", "📘 Playbook")))
    d_idx, d_stk, d_swg = (reports._trades(saved, "Index options"), reports._trades(saved, "Stock options"), reports._swing_trades())
    sig_idx = [x for x in today_sigs if x["index"] in config.INDICES]
    sig_stk = [x for x in today_sigs if x["index"] not in config.INDICES]
    open_idx = sum(1 for x in saved.values() if x.get("result") == "OPEN" and not x.get("blocked") and x["index"] in config.INDICES)
    open_stk = sum(1 for x in saved.values() if x.get("result") == "OPEN" and not x.get("blocked") and x["index"] not in config.INDICES)
    segcards = (_segcard("idx", "Index options", "📈", d_idx, len(sig_idx), open_idx, "Nifty · Bank Nifty · Sensex")
                + _segcard("stk", "Stock options", "🏢", d_stk, len(sig_stk), open_stk, "F&O stocks, tiered")
                + _segcard("swg", "Swing trades", "🌱", d_swg, 0, _swing_open_n(), "Shares, 10-day hold"))
    today_html = "".join(_sig(x) for x in sorted(today_sigs, key=lambda z: z["signal_time"], reverse=True)) or \
        "<div class='empty'>No signal today yet. Signals only come when every filter passes.</div>"
    idx_rec, stk_rec, swg_rec = (reports.segment(saved, n) for n in reports.SEGMENTS)
    swing, why = _swing(), _why(saved, today)
    legend = _legend()
    open_html, health_html = _open_positions(saved), _health(out, market_status, now)
    tdf, tall = journal.all_trades(saved), journal.all_trades(saved, "all")
    trades_html, journal_html, reports_html, playbook_html = (journal.trades_page(tall), journal.journal_page(tdf, saved),
                                                              journal.reports_page(tdf), journal.playbook_page())
    filters_html = journal.filters_page(tall)
    (DOCS / "trades.csv").write_text(journal.csv_text(tall), encoding="utf-8")
    extra_js = journal.JS
    cand = html.escape(cand)
    page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="60">
<title>{config.APP_NAME}</title><style>{CSS}</style></head><body><div class="wrap">
<header><div class="brand"><div class="logo">📈</div><div><h1>{config.APP_NAME}</h1>
<div class="sub">Nifty · Bank Nifty · Sensex · F&amp;O stocks · swing</div></div></div>
<div class="pill"><span class="dot {live}"></span>{market_status.replace('🟢 ', '').replace('⚪ ', '')} · {upd} IST<span id="pg-age" data-ts="{int(now.timestamp())}"></span></div></header>
<div class="nav">{nav}</div>
<div class="pn" id="p-ov"><h2>Overview</h2><div class="lead">Everything at a glance. Tap a card to open that segment.</div>
<div class="kpis">{kpis}</div>
<div class="grid">{segcards}</div>
<div class="sec">Today's signals</div><div class="card">{today_html}</div>
<div class="sec">Open positions</div>{open_html}
<div class="sec">System and Telegram</div>{health_html}</div>
<div class="pn" id="p-idx"><h2>📈 Index options</h2><div class="lead">Nifty, Bank Nifty, Sensex. Opening-range break on wide-range days. Buy calls or puts only.</div>
<div class="sec">Live now</div><div class="grid">{cards}</div>
<div class="sec">Record (paper trades)</div>{idx_rec}</div>
<div class="pn" id="p-stk"><h2>🏢 Stock options</h2><div class="lead">F&amp;O stock breakouts, graded Strong / Average / Weak.</div>
<div class="sec">How to read the labels</div>{legend}
<div class="sec">Live now</div><div class="card"><div class="mute">Being checked now: {cand}</div>{stock_html}</div>
<div class="sec">Why no signal?</div>{why}
<div class="sec">Record (paper trades)</div>{stk_rec}</div>
<div class="pn" id="p-swg"><h2>🌱 Swing trades</h2><div class="lead">Shares, not options. Leader pullbacks (RSI2 below 2), limit buy 2% under the close, 10-day hold.</div>
<div class="sec">Open and waiting</div>{swing}
<div class="sec">Record</div>{swg_rec}</div>
<div class="pn" id="p-trd"><h2>🧾 Trades</h2><div class="lead">Every alerted trade, newest first. Filter by segment, result or tier, or search a name.</div>{trades_html}</div>
<div class="pn" id="p-jrn"><h2>📓 Trading journal</h2>{journal_html}</div>
<div class="pn" id="p-rep"><h2>📊 Reports</h2><div class="lead">All segments together, net of costs, 1 lot, paper trades.</div>{reports_html}</div>
<div class="pn" id="p-flt"><h2>🔍 Filters</h2>{filters_html}</div>
<div class="pn" id="p-pbk"><h2>📘 Playbook</h2>{playbook_html}</div>
<footer>Updated about every 5 minutes during market hours. Max {S['max_trades_per_day']} index trades and {config.STOCKS['max_trades_per_day']} stock trades a day,
index entries until {S['last_entry']}, stock entries until {config.STOCKS['last_entry']}. Paper trading only, not investment advice.</footer>
</div><script>
function show(t,sc){{document.querySelectorAll('.pn').forEach(e=>e.style.display=e.id=='p-'+t?'block':'none');
document.querySelectorAll('.nav .tb').forEach(b=>b.classList.toggle('on',b.dataset.t==t));
try{{history.replaceState(null,'','#'+t)}}catch(e){{}}if(sc)window.scrollTo(0,0)}}
{extra_js}
(function(){{var e=document.getElementById('pg-age');if(!e)return;function u(){{var m=Math.round((Date.now()/1000-(+e.dataset.ts))/60);e.textContent=m>=1?' · page built '+m+' min ago':''}}u();setInterval(u,30000)}})();
var _t=location.hash.slice(1);show(['ov','idx','stk','swg','trd','jrn','rep','flt','pbk'].indexOf(_t)>=0?_t:'ov',0);
</script></body></html>"""
    # The legacy renderer remains intact; only its output route changes.
    from .live_dashboard import route_html

    path = DOCS / "legacy.html"
    path.write_text(page, encoding="utf-8")
    (DOCS / "index.html").write_text(route_html(), encoding="utf-8")
    md = [f"# 📈 {config.APP_NAME} — Live", "", f"**Last update:** {upd} IST · {market_status}", "",
          "## Today's signals", ""]
    if md_today:
        md += ["| Time | Signal | Premium entry | Premium SL | Premium target | Result |",
               "|---|---|---|---|---|---|", *md_today]
    else:
        md.append("No signal yet today.")
    md += ["", "## Paper trading record", "", stats, "",
           "_Updated about every 5 minutes during market hours. Full page: `docs/index.html`._"]
    (config.ROOT / "LIVE.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return path
