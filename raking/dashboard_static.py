"""Phone-first static GitHub Pages renderer for the public snapshot only."""
from __future__ import annotations

import html
from collections import defaultdict
from typing import Any, Mapping


TABS = (
    ("overview", "Overview"),
    ("index", "Index options"),
    ("stock", "Stock options"),
    ("swing", "Swing"),
    ("filters", "Filters"),
    ("health", "Health"),
    ("reports", "Reports"),
)


def _e(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _money(value: Any) -> str:
    if value is None:
        return "Unavailable"
    return f"₹{float(value):+,.0f}"


def _number(value: Any, suffix: str = "") -> str:
    return "Unavailable" if value is None else f"{float(value):,.1f}{suffix}"


def _metric(label: str, value: str, detail: str = "") -> str:
    return (
        "<article class='metric'><div class='label'>" + _e(label) + "</div>"
        "<div class='value'>" + _e(value) + "</div><div class='detail'>" + _e(detail) + "</div></article>"
    )


def _empty(message: str) -> str:
    return "<p class='empty'>" + _e(message) + "</p>"


def _table(rows: list[Mapping[str, Any]], columns: tuple[tuple[str, str], ...]) -> str:
    if not rows:
        return _empty("No records in this snapshot.")
    head = "".join("<th scope='col'>" + _e(label) + "</th>" for label, _ in columns)
    body = []
    for row in rows:
        cells = "".join("<td>" + _e(row.get(key) if row.get(key) is not None else "—") + "</td>"
                        for _, key in columns)
        body.append("<tr>" + cells + "</tr>")
    return "<div class='table-wrap'><table><thead><tr>" + head + "</tr></thead><tbody>" + "".join(body) + "</tbody></table></div>"


def _signal_rows(rows: list[Mapping[str, Any]]) -> str:
    safe_rows = []
    for row in rows:
        safe_rows.append({
            "day": row.get("day"),
            "instrument": row.get("symbol") or row.get("index") or "—",
            "group": row.get("group"),
            "side": row.get("side"),
            "result": row.get("result") or "—",
            "entry": row.get("entry"),
            "exit": row.get("exit"),
            "net": _money(row.get("pnl_net")) if row.get("pnl_net") is not None else "—",
        })
    return _table(safe_rows, (
        ("Date", "day"), ("Instrument", "instrument"), ("Group", "group"),
        ("Side", "side"), ("Result", "result"), ("Entry", "entry"),
        ("Exit", "exit"), ("Net P&L", "net"),
    ))


def _grouped_reasons(rows: list[Mapping[str, Any]]) -> str:
    counts: dict[str, int] = defaultdict(int)
    for row in rows:
        reason = str(row.get("block_reason") or "Reason not supplied")
        counts[reason] += 1
    if not counts:
        return _empty("No blocked records in this snapshot.")
    items = "".join(
        "<li><span>" + _e(reason) + "</span><strong>" + str(count) + "</strong></li>"
        for reason, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    )
    return "<ul class='reason-list'>" + items + "</ul>"


def _swing(view: Mapping[str, Any]) -> str:
    swing = view.get("swing") or {}
    if not swing.get("available"):
        return _empty("Swing data unavailable in this snapshot.")
    records = list(swing.get("records") or [])
    if not records:
        return _empty("No swing records in this snapshot.")
    rows = [{
        "date": row.get("signal_date"),
        "symbol": row.get("symbol"),
        "strength": row.get("strength"),
        "status": row.get("status"),
        "entry": row.get("entry"),
        "stop": row.get("sl"),
        "target": row.get("tp"),
        "result": row.get("result"),
        "net": _money(row.get("net_pnl")) if row.get("net_pnl") is not None else "—",
    } for row in records]
    return _table(rows, (
        ("Signal date", "date"), ("Symbol", "symbol"), ("Strength", "strength"),
        ("Status", "status"), ("Entry", "entry"), ("Stop", "stop"),
        ("Target", "target"), ("Result", "result"), ("Net P&L", "net"),
    ))


def _monthly_report(trades: list[Mapping[str, Any]]) -> str:
    months: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for trade in trades:
        day = trade.get("day")
        if isinstance(day, str) and len(day) >= 7:
            months[day[:7]].append(trade)
    if not months:
        return _empty("Monthly results unavailable: no closed trades are present.")
    rows = []
    for month, items in sorted(months.items()):
        values = [item.get("pnl_net") for item in items]
        if any(value is None for value in values):
            net = win = pf = "Unavailable"
        else:
            net_value = sum(float(value) for value in values)
            gains = sum(float(value) for value in values if value > 0)
            losses = -sum(float(value) for value in values if value < 0)
            net = _money(net_value)
            win = f"{sum(float(value) > 0 for value in values) / len(values) * 100:.1f}%"
            pf = f"{gains / losses:.2f}" if losses else "—"
        rows.append({"month": month, "trades": len(items), "net": net, "win": win, "pf": pf})
    return _table(rows, (
        ("Month", "month"), ("Closed trades", "trades"), ("Net P&L", "net"),
        ("Win rate", "win"), ("Profit factor", "pf"),
    ))


def _tab_sections(view: Mapping[str, Any]) -> dict[str, str]:
    today = view.get("today") or {}
    today_rows = [row for row in today.get("signals") or [] if not row.get("block_reason")]
    blocked = list((view.get("filters") or {}).get("blocked") or [])
    eligible_count = len(today_rows)
    blocked_today = [row for row in (today.get("signals") or []) if row.get("block_reason")]
    health = view.get("health") or {}
    feeds = health.get("feeds") or {}
    feed_rows = [{"feed": name, "status": status} for name, status in sorted(feeds.items())]
    health_html = (
        "<p class='status-line'>" + _e(health.get("status", "unavailable").replace("_", " ")) + "</p>"
        + _table(feed_rows, (("Feed", "feed"), ("Status", "status")))
    )
    filter_html = (
        "<h3>Blocked</h3>" + _grouped_reasons(blocked)
        + "<h3>Weak</h3>" + _empty("Unavailable: the snapshot contract has no separate weak-filter classification.")
        + "<h3>Failed</h3>" + _empty("Unavailable: the snapshot contract has no separate failed-filter classification.")
        + "<h3>Unconfirmed</h3>" + _empty("Unavailable: the snapshot contract has no separate unconfirmed-filter classification.")
    )
    net = _money(view.get("net_pnl")) if view.get("net_pnl") is not None else "Unavailable"
    win = _number(view.get("win_rate"), "%") if view.get("win_rate") is not None else "Unavailable"
    pf = _number(view.get("profit_factor")) if view.get("profit_factor") is not None else "Unavailable"
    open_count = view.get("open_trades")
    health_label = health.get("status", "unavailable").replace("_", " ")
    reason_counts: dict[str, int] = defaultdict(int)
    for row in blocked_today:
        reason_counts[str(row.get("block_reason") or "reason unavailable")] += 1
    reason_summary = ", ".join(
        f"{reason} ({count})" for reason, count in
        sorted(reason_counts.items(), key=lambda item: (-item[1], item[0]))
    )
    why = (
        f"{eligible_count} eligible signal(s) recorded today."
        if eligible_count else
        (f"No eligible signals today; {len(blocked_today)} blocked: {reason_summary}."
         if blocked_today else "No eligible signals are recorded for this snapshot date.")
    )
    overview = (
        "<div class='metrics'>"
        + _metric("Today's signals", str(eligible_count), str(today.get("date") or "Date unavailable"))
        + _metric("Open trades", str(open_count) if open_count is not None else "Unavailable", "Snapshot count")
        + _metric("Blocked today", str(len(blocked_today)), "See Filters for reason counts")
        + _metric("Net P&L after costs", net, f"snapshot pnl_net · {view.get('net_pnl_trade_count', 0)} closed trades")
        + _metric("Win rate", win, f"{view.get('net_pnl_trade_count', 0)} closed trades")
        + _metric("Profit factor", pf, "Based on net P&L")
        + "</div><div class='banner'>" + _e(health_label) + "</div>"
        + "<p class='explain'>" + _e(why) + "</p>"
        + "<h3>Today's eligible signals</h3>" + _signal_rows(today_rows)
        + "<h3>Open positions</h3>"
        + _signal_rows([row for row in (view.get("index_options") or []) + (view.get("stock_options") or [])
                        if row.get("result") == "OPEN"])
    )
    reports = (
        "<div class='metrics'>"
        + _metric("Closed trades", str(len(view.get("closed_trades") or [])), "Snapshot history")
        + _metric("Win rate", win, "Net P&L based")
        + _metric("Profit factor", pf, "Net P&L based")
        + _metric("Maximum drawdown", "Unavailable", "Snapshot has no ordered equity curve")
        + "</div><h3>Monthly results</h3>" + _monthly_report(list(view.get("closed_trades") or []))
    )
    return {
        "overview": overview,
        "index": _signal_rows(list(view.get("index_options") or [])),
        "stock": _signal_rows(list(view.get("stock_options") or [])),
        "swing": _swing(view),
        "filters": filter_html,
        "health": health_html,
        "reports": reports,
    }


def render_static_page(view: Mapping[str, Any]) -> str:
    """Render a self-contained page using only the already-validated snapshot view."""
    status = view.get("status", "unavailable")
    if status == "unavailable":
        body = (
            "<div class='banner unavailable'>Dashboard unavailable</div>"
            + _empty("A valid committed docs/snapshot.json is not available. No live-store fallback was used.")
        )
        built = "Unavailable"
        snapshot_id = "Unavailable"
    else:
        sections = _tab_sections(view)
        buttons = "".join(
            "<button type='button' class='tab' data-tab='" + key + "' aria-controls='panel-" + key
            + "' aria-selected='" + ("true" if index == 0 else "false") + "'>"
            + _e(label) + "</button>"
            for index, (key, label) in enumerate(TABS)
        )
        panels = "".join(
            "<section class='panel' id='panel-" + key + "' role='tabpanel' " +
            ("" if index == 0 else "hidden") + "><h2>" + _e(label) + "</h2>" + sections[key] + "</section>"
            for index, (key, label) in enumerate(TABS)
        )
        freshness = "Stale snapshot" if status == "stale" else "Snapshot current"
        age = view.get("age_minutes")
        built = "Unavailable" if age is None else f"{max(0, int(age))} min ago"
        snapshot_id = view.get("snapshot_id") or "Unavailable"
        body = (
            "<div class='banner " + ("stale" if status == "stale" else "ok") + "'>" + freshness + "</div>"
            + "<nav class='tabs' aria-label='Dashboard sections'>" + buttons + "</nav>" + panels
        )
    return """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#080d18">
<title>Raking Trading Dashboard</title>
<style>
:root{color-scheme:dark;--bg:#080d18;--panel:#111b2d;--line:#26334b;--text:#edf2fb;--muted:#9aa8bd;--gold:#e2bd70;--green:#42d6a0;--red:#ff7182}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:16px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
main{width:min(1100px,100%);margin:auto;padding:18px 14px 40px}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;margin-bottom:14px}
h1{font-size:1.35rem;margin:0}.meta{color:var(--muted);font-size:.78rem;overflow-wrap:anywhere}
h2{font-size:1.05rem;margin:14px 0;color:var(--gold)}h3{font-size:.82rem;margin:22px 0 8px;color:var(--gold)}
.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:10px;margin:14px 0}
.metric{background:var(--panel);border:1px solid var(--line);border-radius:13px;padding:12px;min-width:0}
.label{color:var(--muted);font-size:.72rem}.value{font-size:1.22rem;font-weight:750;overflow-wrap:anywhere}.detail{color:var(--muted);font-size:.72rem}
.banner{border:1px solid var(--line);border-radius:10px;padding:9px 12px;margin:10px 0;background:#18243a;text-transform:capitalize}
.banner.ok{border-color:#42d6a055;color:var(--green)}.banner.stale,.banner.unavailable{border-color:#ffbd5955;color:#ffcf7a}
.tabs{display:flex;gap:7px;overflow-x:auto;padding:8px 0 12px;position:sticky;top:0;background:var(--bg);z-index:2}
.tab{flex:0 0 auto;border:1px solid var(--line);border-radius:999px;background:var(--panel);color:var(--muted);padding:8px 13px;font:inherit;font-size:.82rem}
.tab[aria-selected=true]{border-color:var(--gold);color:var(--gold)}
.panel{background:#0d1524;border:1px solid var(--line);border-radius:14px;padding:12px;margin-top:8px}
.panel[hidden]{display:none}.empty,.explain{color:var(--muted);font-size:.84rem}
.table-wrap{width:100%;overflow-x:auto;border:1px solid var(--line);border-radius:10px}
table{width:100%;border-collapse:collapse;font-size:.8rem}th,td{text-align:left;padding:9px 8px;border-bottom:1px solid var(--line);white-space:nowrap}
th{color:var(--muted);font-weight:600}tbody tr:last-child td{border-bottom:0}
.reason-list{list-style:none;padding:0;margin:0}.reason-list li{display:flex;justify-content:space-between;gap:12px;padding:8px 2px;border-bottom:1px solid var(--line)}
.status-line{text-transform:capitalize;font-weight:700}
footer{margin-top:22px;color:var(--muted);font-size:.72rem}
@media(max-width:600px){main{padding:12px 10px 28px}h1{font-size:1.15rem}.metrics{grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}.metric{padding:10px}.value{font-size:1.05rem}.panel{padding:10px}.tab{padding:7px 11px;font-size:.78rem}}
</style></head><body><main>
<header><div><h1>Raking Trading Dashboard</h1><div class="meta">Paper trading · snapshot-backed reporting only</div></div>
<div class="meta">Built <strong>""" + _e(built) + """</strong><br>Snapshot <span>""" + _e(snapshot_id) + """</span></div></header>
""" + body + """
<footer>Read-only public snapshot. This page does not access live stores or place orders.</footer>
</main><script>
(function(){
 const tabs=[...document.querySelectorAll('.tab')];
 tabs.forEach(tab=>tab.addEventListener('click',()=>{
   tabs.forEach(item=>item.setAttribute('aria-selected',String(item===tab)));
   document.querySelectorAll('.panel').forEach(panel=>{
     panel.hidden=panel.id!=='panel-'+tab.dataset.tab;
   });
 }));
})();
</script></body></html>
"""
