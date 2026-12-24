"""Dashboard: system health strip, and the swing tab (data/pullback_signals.json)."""
from __future__ import annotations
from typing import Callable

import time

import pandas as pd
import streamlit as st


TZ = "Asia/Kolkata"
COLORS = {"ok": ("#16c784", "#052e1a", "#14532d"), "bad": ("#ea3943", "#2a0b0e", "#7f1d1d"),
          "warn": ("#f5c542", "#2a2208", "#713f12"), "idle": ("#8b97a8", "#0f1623", "#1f2a3a")}
ICON = {"ok": "🟢", "bad": "🔴", "warn": "🟠", "idle": "⚪"}


def _ts(x):
    try:
        return pd.Timestamp(x)
    except (TypeError, ValueError):
        return None


def _px(v) -> str:
    return "" if v is None else f"{v:,.2f}"


def _inr(x: float) -> str:
    return f"{'+' if x >= 0 else '-'}₹{abs(x):,.0f}"


def _exit_by(d: str, hold: int = 10) -> str:
    """Close of the hold-th NSE trading day after d (same rule as the swing scan)."""
    try:
        from raking import holidays
        x = pd.Timestamp(d)
        for _ in range(hold):
            x += pd.Timedelta(days=1)
            while x.weekday() >= 5 or holidays.closed("NSE", x.replace(hour=12).to_pydatetime()):
                x += pd.Timedelta(days=1)
        return f"{x:%d %b}"
    except Exception:
        return "—"


def health(fetch_json: Callable[[str, int], dict | None], state: dict) -> None:
    """One line on every page: is the live options scanner working, and did the daily swing scan run?"""
    now = pd.Timestamp.now(tz=TZ).tz_localize(None)
    items = []
    chk = _ts(state.get("checked_at") or state.get("updated"))
    in_mkt = now.weekday() < 5 and (9, 20) <= (now.hour, now.minute) <= (15, 40)
    if chk is None:
        items.append(("bad", "Options scanner: no data yet"))
    elif in_mkt:
        age = (now - chk).total_seconds() / 60
        items.append(("ok", f"Options scanner live · checked {chk:%H:%M}") if age <= 15 else
                     ("bad", f"Options scanner silent for {age:.0f} min (last {chk:%H:%M})"))
    else:
        items.append(("idle", f"Options scanner idle (market closed) · last check {chk:%d %b %H:%M}"))
    sw = fetch_json("pullback_signals.json", int(time.time() // 120)) or {}
    runs, due = sw.get("runs") or [], _ts(sw.get("next_due"))
    last = runs[-1] if runs else None
    if last and last.get("status") == "ERROR":
        items.append(("bad", f"Swing scan failed {_ts(last['run_at']):%d %b %H:%M} · {str(last.get('note') or '')[:70]}"))
    elif due is not None and now > due + pd.Timedelta(hours=2):
        items.append(("warn", f"Swing scan overdue (was due {due:%d %b %H:%M})"))
    elif last:
        nxt = f" · next {due:%d %b} after close" if due is not None else ""
        items.append(("ok", f"Swing scan OK · last run {_ts(last['run_at']):%d %b %H:%M}{nxt}"))
    else:
        items.append(("idle", "Swing scan: waiting for its first logged run"))
    st.markdown(" ".join(
        f"<span class='pill' style='color:{COLORS[k][0]};background:{COLORS[k][1]};border-color:{COLORS[k][2]}'>"
        f"{ICON[k]} {t}</span>" for k, t in items), unsafe_allow_html=True)


def render(fetch_json: Callable[[str, int], dict | None]) -> None:
    """Render the existing swing view from fetched scanner JSON."""
    sw = fetch_json("pullback_signals.json", int(time.time() // 120)) or {}
    st.markdown("### Swing signals (1–2 weeks)")
    st.caption(f"Updated {sw.get('updated', '—')} IST · alerts only")
    pend, opn, cl = sw.get("pending", []), sw.get("open", []), sw.get("closed", [])
    fixed_q = int((sw.get("rules") or {}).get("qty", 10))

    def _q(t: dict, price: float) -> int:
        return int(t.get("qty") or fixed_q)
    lv = fetch_json("swing_live.json", int(time.time() // 120)) or {}
    px = lv.get("prices") or {}
    upd = _ts(lv.get("updated"))
    fresh = upd is not None and str(upd.date()) == f"{pd.Timestamp.now(tz=TZ):%Y-%m-%d}"
    if fresh:
        st.caption(f"Live prices from Upstox · updated {upd:%H:%M} IST (every 5 min in market hours)")
    else:
        st.caption("Live prices update every 5 min from 9:15 to 15:30 IST · outside market hours the last close is shown")

    # a buy order whose limit was touched today is shown as an open trade straight away (provisional until the
    # evening scan records it); fill price follows the scan's rule: the open if it opened below the limit
    today = f"{pd.Timestamp.now(tz=TZ):%Y-%m-%d}"
    if fresh:
        def _hit(x: dict) -> bool:
            q = px.get(x["sym"]) or {}
            return x.get("valid") == today and q.get("low") is not None and q["low"] <= x["limit"]
        filled = [x for x in pend if _hit(x)]
        pend = [x for x in pend if not _hit(x)]
        for x in filled:
            op = (px.get(x["sym"]) or {}).get("open")
            opn = opn + [{**x, "entry": round(min(op, x["limit"]) if op else x["limit"], 2),
                          "entry_date": f"{today} (today)", "days": 0}]

    def _ltp(sym: str):
        return (px.get(sym) or {}).get("ltp") if fresh else None

    def _chg(sym: str) -> str:
        c = (px.get(sym) or {}).get("chg_pct") if fresh else None
        return "" if c is None else f" <span class='{'up' if c >= 0 else 'dn'}'>({c:+.1f}%)</span>"

    st.markdown("**Buy orders for the next session**")
    if pend:
        def _gap(x: dict) -> str:
            p = _ltp(x["sym"])
            if p is None:
                return "—"
            g = (p / x["limit"] - 1) * 100
            return "<span class='up'>at / below entry</span>" if g <= 0 else f"{g:.1f}% above entry"
        rows = "".join(
            f"<tr><td><b>{x['sym']}</b></td><td>{x['valid']}</td><td><b>{x['limit']:,.2f}</b></td>"
            f"<td>{_q(x, x['limit'])}</td><td class='dn'>{x['sl']:,.2f}</td><td class='up'>{x['tp']:,.2f}</td>"
            f"<td>{_exit_by(x['valid'])}</td><td>{(x.get('opt') or {}).get('symbol', '—')}</td>"
            f"<td>{_px(_ltp(x['sym'])) or '—'}{_chg(x['sym'])}</td><td>{_gap(x)}</td></tr>"
            for x in pend)
        st.markdown("<table class='blot'><tr><th>Stock</th><th>Buy on</th><th>Entry</th><th>Qty</th><th>SL</th>"
                    "<th>TP</th><th>Exit by</th><th>Option (paper, exit day 5)</th><th>Live price</th><th>Distance</th></tr>" + rows + "</table>",
                    unsafe_allow_html=True)
    else:
        st.info("No pending buy orders.")
    st.markdown("**Open trades · live P&L**")
    if opn:
        def _now(t: dict) -> float:
            return _ltp(t["sym"]) or t.get("last", t["entry"])

        def _pl(t: dict) -> float:   # after ~0.3% round-trip costs, same as the closed-trade record
            return (_now(t) / t["entry"] * 0.997 - 1) * 100

        def _rs(t: dict) -> float:   # rupee P&L for the quantity shown
            return _pl(t) / 100 * t["entry"] * _q(t, t["entry"])

        pls, rss = [_pl(t) for t in opn], [_rs(t) for t in opn]
        inv = sum(t["entry"] * _q(t, t["entry"]) for t in opn)
        m = st.columns(4)
        m[0].metric("Open trades", len(opn))
        m[1].metric("Live P&L", _inr(sum(rss)), f"{sum(rss) / inv * 100:+.2f}%" if inv else None)
        m[2].metric("Invested", f"₹{inv:,.0f}")
        m[3].metric("In profit", f"{sum(p > 0 for p in pls)} / {len(pls)}")
        rows = "".join(
            f"<tr><td><b>{t['sym']}</b></td><td>{str(t['entry_date'])[:10]}</td><td>{t['entry']:,.2f}</td>"
            f"<td>{_q(t, t['entry'])}</td><td><b>{_now(t):,.2f}</b>{_chg(t['sym'])}</td>"
            f"<td class='dn'>{t['sl']:,.2f}</td><td class='up'>{t['tp']:,.2f}</td>"
            f"<td>{_exit_by(str(t['entry_date'])[:10])} ({t['days']}/10)</td>"
            f"<td class='{'up' if _pl(t) > 0 else 'dn'}'><b>{_pl(t):+.2f}%</b></td>"
            f"<td class='{'up' if _pl(t) > 0 else 'dn'}'><b>{_inr(_rs(t))}</b></td></tr>" for t in opn)
        st.markdown("<table class='blot'><tr><th>Stock</th><th>Bought</th><th>Entry</th><th>Qty</th>"
                    f"<th>{'Live price' if fresh else 'Last close'}</th><th>SL</th>"
                    "<th>TP</th><th>Exit by (day)</th><th>P&L %</th><th>P&L ₹</th></tr>" + rows + "</table>",
                    unsafe_allow_html=True)
        st.caption(f"Qty {fixed_q} shares per trade. P&L is after about 0.3% round-trip costs.")
    else:
        st.info("No open swing trades.")
    st.markdown("**Live record (closed trades)**")
    if cl:
        r = pd.Series([x["ret"] for x in cl]) * 100
        w, l = r[r > 0], r[r <= 0]
        m = st.columns(6)
        m[0].metric("Trades", len(r))
        m[1].metric("Win rate", f"{len(w) / len(r) * 100:.0f}%")
        m[2].metric("Avg win", f"{w.mean():+.1f}%" if len(w) else "—")
        m[3].metric("Avg loss", f"{l.mean():+.1f}%" if len(l) else "—")
        m[4].metric("Profit factor", f"{w.sum() / -l.sum():.2f}" if len(l) and l.sum() < 0 else "—")
        m[5].metric("Total P&L", _inr(sum(x["ret"] * x["entry"] * _q(x, x["entry"]) for x in cl)))
        rows = "".join(
            f"<tr><td><b>{x['sym']}</b></td><td>{x['entry_date']}</td><td>{x['entry']:,.2f}</td><td>{x['exit_date']}</td>"
            f"<td>{x['exit']:,.2f}</td><td>{x['why']}</td>"
            f"<td class='{'up' if x['ret'] > 0 else 'dn'}'>{x['ret'] * 100:+.1f}%</td>"
            f"<td class='{'up' if x['ret'] > 0 else 'dn'}'>{_inr(x['ret'] * x['entry'] * _q(x, x['entry']))}</td></tr>"
            for x in reversed(cl[-40:]))
        st.markdown("<table class='blot'><tr><th>Stock</th><th>Bought</th><th>Entry</th><th>Sold</th><th>Exit</th>"
                    "<th>Reason</th><th>P&L %</th><th>P&L ₹</th></tr>" + rows + "</table>", unsafe_allow_html=True)
    else:
        st.caption("No closed trades yet.")
    log, runs = sw.get("log") or [], sw.get("runs") or []
    with st.expander(f"Signal log ({len(log)} recent events) · run log ({len(runs)} runs)"):
        if log:
            rows = "".join(
                f"<tr><td>{e['date']}</td><td><b>{e['sym']}</b></td><td>{e['event']}</td>"
                f"<td>{_px(e.get('price'))}</td>"
                f"<td>{e.get('note') or ''}</td></tr>" for e in reversed(log[-40:]))
            st.markdown("<table class='blot'><tr><th>Date</th><th>Stock</th><th>Event</th><th>Price</th><th>Note</th></tr>"
                        + rows + "</table>", unsafe_allow_html=True)
        else:
            st.caption("No signal events yet.")
        if runs:
            rows = "".join(
                f"<tr><td>{r['run_at']}</td><td>{r.get('session') or ''}</td>"
                f"<td class='{'up' if r.get('status') == 'OK' else 'dn'}'>{r.get('status')}</td>"
                f"<td>{r.get('stocks') or ''}</td><td>{'' if r.get('signals') is None else r['signals']}</td>"
                f"<td>{r.get('note') or ''}</td></tr>" for r in reversed(runs[-10:]))
            st.markdown("<br><table class='blot'><tr><th>Run (IST)</th><th>Session</th><th>Status</th><th>Stocks scanned</th>"
                        "<th>Signals</th><th>Note</th></tr>" + rows + "</table>", unsafe_allow_html=True)
        st.caption("Full history is kept in data/swing_events.csv and data/swing_runs.csv.")
