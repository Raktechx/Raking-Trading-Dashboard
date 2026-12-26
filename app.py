"""Raking the Trader - online dashboard (no settings, fully automatic).

The GitHub scanner (scan_once.py) updates data/signals.json, data/live_state.json and
data/signal_log.xlsx every 5 minutes; this page only shows them, refreshing itself every 60 s.
"""
from __future__ import annotations

from pathlib import Path
import json
import time

import pandas as pd
import requests
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components
from streamlit_autorefresh import st_autorefresh

import importlib

from raking import analysis, config, journal, site, store

# The cloud host keeps imported modules in memory between code updates; reload them so
# a new app.py never runs against an old copy of the raking package.
for _m in (config, store, analysis):
    importlib.reload(_m)
from raking.config import STRATEGY as S  # noqa: E402

st.set_page_config(page_title=config.APP_NAME, page_icon="📈", layout="wide", initial_sidebar_state="collapsed")
st_autorefresh(interval=60_000, key="auto")
st.markdown("""
<style>
:root{--bg:#070b14;--panel:#0e1524;--panel2:#121b2e;--line:#1f2a42;--txt:#e8edf7;--mut:#8793ab;--up:#22c58b;--dn:#f0556a;--acc:#5b8def;--warn:#e8b84a;--gold:#d9b46a}
html,body,[data-testid="stAppViewContainer"]{background:radial-gradient(1200px 600px at 10% -10%,#14213d 0,#070b14 55%) fixed}
[data-testid="stHeader"]{background:transparent}
[data-testid="stSidebar"], [data-testid="collapsedControl"] {display:none}
.block-container{padding-top:.8rem;max-width:1500px}
*{font-variant-numeric:tabular-nums}
html,body,[class*="css"]{font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
h3{font-size:.8rem!important;letter-spacing:.16em;text-transform:uppercase;color:var(--gold)!important;border-bottom:0;padding-bottom:6px;margin-top:1.4rem!important;display:flex;align-items:center;gap:10px}
h3:after{content:"";flex:1;height:1px;background:linear-gradient(90deg,var(--line),transparent)}
.topbar{display:flex;align-items:center;justify-content:space-between;background:linear-gradient(135deg,#142038,#0b1120);border:1px solid var(--line);border-radius:16px;padding:12px 18px;margin-bottom:12px;box-shadow:0 8px 30px #00000040}
.brand{font-size:1.15rem;font-weight:800;letter-spacing:.06em;color:#fff}.brand span{color:var(--gold)}
.pill{display:inline-block;padding:4px 12px;border-radius:999px;font-size:.75rem;font-weight:700;margin-left:6px;border:1px solid var(--line);background:#0e1829;color:var(--mut)}
.pill.on{color:var(--up);border-color:#22c58b55;background:#22c58b14}.pill.off{color:var(--mut)}
.kpis{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:10px;margin-bottom:8px}
.kpi{background:linear-gradient(180deg,var(--panel2),var(--panel));border:1px solid var(--line);border-radius:16px;padding:12px 14px}
.kpi .l{font-size:.68rem;color:var(--mut);text-transform:uppercase;letter-spacing:.09em}
.kpi .v{font-size:1.4rem;font-weight:800;color:var(--txt);margin-top:4px;white-space:nowrap}
.kpi .s{font-size:.72rem;color:var(--mut)}
.up{color:var(--up)!important}.dn{color:var(--dn)!important}
.card{border-radius:16px;padding:14px 18px;margin-bottom:12px;border:1px solid var(--line);background:linear-gradient(180deg,var(--panel2),var(--panel))}
.ce{border-left:4px solid var(--up)}.pe{border-left:4px solid var(--dn)}.wait{border-left:4px solid #475569}
.big{font-size:1.05rem;font-weight:700}.muted{color:var(--mut);font-size:.82rem}
.lv{display:inline-block;margin-right:16px;margin-top:6px}.lv b{font-size:1.05rem}
.ok{color:var(--up)}.no{color:#64748b}.warn{color:var(--warn)}.tm{font-size:.68rem;color:var(--mut)}
.tag{display:inline-block;padding:2px 9px;border-radius:99px;background:#1a2540;font-size:.72rem;margin-left:6px}
.ts{display:inline-block;padding:2px 10px;border-radius:99px;background:#22c58b18;color:var(--up);font-weight:600}
.tops,.blot{width:100%;border-collapse:collapse;font-size:.8rem}
.tops th,.tops td,.blot th,.blot td{padding:8px 8px;border-bottom:1px solid #16203a;text-align:left;white-space:nowrap}
.tops th,.blot th{color:var(--mut);font-weight:500;font-size:.68rem;text-transform:uppercase;letter-spacing:.09em;background:transparent}
.blot tr:hover td{background:#121b2e}
.tier{display:inline-block;padding:2px 9px;border-radius:99px;font-size:.7rem;font-weight:700;margin-left:6px}
.tier.Strong{background:#22c58b22;color:var(--up)}.tier.Average{background:#e8b84a22;color:var(--warn)}.tier.Weak{background:#8793ab22;color:var(--mut)}
[data-testid="stMetric"]{background:linear-gradient(180deg,var(--panel2),var(--panel));border:1px solid var(--line);border-radius:16px;padding:10px 14px}
[data-testid="stMetricLabel"]{color:var(--mut)!important;text-transform:uppercase;font-size:.7rem!important;letter-spacing:.08em}
.stTabs [data-baseweb="tab-list"]{gap:6px;border-bottom:1px solid var(--line)}
.stTabs [data-baseweb="tab"]{background:transparent;border-radius:99px;padding:6px 16px;font-weight:600;color:var(--mut)}
.stTabs [aria-selected="true"]{background:#d9b46a1f;color:var(--gold)}
.stTabs [data-baseweb="tab-highlight"]{background:transparent}
@media (max-width:900px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}.topbar{flex-direction:column;align-items:flex-start;gap:6px}}
</style>""", unsafe_allow_html=True)


# Read the newest scan straight from GitHub (the scanner commits every few minutes), so the page
# never waits for the hosting service to redeploy. Falls back to the copy bundled with the app.
RAW = "https://raw.githubusercontent.com/Raktechx/Raking-Trading-Dashboard/{}/data/"


@st.cache_data(ttl=75, show_spinner=False)
def head_sha() -> str:
    """Newest commit id. A file read by commit id skips GitHub's 5-minute file cache."""
    try:
        r = requests.get("https://api.github.com/repos/Raktechx/Raking-Trading-Dashboard/commits/main",
                         headers={"Accept": "application/vnd.github.sha"}, timeout=5)
        if r.ok and len(r.text.strip()) == 40:
            return r.text.strip()
    except requests.RequestException:
        pass
    return "main"


@st.cache_data(ttl=20, show_spinner=False)
def fetch_json(name: str, bucket: int):
    try:
        r = requests.get(RAW.format(head_sha()) + name, timeout=8)
        if r.ok:
            return r.json()
    except (requests.RequestException, ValueError):
        pass
    return None


def load_state() -> dict:
    live = fetch_json("live_state.json", int(time.time() // 30))
    if isinstance(live, dict):
        return live
    try:
        return json.loads((config.DATA_DIR / "live_state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load_signals() -> dict:
    live = fetch_json("signals.json", int(time.time() // 30))
    if isinstance(live, dict) and all(isinstance(v, dict) for v in live.values()):
        return live
    try:
        return store.load()
    except store.StoreCorrupt as e:
        st.error(f"DATA INTEGRITY ERROR: the saved trades file is unreadable ({e}). "
                 "Do not trust any trade or position list until it is fixed.")
        st.stop()   # never show an empty list as if there were no open trades


saved = load_signals()
state = load_state()
now = pd.Timestamp.now(tz=config.TZ)
today = str(now.date())




def signal_card(s: dict) -> None:
    cls = "ce" if s["side"] == "CE" else "pe"
    res = s.get("result") or "OPEN"
    badge = {"TP": "🎯 Target hit", "SL": "🛑 SL hit", "TIME": f"⏱️ Closed {S['exit_time']} ({s.get('r')}R)",
             "OPEN": "🟡 Trade open"}.get(res, res)
    qline = ""
    if s.get("tier"):
        qline += (f"<div style='margin-top:6px'><span class='tier {s['tier']}'>{s['tier']}</span>"
                  f"<span class='muted'> {s.get('itm_option') or ''} {('· premium ₹' + str(s['itm_premium'])) if s.get('itm_premium') else ''}</span></div>")
    if s.get("grade"):
        n = s.get("score_notes") or {}
        col = {"A": "#16c784", "B": "#f5c542", "C": "#ea3943"}.get(s["grade"], "#999")
        notes = "".join(f"<div class='muted'>➕ {x}</div>" for x in n.get("plus", [])) + \
            "".join(f"<div class='muted'>➖ {x}</div>" for x in n.get("minus", []))
        qline += (f"<div style='margin-top:6px'><span class='ts' style='border:1px solid {col};color:{col}'>"
                 f"Grade {s['grade']} · {s['score']}/100</span>{notes}</div>")
    result_delivery = journal.result_delivery_status(s)
    if result_delivery:
        qline += f"<div class='muted' style='margin-top:4px'>Result alert: {result_delivery}</div>"
    pb_tag = "<span class='tag'>↩️ Pullback</span>" if s.get("setup") == "Pullback" else ""
    exit_txt = f" · exit ₹{s['opt_exit']} at {s.get('exit_time')}" if s.get("opt_exit") else ""
    st.markdown(
        f"<div class='card {cls}'><div class='big'>BUY {s['option']}<span class='tag'>exp {s.get('expiry')}</span>"
        f"{pb_tag}</div>"
        f"<div style='margin-top:6px'><span class='ts'>⏰ {s['day']} {s['signal_time']}</span> "
        f"<span class='muted'>alert sent {str(s.get('created_at') or '')[11:19]} · {badge}{exit_txt}</span></div>"
        f"{qline}"
        f"<span class='lv'>Entry <b>₹{s.get('opt_entry')}</b></span>"
        f"<span class='lv'>SL <b style='color:#ea3943'>₹{s.get('opt_sl')}</b></span>"
        f"<span class='lv'>Target <b style='color:#16c784'>₹{s.get('opt_tp')}</b></span>"
        + (f"<span class='lv'>1 lot <b>{s['lot_size']} qty</b></span>"
           f"<span class='lv'>Capital/lot <b>₹{float(s['opt_entry']) * s['lot_size']:,.0f}</b></span>"
           if s.get('lot_size') and s.get('opt_entry') else "") +
        
        f"<div style='margin-top:8px;font-size:.88rem'>{'<br>'.join('✅ ' + r for r in s.get('reasons', []))}</div></div>",
        unsafe_allow_html=True)


def checklist(label: str, chk: dict | None) -> None:
    body = "<div class='muted'>No signal yet — waiting for all conditions together.</div>"
    if chk:
        for side in ("CE", "PE"):
            items = " · ".join(f"<span class='{'ok' if v else 'no'}'>{'●' if v else '○'} {k}</span>"
                               for k, v in chk[side].items())
            body += f"<div style='margin-top:4px'><b>{side}</b>: {items}</div>"
        body += f"<div class='muted' style='margin-top:4px'>as of {chk['time']} · price {chk['price']:.1f} · VWAP {chk['vwap']:.1f}</div>"
    st.markdown(f"<div class='card wait'><div class='big'>{label}</div>{body}</div>", unsafe_allow_html=True)


def chart(idx: str, c: dict, sigs: list[dict]) -> go.Figure:
    x = pd.to_datetime(c["bar_close"])
    fig = go.Figure()
    fig.add_candlestick(x=x, open=c["open"], high=c["high"], low=c["low"], close=c["close"], name="Price",
                        increasing_line_color="#16c784", decreasing_line_color="#ea3943")
    fig.add_scatter(x=x, y=c["vwap"], name="VWAP", line=dict(color="#f5c542", width=1.6))
    fig.add_scatter(x=x, y=c["ema_f"], name="EMA 20", line=dict(color="#4ea8ff", width=1))
    fig.add_scatter(x=x, y=c["ema_s"], name="EMA 50", line=dict(color="#c084fc", width=1))
    orb = [i for i, t in enumerate(x) if t.strftime("%H:%M") <= "09:30"]
    if orb:
        for y, nm in ((max(c["high"][i] for i in orb), "Range high"), (min(c["low"][i] for i in orb), "Range low")):
            fig.add_hline(y=y, line_dash="dot", line_color="#94a3b8", annotation_text=nm)
    for s in sigs:
        t = pd.Timestamp(f"{s['day']} {s['signal_time']}")
        fig.add_vline(x=t, line_color="#16c784" if s["side"] == "CE" else "#ea3943", line_dash="dash")
        fig.add_annotation(x=t, y=max(c["high"]), text=f"{s['side']} {s['signal_time']}", showarrow=False,
                           yshift=10, font=dict(color="#ffffff"))
    fig.update_layout(title=f"{config.label(idx)} · 5-min (future price)", height=380, template="plotly_dark",
                      margin=dict(l=10, r=10, t=40, b=10), xaxis_rangeslider_visible=False,
                      legend=dict(orientation="h", y=1.12))
    return fig


# ------------------------------------------------------------------ all books: index, stocks
todays = store.today_signals(saved, today)


def _backtest_all() -> dict | None:
    """Win rate, avg R and profit factor of the 'ALL' row in data/backtest_summary.txt."""
    try:
        for line in (config.DATA_DIR / "backtest_summary.txt").read_text(encoding="utf-8").splitlines():
            p = line.split()
            if p and p[0] == "ALL":
                return {"win": float(p[3]), "avg_r": float(p[8]), "pf": float(p[14])}
    except (OSError, ValueError, IndexError):
        pass
    return None


book = []      # every closed trade: one row per trade, 1 lot, after costs
for s in saved.values():
    if s.get("result") in analysis.CLOSED and not s.get("blocked"):
        book.append({"day": s["day"], "time": s.get("signal_time", ""), "exit": s.get("exit_time") or "",
                     "book": "Index" if s["index"] in config.INDICES else "Stocks",
                     "inst": config.label(s["index"]), "option": s.get("option"), "side": s.get("side"),
                     "entry": s.get("opt_entry"), "out": s.get("opt_exit"), "result": s.get("result"),
                     "r": float(s.get("r") or 0), "pnl": analysis.net_pnl(s) or 0.0, "lot": s.get("lot_size")})
bk = pd.DataFrame(book, columns=["day", "time", "exit", "book", "inst", "option", "side", "entry", "out",
                                 "result", "r", "pnl", "lot"])

run = []       # every open trade with live premium
for s in todays:
    if s.get("result") == "OPEN" and s.get("opt_entry"):
        e, px, lot = float(s["opt_entry"]), s.get("ltp"), s.get("lot_size")
        run.append({"Book": "Index" if s["index"] in config.INDICES else "Stocks", "Instrument": config.label(s["index"]),
                    "Option": s["option"], "Since": s["signal_time"], "Entry": e, "LTP": px, "SL": s.get("opt_sl"),
                    "Target": s.get("opt_tp"), "Qty": lot,
                    "P&L": round((float(px) - e) * lot) if px and lot else None, "Updated": s.get("ltp_time") or "-"})
td = bk[bk["day"] == today]
open_pnl = sum(r["P&L"] or 0 for r in run)
eq_daily = bk.groupby("day")["pnl"].sum().sort_index()
cum = eq_daily.cumsum()
max_dd = float((cum - cum.cummax()).min()) if len(cum) else 0.0
gain, loss = bk.loc[bk["pnl"] > 0, "pnl"].sum(), -bk.loc[bk["pnl"] <= 0, "pnl"].sum()
pf = gain / loss if loss > 0 else None


def _c(v: float) -> str:
    return "up" if v > 0 else "dn" if v < 0 else ""


def _rs(v: float) -> str:
    return ("+" if v > 0 else "-" if v < 0 else "") + f"₹{abs(v):,.0f}"


# ------------------------------------------------------------------ top bar
nse_on = "open" in str(state.get("market", "")).lower()
h1, h2 = st.columns([5, 1])
h1.markdown(
    f"<div class='topbar'><div class='brand'>RAKING<span>·</span>TRADER <span style='font-size:.7rem;color:#8b97a8;"
    f"font-weight:600;letter-spacing:.1em'>OPTIONS DESK</span></div><div>"
    f"<span class='pill {'on' if nse_on else 'off'}'>● NSE {'OPEN' if nse_on else 'CLOSED'}</span>"
    ""
    f"<span class='pill'>🕒 {now:%a %d %b · %H:%M} IST</span>"
    f"<span class='pill'>Scan {str(state.get('updated') or state.get('checked_at') or '—')[11:16] or '—'}</span>"
    "</div></div>", unsafe_allow_html=True)
if h2.button("🔄 Refresh", width="stretch"):
    fetch_json.clear()
    head_sha.clear()
    st.rerun()
bad = {k: v for k, v in (state.get("status") or {}).items() if not str(v).startswith("OK")}
for k, v in bad.items():
    st.warning(f"{config.label(k)}: {v}")

(tab_today, tab_desk, tab_idx, tab_stk, tab_swing, tab_trd, tab_jrn, tab_rep, tab_flt, tab_pbk, tab_log,
 tab_rules) = st.tabs(["Today", "Live desk", "Index", "Stocks", "Swing", "Trades", "Journal",
                       "Reports", "Filters", "Playbook", "Analytics", "Strategy"])

with tab_desk:
    t_pnl = float(td["pnl"].sum())
    t_win = (td["pnl"] > 0).mean() * 100 if len(td) else None
    a_win = (bk["pnl"] > 0).mean() * 100 if len(bk) else None
    tiles = [
        ("Day P&L (net)", _rs(t_pnl), _c(t_pnl), f"{len(td)} closed · {td['r'].sum():+.1f}R"),
        ("Open P&L", _rs(open_pnl), _c(open_pnl), f"{len(run)} running"),
        ("Day win rate", f"{t_win:.0f}%" if t_win is not None else "—", "",
         f"{int((td['pnl'] > 0).sum())}W / {int((td['pnl'] <= 0).sum())}L"),
        ("Total P&L (net)", _rs(float(bk["pnl"].sum())), _c(float(bk["pnl"].sum())), f"{len(bk)} trades · {bk['r'].sum():+.1f}R"),
        ("Win rate", f"{a_win:.0f}%" if a_win is not None else "—", "", "all books"),
        ("Profit factor", f"{pf:.2f}" if pf else "—", "", "gross win / gross loss"),
        ("Max drawdown", _rs(max_dd), "dn" if max_dd < 0 else "", "daily equity"),
    ]
    st.markdown("<div class='kpis'>" + "".join(
        f"<div class='kpi'><div class='l'>{l}</div><div class='v {c}'>{v}</div><div class='s'>{s}</div></div>"
        for l, v, c, s in tiles) + "</div>", unsafe_allow_html=True)
    st.caption("All P&L is for 1 lot per trade after brokerage, taxes and 1% slippage. "
               "Paper-trading record, not advice.")
    from raking import swing_tab
    importlib.reload(swing_tab).health(fetch_json, state)


def _site_page(body: str, height: int) -> None:
    """Show one page of the GitHub Pages dashboard here too (same HTML, same styles, same data)."""
    doc = (f"<!DOCTYPE html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,"
           f"initial-scale=1'><style>{site.CSS}body{{background:#070b14}}</style></head><body><div class='wrap'>"
           f"{body}</div><script>{journal.JS}</script></body></html>")
    if hasattr(st, "iframe"):   # newer Streamlit; components.html is being removed there
        st.iframe(doc, height=height)
    else:
        components.html(doc, height=height, scrolling=True)


with tab_today:
    try:
        _dash = (Path(__file__).parent / "docs" / "index.html").read_text(encoding="utf-8")
        if hasattr(st, "iframe"):
            st.iframe(_dash, height=2600)
        else:
            components.html(_dash, height=2600, scrolling=True)
    except OSError:
        st.caption("Dashboard page not built yet.")

try:
    _act = store.active(saved)
    _tdf, _tall = journal.all_trades(_act), journal.all_trades(_act, "all")
    _pages = {
        "trd": ("<h2>Trades</h2><div class='lead'>Every alerted trade, newest first. Filter by segment, result "
                "or tier, or search a name.</div>" + journal.trades_page(_tall), 1500),
        "jrn": ("<h2>Journal</h2>" + journal.journal_page(_tdf, _act), 2200),
        "rep": ("<h2>Reports</h2><div class='lead'>All segments together, net of costs, 1 lot, paper trades.</div>"
                + journal.reports_page(_tdf), 2200),
        "flt": ("<h2>Filters</h2>" + journal.filters_page(_tall), 1800),
        "pbk": ("<h2>Playbook</h2>" + journal.playbook_page(), 1800),
    }
except Exception as _e:   # never let one page break the app
    _pages = {k: (f"<div class='empty'>This page could not be built: {type(_e).__name__}</div>", 300)
              for k in ("trd", "jrn", "rep", "flt", "pbk")}
for _tab, _k in ((tab_trd, "trd"), (tab_jrn, "jrn"), (tab_rep, "rep"), (tab_flt, "flt"), (tab_pbk, "pbk")):
    with _tab:
        _site_page(*_pages[_k])
with tab_swing:
    swing_tab.render(fetch_json)

# ------------------------------------------------------------------ desk: positions, today's blotter, equity, books
with tab_desk:
    st.markdown("### Open positions")
    if run:
        rows = "".join(
            f"<tr><td>{r['Book']}</td><td><b>{r['Option']}</b></td><td>{r['Since']}</td><td>{r['Entry']:.1f}</td>"
            f"<td><b>{r['LTP'] if r['LTP'] is not None else '—'}</b></td><td class='dn'>{r['SL']}</td>"
            f"<td class='up'>{r['Target']}</td><td>{r['Qty']}</td>"
            f"<td class='{_c(r['P&L'] or 0)}'><b>{_rs(r['P&L'] or 0)}</b></td><td class='tm'>{r['Updated']}</td></tr>"
            for r in run)
        st.markdown("<table class='blot'><tr><th>Book</th><th>Contract</th><th>Since</th><th>Entry</th><th>LTP</th>"
                    "<th>SL</th><th>Target</th><th>Qty</th><th>P&L (1 lot)</th><th>Upd</th></tr>" + rows + "</table>",
                    unsafe_allow_html=True)
        st.caption("LTP refreshes every minute (index/stock).")
    else:
        st.markdown("<div class='card wait'><div class='muted'>Flat — no open positions.</div></div>",
                    unsafe_allow_html=True)

    c1, c2 = st.columns([3, 2])
    with c1:
        st.markdown("### Equity curve (all books, net)")
        if len(cum):
            fig = go.Figure()
            fig.add_bar(x=eq_daily.index, y=eq_daily.values, name="Day P&L",
                        marker_color=["#16c784" if v > 0 else "#ea3943" for v in eq_daily.values], opacity=.55)
            fig.add_scatter(x=cum.index, y=cum.values, name="Cumulative", line=dict(color="#3b82f6", width=2.5))
            fig.update_layout(height=280, template="plotly_dark", paper_bgcolor="#111827", plot_bgcolor="#111827",
                              margin=dict(l=10, r=10, t=10, b=10), legend=dict(orientation="h", y=1.12),
                              yaxis_title="₹")
            st.plotly_chart(fig, width="stretch", key="eq_all")
        else:
            st.caption("Builds up after the first closed trade.")
    with c2:
        st.markdown("### Books")
        rows = []
        for name in ("Index", "Stocks"):
            b_all, b_td = bk[bk["book"] == name], td[td["book"] == name]
            rows.append({"Book": name, "Today": round(float(b_td["pnl"].sum())), "Trades": len(b_all),
                         "Win %": round((b_all["pnl"] > 0).mean() * 100) if len(b_all) else None,
                         "R": round(float(b_all["r"].sum()), 1), "Total ₹": round(float(b_all["pnl"].sum()))})
        bdf = pd.DataFrame(rows)
        st.dataframe(bdf.style.format({"R": "{:+.1f}", "Today": "{:,.0f}", "Total ₹": "{:,.0f}", "Win %": "{:.0f}"},
                                      na_rep="—").map(lambda v: "color:#16c784" if isinstance(v, (int, float)) and v > 0 else
                                   "color:#ea3943" if isinstance(v, (int, float)) and v < 0 else "",
                                   subset=["Today", "Total ₹"]), hide_index=True, width="stretch")

    st.markdown("### Today's executions")
    if len(td):
        ic = {"TP": "🎯", "SL": "🛑"}
        rows = "".join(
            f"<tr><td>{r.time}→{r.exit}</td><td>{r.book}</td><td><b>{r.option}</b></td>"
            f"<td class='{'up' if r.side == 'CE' else 'dn'}'>{r.side}</td>"
            f"<td>{'' if pd.isna(r.entry) or r.entry is None else r.entry}</td>"
            f"<td>{'' if pd.isna(r.out) or r.out is None else r.out}</td>"
            f"<td>{ic.get(r.result, '⏱️')} {r.result}</td><td class='{_c(r.r)}'>{r.r:+.1f}R</td>"
            f"<td class='{_c(r.pnl)}'><b>{_rs(r.pnl)}</b></td></tr>"
            for r in td.sort_values("time", ascending=False).itertuples())
        st.markdown("<table class='blot'><tr><th>Time</th><th>Book</th><th>Contract</th><th>Side</th><th>Entry</th>"
                    "<th>Exit</th><th>Result</th><th>R</th><th>Net P&L</th></tr>" + rows + "</table>",
                    unsafe_allow_html=True)
    else:
        st.markdown("<div class='card wait'><div class='muted'>No closed trade today yet.</div></div>",
                    unsafe_allow_html=True)
    nblk = len([s for s in store.today_signals(saved, today, include_blocked=True) if s.get("blocked")])
    st.caption(f"🛡️ Quality pre-check: only grade A signals are alerted. Blocked today: {nblk} (tracked in the Journal "
               "and the Excel log).")

# ------------------------------------------------------------------ indices
with tab_idx:
    cols = st.columns(len(config.INDICES))
    for col, idx in zip(cols, config.INDICES):
        with col:
            st.markdown(f"### {config.label(idx)}")
            sigs = store.today_signals(saved, today, idx)
            for s in reversed(sigs):
                signal_card(s)
            if not any(s.get("result") == "OPEN" for s in sigs):
                checklist("Live checklist", (state.get("checks") or {}).get(idx))

with tab_stk:
    st.markdown("### Stock options")
    top = state.get("top_stocks") or []
    if top:
        st.caption(f"Top {len(top)} F&O stocks right now (ranked by strength, refreshed every 5 minutes) "
                   "- each one gets the full signal check. A signal needs every rule plus grade A:")
        today_by = {}
        for s in store.today_signals(saved, today, include_blocked=True):
            today_by[s["index"]] = s   # latest signal of the day per stock

        n_all = len(top)   # 27 Nov: list only stocks with a sent grade A (80+) signal today
        top = [r for r in top if (g := today_by.get(r["symbol"])) and not g.get("blocked")
               and (g.get("score") or 0) >= config.STOCKS.get("min_score", 80)]
        if not top:
            st.info(f"No grade A (80+) stock signal yet today. {n_all} strong stocks are being checked.")

        def _grade(sym: str) -> str:
            s = today_by.get(sym)
            if not s:
                return "<span class='no'>—</span>"
            g = s.get("grade") or "?"
            col = {"A": "ok", "B": "warn", "C": "dn"}.get(g, "no")
            what = "⛔" if s.get("blocked") else {"TP": "🎯", "SL": "🛑", "OPEN": "✅"}.get(s.get("result"), "✅")
            return f"<b class='{col}'>{g}</b> {what}<br><span class='tm'>{s.get('signal_time', '')}</span>"

        def _rules(r: dict) -> str:
            n = r.get("rules")
            cur = "<span class='no'>—</span>" if n is None else f"<span class='{'ok' if n == 3 else 'no'}'>{n}/3</span>"
            at = r.get("rules3_at")
            return cur + (f"<br><span class='tm'>3/3 {at}</span>" if at else "")

        def _vol(r: dict) -> str:
            v = r.get("vol_x")
            return "<span class='no'>—</span>" if v is None else f"<span class='{'ok' if v > 1 else 'no'}'>{v}×</span>"

        rows = "".join(
            f"<tr><td>{i + 1}</td><td><b>{r['symbol']}</b></td>"
            f"<td class='{'ok' if r['side'] == 'CE' else 'dn'}'>{'CE ▲' if r['side'] == 'CE' else 'PE ▼'}</td>"
            f"<td>{r['ltp']:,.1f}</td><td>{r['day_pct']:+.2f}%</td><td><b>{r['strength']:.0f}</b></td>"
            f"<td>{_vol(r)}</td><td>{_rules(r)}</td><td>{_grade(r['symbol'])}</td></tr>"
            for i, r in enumerate(top))
        st.markdown("<table class='tops'><tr><th>#</th><th>Stock</th><th>Side</th><th>Price</th>"
                    f"<th>Day</th><th>Str</th><th>Vol</th><th>Rules</th><th>Grade</th></tr>{rows}</table>"
                    "<div class='muted' style='margin-top:4px'>Vol = latest candle volume vs 20-candle average. "
                    "Rules = trend + range break + volume met now; time below = first time all 3 lined up today. "
                    "Then the option chain is checked and the signal gets a grade (time = signal time): "
                    "<b class='ok'>A</b> = sent to Telegram, only grade A (80+) signals are listed.</div>",
                    unsafe_allow_html=True)
    else:
        st.caption("Being checked now: " + (", ".join(state.get("candidates") or []) or "—"))
    stock_sigs = [s for s in todays if s["index"] not in config.INDICES]
    for s in reversed(stock_sigs):
        signal_card(s)
    if not stock_sigs:
        st.markdown("<div class='card wait'><div class='muted'>No stock option signal yet today.</div></div>",
                    unsafe_allow_html=True)

with tab_idx:
    for idx, c in (state.get("charts") or {}).items():
        if c.get("close"):
            st.plotly_chart(chart(idx, c, store.today_signals(saved, today, idx)), width="stretch", key=f"c_{idx}")
    st.caption("Updates by itself: the scanner runs every 5 minutes (Mon–Fri 9:15–3:30) and this page reloads "
               "every 60 seconds. Signal numbers never change once shown.")

# ------------------------------------------------------------------ log & analysis
with tab_log:
    df = analysis.frame(saved)
    if df.empty:
        st.info("No signals yet. Every signal and its result will appear here, with timestamps, as the "
                "live market runs. Paper-trading results build up automatically.")
    else:
        f1, f2, f3 = st.columns(3)
        inst = f1.multiselect("Instrument", sorted(df["instrument"].unique()))
        side = f2.multiselect("Side", ["CE", "PE"])
        days = f3.date_input("Dates", value=(pd.to_datetime(df["day"]).min().date(), now.date()))
        d = df.copy()
        if inst:
            d = d[d["instrument"].isin(inst)]
        if side:
            d = d[d["side"].isin(side)]
        if isinstance(days, tuple) and len(days) == 2:
            d = d[(d["day"] >= str(days[0])) & (d["day"] <= str(days[1]))]
        dall, d = d, analysis.sent(d)
        a, b = analysis.stats(d), analysis.stats(d, "alt_r")
        m = st.columns(6)
        m[0].metric("Closed trades", a["trades"])
        m[1].metric("Win rate", f"{a['win_rate']}%" if a["win_rate"] is not None else "—",
                    help=f"Index target 1:{S['reward_risk']:g}: break-even win rate about {100 / (1 + S['reward_risk']):.0f}%.")
        m[2].metric("Total R", a["total_r"])
        m[3].metric("Average R", a["avg_r"] if a["avg_r"] is not None else "—")
        m[4].metric("Max drawdown", f"{a['max_dd']} R")
        m[5].metric("Profit factor", a["pf"] or "—")
        st.caption(f"Exit test — Method A (current): {a['total_r']} R over {a['trades']} trades · "
                   f"Method B (option-candle SL): {b['total_r']} R over {b['trades']} trades")
        eq = analysis.equity(d)
        if not eq.empty:
            fig = go.Figure(go.Scatter(x=eq["Trade"], y=eq["Cumulative R"], mode="lines+markers",
                                       text=eq["When"], line=dict(color="#16c784")))
            fig.update_layout(height=260, template="plotly_dark", margin=dict(l=10, r=10, t=10, b=10),
                              xaxis_title="Trade #", yaxis_title="Cumulative R")
            st.plotly_chart(fig, width="stretch", key="eq")
            fdd = go.Figure(go.Scatter(x=eq["Trade"], y=eq["Drawdown R"], mode="lines", fill="tozeroy",
                                       text=eq["When"], line=dict(color="#ea3943")))
            fdd.update_layout(height=180, template="plotly_dark", margin=dict(l=10, r=10, t=10, b=10),
                              xaxis_title="Trade #", yaxis_title="Drawdown R")
            st.plotly_chart(fdd, width="stretch", key="dd")
        dd_ = analysis.daily(d)
        if not dd_.empty:
            sk = analysis.streaks(d)
            k = st.columns(4)
            k[0].metric("Green days", f"{int((dd_['R'] > 0).sum())} / {len(dd_)}")
            k[1].metric("Best day", f"{dd_['R'].max():+.1f} R")
            k[2].metric("Worst day", f"{dd_['R'].min():+.1f} R")
            k[3].metric("Longest win / loss run", f"{sk['win']} / {sk['loss']}")
            fd = go.Figure(go.Bar(x=dd_["day"], y=dd_["R"],
                                  marker_color=["#16c784" if v > 0 else "#ea3943" for v in dd_["R"]]))
            fd.update_layout(height=200, template="plotly_dark", margin=dict(l=10, r=10, t=10, b=10),
                             yaxis_title="R per day")
            st.plotly_chart(fd, width="stretch", key="daily")
        fo = d[d["result"].isin(analysis.CLOSED)]
        if fo["pnl_fut"].notna().any():
            c1, c2 = st.columns(2)
            c1.metric("Options P&L (1 lot, net)", f"₹{fo['pnl_net'].sum():+,.0f}")
            c2.metric("Same signals as FUTURES (1 lot, net, paper)", f"₹{fo['pnl_fut'].sum():+,.0f}",
                      help="Futures at the alert's future entry/SL/target, after costs and 0.05% slippage a side. "
                           "2022-26 research: futures made money every year on these signals; bought options "
                           "only under fair option pricing. Futures need ~₹1 lakh margin per stock lot.")
        bt = _backtest_all()
        if bt and a["trades"]:
            st.markdown("**Live vs backtest** — if live falls far below the backtest, the edge may be fading.")
            st.dataframe(pd.DataFrame({"": ["Win rate %", "Average R", "Profit factor"],
                                       "Live (paper)": [a["win_rate"], a["avg_r"], a["pf"]],
                                       "Backtest (1 yr)": [bt["win"], bt["avg_r"], bt["pf"]]}),
                         hide_index=True, width="stretch")
        st.markdown("**Quality pre-check** — sent (grade A) vs blocked signals. Blocked ones are never alerted, "
                    "but their result is still tracked to prove the filter works.")
        st.dataframe(analysis.breakdown(dall, "status"), hide_index=True, width="stretch")
        b1, b2 = st.columns(2)
        b1.markdown("**By instrument**")
        b1.dataframe(analysis.breakdown(d, "instrument"), hide_index=True, width="stretch")
        b2.markdown("**By signal hour**")
        b2.dataframe(analysis.breakdown(d, "hour"), hide_index=True, width="stretch")
        b5, b6 = st.columns(2)
        b5.markdown("**By type (index / stock)**")
        b5.dataframe(analysis.breakdown(d, "group"), hide_index=True, width="stretch")
        b6.markdown("**By grade (all signals, sent + blocked)**")
        b6.dataframe(analysis.breakdown(dall, "grade"), hide_index=True, width="stretch")
        if d["rules_version"].notna().any():
            st.markdown("**By rules version** — compare results only within one version")
            st.dataframe(analysis.breakdown(d.fillna({"rules_version": "before versioning"}), "rules_version"),
                         hide_index=True, width="stretch")
        b3, b4 = st.columns(2)
        b3.markdown("**By side**")
        b3.dataframe(analysis.breakdown(d, "side"), hide_index=True, width="stretch")
        b4.markdown("**By weekday**")
        b4.dataframe(analysis.breakdown(d, "weekday"), hide_index=True, width="stretch")
        st.markdown("**All signals (newest first)**")
        st.dataframe(dall[[c for c, _ in analysis.COLUMNS]].rename(columns=dict(analysis.COLUMNS)),
                     hide_index=True, width="stretch")
    xl = store.LOG_XLSX
    if xl.exists():
        st.download_button("⬇️ Download Excel log (signals + analysis sheets)", xl.read_bytes(), "signal_log.xlsx")

# ------------------------------------------------------------------ rules
with tab_rules:
    import pullback_alerts as _sw   # swing rules live in pullback_alerts.py
    C_ = config.STOCKS
    st.caption(f"Every value below is read from the live settings · rules version {config.RULES_VERSION} · "
               "full history and backtests: STRATEGY.md")
    st.markdown(f"""
#### 1 · Index options (Nifty 50, Bank Nifty, Sensex) · intraday option buying
**BUY CE — all together:** price above VWAP and EMA20 > EMA50{' and the 15-min trend up' if S['htf_trend'] else ''} ·
ATM call long build-up (premium and OI up) · put writing at ATM and 2 strikes below · after 9:30 the 9:15–9:30 high
breaks with volume above the 20-candle average · SL previous candle low · target **1:{S['reward_risk']:g}**.
**BUY PE:** the mirror image.
**Wide-range days only:** the 9:15–9:30 range must be at least **{S.get('min_or_width_atr') or 0}× the 14-day daily ATR**
(narrow days rarely move enough to pay for a bought option).
Entries {S['entry_start']}–{S['last_entry']} · closed at {S['exit_time']} · grade A (score ≥ {S['min_quality']}) only.

#### 2 · Stock options (top {len(C_['whitelist'])} F&O stocks) · intraday option buying
Same entry rules as indexes, target **1:{C_['strategy']['reward_risk']:g}**, entries until {C_['last_entry']}, sides {'/'.join(C_.get('sides', ['CE', 'PE']))}, plus:
- SL **{C_['min_risk_pct']}–{C_['max_risk_pct']}%** from entry · grade score ≥ {C_['min_score']}
- stock moved at least **{C_['min_rel_strength']}%** more than Nifty since the open, in the trade direction
- skip if it already ran more than **{C_.get('max_prev_day_pct')}%** yesterday or is more than **{C_.get('max_vs50_pct')}%** past its 50-day average (trade direction)
- skip if Nifty has broken its opening range against the trade{'' if C_.get('block_nifty_or_against') else ' (off)'}
- skip if the stock's 20-day volatility is above **{(C_.get('max_rv20') or 0) * 100:.0f}%** a year (options too expensive)
- Nifty trend check: {'on' if C_.get('need_nifty_trend') else 'off (with/against is still logged)'}

**Both option books:** SL never tighter than {S['min_risk_atr']} ATR or {S['min_risk_pct']}% of the price; option SL at
least {S['min_opt_sl_pct']:.0f}% below the entry premium; options under ₹{S['min_premium']:.0f} skipped; alerts never older
than {S['fresh_minutes']} minutes. Signals that fail a rule are logged as **blocked** with the reason and still tracked,
so the Journal shows whether each filter helps. Risk limits: daily loss limit
{f"{S['daily_loss_limit_r']:g}R" if S.get('daily_loss_limit_r') else 'off'} · max open trades {S.get('max_open_trades') or 'off'}.

#### 3 · Swing (leader pullback, NSE shares, 1–2 weeks)
Liquid share above its 200-day average, 6-month return in the top 30%, Nifty above its 50-day average ·
RSI(2) below **{_sw.RSI_MAX}** · buy limit **{(1 - _sw.LIMIT) * 100:.0f}%** under the signal-day close, next day only ·
SL **{_sw.SL_ATR:g} ATR** · target **{_sw.TP_ATR:g} ATR** · exit at the close of day **{_sw.HOLD}** · {_sw.QTY} shares per trade.

⚠️ Paper-trading tool, not investment advice.
""")
