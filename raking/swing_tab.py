"""Dashboard tab: daily swing signals (data/pullback_signals.json) and the monthly portfolio (data/factor_portfolio.json)."""
from __future__ import annotations

import time

import pandas as pd
import streamlit as st


def render(fetch_json) -> None:
    sw = fetch_json("pullback_signals.json", int(time.time() // 120)) or {}
    st.markdown("### Swing signals — leader pullback (cash equity, 1–2 weeks)")
    st.caption(f"Updated {sw.get('updated', '—')} IST (after each close) · buy limit 1% below the signal close · "
               "SL 3 ATR · TP 3 ATR · max 10 trading days · every signal, no cap · paper alerts only, not advice")
    pend, opn, cl = sw.get("pending", []), sw.get("open", []), sw.get("closed", [])
    st.markdown("**Buy orders for the next session**")
    if pend:
        rows = "".join(
            f"<tr><td><b>{x['sym']}</b></td><td>{x['valid']}</td><td><b>{x['limit']:,.2f}</b></td>"
            f"<td class='dn'>{x['sl']:,.2f}</td><td class='up'>{x['tp']:,.2f}</td>"
            f"<td>{(x['limit'] - x['sl']) / x['limit'] * 100:.1f}%</td><td>{x['rsi2']}</td><td>{x['r6m']:+.0f}%</td></tr>"
            for x in pend)
        st.markdown("<table class='blot'><tr><th>Stock</th><th>Valid on</th><th>Buy limit</th><th>SL</th><th>TP</th>"
                    "<th>Risk</th><th>RSI2</th><th>6m return</th></tr>" + rows + "</table>", unsafe_allow_html=True)
    else:
        st.info("No pending buy orders.")
    st.markdown("**Open trades**")
    if opn:
        def _pl(t: dict) -> float:
            return (t.get("last", t["entry"]) / t["entry"] * 0.997 - 1) * 100
        rows = "".join(
            f"<tr><td><b>{t['sym']}</b></td><td>{t['entry_date']}</td><td>{t['entry']:,.2f}</td>"
            f"<td><b>{t.get('last', t['entry']):,.2f}</b></td><td class='dn'>{t['sl']:,.2f}</td>"
            f"<td class='up'>{t['tp']:,.2f}</td><td>{t['days']}/10</td>"
            f"<td class='{'up' if _pl(t) > 0 else 'dn'}'>{_pl(t):+.1f}%</td></tr>" for t in opn)
        st.markdown("<table class='blot'><tr><th>Stock</th><th>Bought</th><th>Entry</th><th>Last close</th><th>SL</th>"
                    "<th>TP</th><th>Day</th><th>P&L</th></tr>" + rows + "</table>", unsafe_allow_html=True)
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
        m[5].metric("Avg per trade", f"{r.mean():+.2f}%")
        rows = "".join(
            f"<tr><td><b>{x['sym']}</b></td><td>{x['entry_date']}</td><td>{x['entry']:,.2f}</td><td>{x['exit_date']}</td>"
            f"<td>{x['exit']:,.2f}</td><td>{x['why']}</td>"
            f"<td class='{'up' if x['ret'] > 0 else 'dn'}'>{x['ret'] * 100:+.1f}%</td></tr>" for x in reversed(cl[-40:]))
        st.markdown("<table class='blot'><tr><th>Stock</th><th>Bought</th><th>Entry</th><th>Sold</th><th>Exit</th>"
                    "<th>Reason</th><th>Net</th></tr>" + rows + "</table>", unsafe_allow_html=True)
    else:
        st.caption("No closed trades yet. Backtest Jan 2024 – Dec 2026: ~5.5 trades a week, win 57%, "
                   "avg win +7.2% vs avg loss −5.5%, profit factor 1.73, +1.7% per trade after costs.")
    fp = fetch_json("factor_portfolio.json", int(time.time() // 600)) or {}
    st.markdown("### Monthly portfolio — momentum + low volatility (10 stocks)")
    if fp.get("holdings"):
        px = fp.get("prices", {})
        st.markdown(" · ".join(f"<b>{h}</b> {px.get(h, '')}" for h in fp["holdings"]), unsafe_allow_html=True)
        st.caption(f"Picked on {fp.get('asof', '—')} · rebalanced on the 1st of each month · equal weight · "
                   "backtest CAGR ~21% vs Nifty ~8%, worst dip ~−14%")
    else:
        st.info("Monthly portfolio not built yet.")
