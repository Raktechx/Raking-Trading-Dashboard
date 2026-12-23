"""Snapshot-only Streamlit renderer for the Raking dashboard.

The renderer consumes the same validated public snapshot aggregation as the
static page. It never reads live stores, scanner state, strategy settings or
credentials.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

import pandas as pd
import streamlit as st

from .dashboard_data import DEFAULT_SNAPSHOT_PATH, load_dashboard_snapshot


_SIGNAL_COLUMNS = {
    "day": "Day",
    "signal_time": "Time",
    "index": "Index",
    "symbol": "Symbol",
    "side": "Side",
    "grade": "Grade",
    "score": "Score",
    "entry": "Entry",
    "result": "Result",
    "r": "R",
    "pnl_net": "Net P&L",
    "block_reason": "Block reason",
    "tg_state": "Alert status",
    "result_state": "Result alert",
    "rules_version": "Rules version",
}
_TRADE_COLUMNS = {
    "day": "Day",
    "index": "Index",
    "symbol": "Symbol",
    "side": "Side",
    "result": "Result",
    "r": "R",
    "pnl_net": "Net P&L",
    "rules_version": "Rules version",
}
_BLOCKED_COLUMNS = {
    "signal_time": "Time",
    "index": "Index",
    "symbol": "Symbol",
    "group": "Group",
    "grade": "Grade",
    "score": "Score",
    "block_reason": "Block reason",
    "alt_result": "Alternative result",
    "alt_r": "Alternative R",
}


def _table(rows: Iterable[Mapping[str, Any]], columns: Mapping[str, str]) -> None:
    records = list(rows)
    if not records:
        st.info("No recorded rows in this snapshot.")
        return
    frame = pd.DataFrame(records)
    available = [key for key in columns if key in frame.columns]
    if not available:
        st.info("These fields are unavailable in the current snapshot contract.")
        return
    st.dataframe(
        frame[available].rename(columns={key: columns[key] for key in available}),
        hide_index=True,
        use_container_width=True,
    )


def _metric(label: str, value: Any, help_text: str | None = None) -> None:
    if value is None:
        st.metric(label, "Unavailable", help=help_text)
    elif isinstance(value, float):
        st.metric(label, f"{value:,.2f}", help=help_text)
    else:
        st.metric(label, value, help=help_text)


def _status_banner(view: Mapping[str, Any]) -> None:
    status = view.get("status")
    if status == "unavailable":
        st.error("Dashboard unavailable — the committed snapshot is missing or invalid. No live-data fallback is used.")
        return
    age = view.get("age_minutes")
    age_label = f"{age:.0f} min ago" if isinstance(age, (int, float)) else "age unavailable"
    st.caption(f"Snapshot built {age_label} · rules version {view.get('rules_version') or 'unavailable'}")
    if status == "stale":
        st.warning("Snapshot is stale (older than 10 minutes). Figures are shown with this warning.")
    else:
        st.success("Snapshot current")


def _overview(view: Mapping[str, Any]) -> None:
    today = view.get("today") or {}
    cols = st.columns(4)
    with cols[0]:
        _metric("Today's signals", today.get("count"))
    with cols[1]:
        _metric("Open trades", view.get("open_trades"))
    with cols[2]:
        _metric("Net P&L", view.get("net_pnl"), "Only reported when every closed trade has net P&L.")
    with cols[3]:
        _metric("Win rate", view.get("win_rate"), "Closed trades with complete net P&L.")
    cols2 = st.columns(3)
    with cols2[0]:
        _metric("Profit factor", view.get("profit_factor"))
    with cols2[1]:
        _metric("Closed trades in P&L", view.get("net_pnl_trade_count"))
    with cols2[2]:
        _metric("Drawdown", view.get("drawdown"), "Unavailable: snapshot has no ordered equity curve.")
    st.subheader("Today's signals")
    _table(today.get("signals") or [], _SIGNAL_COLUMNS)
    st.subheader("Open trades")
    opened = [
        row for row in view.get("closed_trades", [])
        if row.get("result") == "OPEN"
    ]
    # Open rows are part of signals; use those instead of closed-trade records.
    opened = [
        row for row in (today.get("signals") or [])
        if row.get("result") == "OPEN"
    ]
    _table(opened, _SIGNAL_COLUMNS)


def _health(view: Mapping[str, Any]) -> None:
    health = view.get("health") or {}
    status = health.get("status")
    if status == "all_ok":
        st.success("All available feeds OK")
    elif status == "attention_needed":
        st.warning("Attention needed — one or more feeds are stale, unavailable or reporting an error.")
    else:
        st.info("Health unavailable")
    feeds = health.get("feeds") or {}
    if feeds:
        st.dataframe(
            pd.DataFrame([{"Feed": name, "Status": value} for name, value in sorted(feeds.items())]),
            hide_index=True,
            use_container_width=True,
        )
    else:
        st.caption("No feed health fields are available.")


def render(snapshot_path: str = str(DEFAULT_SNAPSHOT_PATH)) -> None:
    """Render the Streamlit dashboard from one committed snapshot only."""
    st.title("Raking · Trader dashboard")
    view = load_dashboard_snapshot(snapshot_path, stale_after_minutes=10)
    _status_banner(view)

    if view.get("status") == "unavailable":
        st.caption(f"Reason: {view.get('reason') or 'unknown'}")
        st.info("The page will populate after a valid committed snapshot is published.")
        return

    tabs = st.tabs(["Overview", "Index options", "Stock options", "Swing", "Filters", "Health"])
    with tabs[0]:
        _overview(view)
    with tabs[1]:
        st.subheader("Index options")
        _table(view.get("index_options") or [], _SIGNAL_COLUMNS)
    with tabs[2]:
        st.subheader("Stock options")
        _table(view.get("stock_options") or [], _SIGNAL_COLUMNS)
    with tabs[3]:
        st.subheader("Swing")
        swing = view.get("swing") or {}
        if not swing.get("available"):
            st.info("Swing data unavailable in this snapshot.")
        else:
            _table(
                swing.get("records") or [],
                {
                    "signal_date": "Signal date",
                    "symbol": "Symbol",
                    "side": "Side",
                    "strength": "Strength",
                    "status": "Status",
                    "entry": "Entry",
                    "sl": "Stop",
                    "tp": "Target",
                    "exit": "Exit",
                    "exit_date": "Exit date",
                    "result": "Result",
                    "r": "R",
                    "net_pnl": "Net P&L",
                    "net_return_pct": "Net return %",
                    "quantity": "Quantity",
                },
            )
    with tabs[4]:
        st.subheader("Blocked signals")
        _table(view.get("filters", {}).get("blocked") or [], _BLOCKED_COLUMNS)
        st.subheader("Weak signals")
        st.info("Unavailable — the public snapshot contract does not encode weak classification independently.")
        st.subheader("Failed alerts")
        st.info("Unavailable — failed-delivery classification is not independently represented in this snapshot view.")
        st.subheader("Unconfirmed alerts")
        st.info("Unavailable — unconfirmed-delivery classification is not independently represented in this snapshot view.")
    with tabs[5]:
        st.subheader("Feed health")
        _health(view)
