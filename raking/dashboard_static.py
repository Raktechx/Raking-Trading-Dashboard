"""Phone-first static GitHub Pages renderer for the public snapshot only."""
from __future__ import annotations

import html
from collections import defaultdict
from typing import Any, Mapping

from .dashboard_data import closed_record_label, complete_monthly_pnl, coverage_label, feed_rows, feed_summary, journal_rows
from .dashboard_data import open_summary, overview_rows, snapshot_time_ist
from .dashboard_recorded import (OUTCOME_COLUMNS, OUTCOME_NOTE, cohort_count_detail,
                                 recorded_cohort_summary, recorded_outcome_rows)
from .dashboard_data import data_readiness_label, pnl_readiness_label
from .dashboard_bookmarks import (PLAYBOOK_NOTE, PLAYBOOK_URL, RECORD_COLUMNS, RECORD_NOTE,
                                  WORKBOOK_NOTE, WORKBOOK_URL, trade_record_rows, trade_record_summary)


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
        if not complete_monthly_pnl(values):
            net = win = pf = "Unavailable"
        else:
            net_value = sum(float(value) for value in values)
            gains = sum(float(value) for value in values if value > 0)
            losses = -sum(float(value) for value in values if value < 0)
            net = f"₹{net_value:+,.2f}"
            if len(items) < 20:
                win = pf = "TOO SMALL"
            else:
                win = f"{sum(float(value) > 0 for value in values) / len(values) * 100:.1f}%"
                pf = f"{gains / losses:.2f}" if losses else "Unavailable"
        rows.append({"month": month, "trades": len(items), "net": net, "win": win, "pf": pf})
    return "<p>Win rate and profit factor require at least 20 closed trades per month.</p>" + _table(rows, (
        ("Month", "month"), ("Closed trades", "trades"), ("Net P&L", "net"),
        ("Win rate", "win"), ("Profit factor", "pf"),
    ))


def _tab_sections(view: Mapping[str, Any]) -> dict[str, str]:
    today = view.get("today")
    summary = overview_rows(today)
    date = today.get("date") if isinstance(today, Mapping) else None
    blocked = list((view.get("filters") or {}).get("blocked") or [])
    health_label = feed_summary(view)
    health_html = (
        "<p class='status-line'>" + _e(health_label) + "</p>"
        + _table(feed_rows(view), (("Feed", "Feed"), ("Status", "Status"),
                                   ("Last feed update", "Last feed update")))
        + "<h3 id='playbook-heading' tabindex='-1'>Playbook</h3><p>" + _e(PLAYBOOK_NOTE) + "</p>"
        + "<p>Snapshot rules version: <strong>" + _e(view.get("rules_version") or "Unknown") + "</strong></p>"
        + "<p><a href='" + _e(PLAYBOOK_URL) + "'>Canonical strategy rules and change log</a></p>"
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
    open_rows, open_detail = open_summary(view)
    open_count = str(len(open_rows)) if open_rows is not None else "Unavailable"
    eligible_label = "Unavailable" if summary.eligible_count is None else str(summary.eligible_count)
    blocked_label = "Unavailable" if summary.blocked_count is None else str(summary.blocked_count)
    readiness = data_readiness_label(view)
    pnl_readiness = pnl_readiness_label(view)
    overview = (
        ("<p class='status-line'>" + _e(readiness) + "</p>" if readiness else "")
        + "<div class='metrics'>"
        + _metric("Today's signals", eligible_label, str(date or "Date unavailable"))
        + _metric("Eligible open signals", open_count, open_detail)
        + _metric("Blocked today", blocked_label, "Snapshot date")
        + _metric("Snapshot net P&L", net, coverage_label(view))
        + _metric("Win rate", win, "Based on net P&L")
        + _metric("Profit factor", pf, "Based on net P&L")
        + "</div><div class='banner'>" + _e(health_label) + "</div>"
        + "<p class='explain'>" + _e(closed_record_label(view)) + "</p>"
        + ("<p class='explain'>" + _e(pnl_readiness.replace("below", "in Reports")) + "</p>" if pnl_readiness else "")
        + "<p class='explain'>" + _e(summary.explanation) + "</p>"
        + ("<h3>Today's eligible signals</h3>" + _signal_rows(summary.eligible) if summary.eligible else "")
        + "<h3>Eligible open signals</h3>"
        + (_signal_rows(open_rows) if open_rows is not None else _empty(open_detail))
    )
    journal = journal_rows(view)
    journal_table = _table(journal, tuple((key, key) for key in journal[0])) if journal else _empty(
        "No closed records in this snapshot."
    )
    outcomes = recorded_outcome_rows(view)
    outcome_table = (_empty("Recorded outcomes unavailable.") if outcomes is None else
                     _table(outcomes, tuple((key, key) for key in OUTCOME_COLUMNS)))
    compact = recorded_cohort_summary(view)
    compact_html = ("<div class='metrics'>" + "".join(
        _metric(row["Cohort"] + " closed records", str(row["Closed records"]), cohort_count_detail(row))
        for row in compact
    ) + "</div>") if compact else ""
    records = trade_record_rows(view)
    records_html = _empty("Option records unavailable.") if records is None else _table(
        records, tuple((key, key) for key in RECORD_COLUMNS))
    reports = (
        ("<p class='explain'>" + _e(pnl_readiness) + "</p>" if pnl_readiness else "")
        + "<p class='jump-links'><a href='#trd'>Trade records</a> · <a href='#jrn'>Journal</a> · <a href='#pbk'>Playbook</a></p>"
        + "<h3>Recorded outcomes (not net P&amp;L)</h3><p>" + _e(OUTCOME_NOTE) + "</p>"
        + compact_html + outcome_table
        + "<div class='metrics'>"
        + _metric("Closed records", str(len(view.get("closed_trades") or [])), coverage_label(view))
        + _metric("Win rate", win, "Net P&L based")
        + _metric("Profit factor", pf, "Net P&L based")
        + _metric("Maximum drawdown", "Unavailable", "Snapshot has no ordered equity curve")
        + "</div><p>" + _e(closed_record_label(view)) + "</p>"
        + "<h3>Monthly results</h3>" + _monthly_report(list(view.get("closed_trades") or []))
        + "<p><a href='" + _e(WORKBOOK_URL) + "'>Open historical Excel report</a>: " + _e(WORKBOOK_NOTE) + "</p>"
        + "<h3 id='trades-heading' tabindex='-1'>Trade records</h3><p>" + _e(RECORD_NOTE) + "</p>"
        + "<p class='status-line'>" + _e(trade_record_summary(records)) + "</p>"
        + "<div id='trade-records'><label for='record-search'>Search records</label>"
        + "<input id='record-search' type='search' placeholder='Instrument, date, status…' autocomplete='off'>"
        + "<label for='record-cohort'>Cohort</label><select id='record-cohort'>"
        + "<option value=''>All records</option><option>Unblocked</option><option>Blocked</option></select>"
        + "<p id='record-count' role='status'></p>" + records_html + "</div>"
        + "<h3 id='journal-heading' tabindex='-1'>Trading journal</h3>"
        + "<p>Closed records by signal date, including blocked signals. All columns show counts.</p>"
        + "<details id='notes'><summary>Personal notes on this browser</summary>"
        + "<p>Stored locally on this device. Use the same browser and site to reopen notes.</p>"
        + "<label>Choose a date <input id='note-date' type='date' required></label>"
        + "<button type='button' id='day-note'>Open daily note</button>"
        + "<button type='button' id='week-note'>Open week containing this date</button>"
        + "<label>Period <select id='period'></select></label>"
        + "<label>Notes <textarea id='entry' rows='4' autocomplete='off'></textarea></label>"
        + "<button type='button' id='save-note'>Save locally</button> <span id='note-status' role='status'></span>"
        + "<button type='button' id='export-notes'>Download saved notes and metadata (JSON)</button>"
        + "<small>Private file. Anyone with access to the download can read your notes.</small>"
        + "</details>" + journal_table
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
            "<button type='button' role='tab' id='tab-" + key + "' class='tab' data-tab='" + key + "' aria-controls='panel-" + key
            + "' tabindex='" + ("0" if index == 0 else "-1") + "' aria-selected='" + ("true" if index == 0 else "false") + "'>"
            + _e(label) + "</button>"
            for index, (key, label) in enumerate(TABS)
        )
        panels = "".join(
            "<section class='panel' id='panel-" + key + "' role='tabpanel' aria-labelledby='tab-" + key + "' " +
            ("" if index == 0 else "hidden") + "><h2>" + _e(label) + "</h2>" + sections[key] + "</section>"
            for index, (key, label) in enumerate(TABS)
        )
        freshness = "Stale snapshot at page build" if status == "stale" else "Snapshot current at page build"
        threshold = view.get("stale_after_minutes")
        if threshold is not None:
            freshness += f" · stale after {threshold} minutes"
        built = snapshot_time_ist(view)
        snapshot_id = view.get("snapshot_id") or "Unavailable"
        body = (
            "<div id='freshness' class='banner " + ("stale" if status == "stale" else "ok") + "'>" + freshness + "</div>"
            + "<nav role='tablist' class='tabs' aria-label='Dashboard sections'>" + buttons + "</nav>" + panels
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
.banner{border:1px solid var(--line);border-radius:10px;padding:9px 12px;margin:10px 0;background:#18243a;text-transform:none}
.banner.ok{border-color:#42d6a055;color:var(--text)}.banner.stale,.banner.unavailable{border-color:#ffbd5955;color:#ffcf7a}
.tabs{display:flex;gap:7px;overflow-x:auto;padding:8px 0 12px;position:sticky;top:0;background:var(--bg);z-index:2}
.tab{min-height:44px;cursor:pointer;flex:0 0 auto;border:1px solid var(--line);border-radius:999px;background:var(--panel);color:var(--muted);padding:8px 13px;font:inherit;font-size:.82rem}
.tab[aria-selected=true]{border-color:var(--gold);color:var(--gold)}
.tab:focus-visible{outline:2px solid var(--gold);outline-offset:-3px}.panel{overflow-wrap:anywhere;background:#0d1524;border:1px solid var(--line);border-radius:14px;padding:12px;margin-top:8px}
.panel[hidden]{display:none}.empty,.explain{color:var(--muted);font-size:.84rem}
.table-wrap{width:100%;overflow-x:auto;border:1px solid var(--line);border-radius:10px}
table{width:100%;border-collapse:collapse;font-size:.8rem}th,td{text-align:left;padding:9px 8px;border-bottom:1px solid var(--line);white-space:nowrap}
th{color:var(--muted);font-weight:600}tbody tr:last-child td{border-bottom:0}
.reason-list{list-style:none;padding:0;margin:0}.reason-list li{display:flex;justify-content:space-between;gap:12px;padding:8px 2px;border-bottom:1px solid var(--line)}
.status-line{text-transform:none;font-weight:700}
a{color:var(--gold)}#journal-heading,#trades-heading,#playbook-heading{scroll-margin-top:80px}
.jump-links a{display:inline-block;padding:8px 2px;min-height:44px}#trade-records input,#trade-records select{display:block;width:100%;min-height:44px;padding:8px;margin:4px 0 8px;color:var(--text);background:var(--panel);border:1px solid var(--line);border-radius:8px;font:inherit}#trade-records tbody tr[hidden]{display:none}#notes{margin:12px 0;padding:12px;border:1px solid var(--line);border-radius:10px}
#notes summary,#notes button,#notes select{min-height:44px;cursor:pointer}
#notes input,#notes textarea,#notes select,#notes button{box-sizing:border-box;min-width:0;display:block;width:100%;font:inherit;margin:6px 0 12px;
padding:8px;background:var(--panel);color:var(--text);border:1px solid var(--line);border-radius:8px}
footer{margin-top:22px;color:var(--muted);font-size:.72rem}
@media(max-width:600px){main{padding:12px 10px 28px}h1{font-size:1.15rem}.metrics{grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}.metric{padding:10px}.value{font-size:1.05rem}.panel{padding:10px}.tab{padding:7px 11px;font-size:.78rem}}
</style></head><body><main>
<header><div><h1>Raking Trading Dashboard</h1><div class="meta">Paper trading · snapshot-backed reporting only</div></div>
<div class="meta">Generated <strong>""" + _e(built) + """</strong><br>Snapshot <span id="snapshot-id" data-generated=""" + '"' + _e(view.get("generated_at") or "") + '"' + """>""" + _e(snapshot_id) + """</span></div></header>
""" + body + """
<footer>Read-only public snapshot. This page does not access live stores or place orders.</footer>
</main><script>
(function(){
 const tabs=[...document.querySelectorAll('.tab')];
 const stamp=document.getElementById('snapshot-id');
 const banner=document.getElementById('freshness');
 if(banner && stamp && location.protocol.startsWith('http')){
   const original=banner.textContent;
   const warn=message=>{
     banner.className='banner stale';
     banner.setAttribute('role','status');
     banner.textContent=message;
   };
   async function checkSnapshot(){
     try{
       const response=await fetch('./snapshot.json',{cache:'no-store',mode:'same-origin'});
       if(!response.ok) throw new Error();
       const current=await response.json();
       if(current.snapshot_id!==stamp.textContent || current.generated_at!==stamp.dataset.generated){
         warn('Published snapshot differs from this page. Figures below are historical.');
         return;
       }
       const age=(Date.now()-Date.parse(stamp.dataset.generated))/60000;
       if(!Number.isFinite(age) || age<0){
         warn('Snapshot age unavailable. Check the generation time.');
       }else if(age>15){
         warn('Stale snapshot · '+Math.floor(age)+' min old · stale after 15 minutes');
       }else{
         banner.className='banner ok';
         banner.textContent=original;
       }
     }catch{
       warn('Cannot verify the published snapshot. Figures below are historical.');
     }finally{
       setTimeout(checkSnapshot,60000);
     }
   }
   checkSnapshot();
 }
 tabs.forEach((tab,i)=>tab.addEventListener('keydown',event=>{
   const next={ArrowRight:(i+1)%tabs.length,ArrowLeft:(i+tabs.length-1)%tabs.length,
               Home:0,End:tabs.length-1}[event.key];
   if(!Number.isInteger(next)) return;
   event.preventDefault();
   tabs[next].focus();
   tabs[next].click();
 }));
 const notes=document.getElementById('notes');
 if(notes){
   const period=document.getElementById('period');
   const entry=document.getElementById('entry');
   const save=document.getElementById('save-note');
   const status=document.getElementById('note-status');
   const dates=Array.from(notes.nextElementSibling.querySelectorAll('tbody tr'),row=>row.cells[0].textContent);
   const keys=new Set(dates.filter(d=>/^\\d{4}-\\d{2}-\\d{2}$/.test(d)).map(d=>'rk-jd-'+d));
   const isNote=key=>/^rk-j(d-\\d{4}-\\d{2}-\\d{2}|w-\\d{4}-W\\d{2})$/.test(key);
   const date=document.getElementById('note-date');
   function openDate(weekly){
     if(period.disabled){status.textContent='Save before switching periods.';return;}
     if(!date.reportValidity() || !date.valueAsDate) return;
     let key='rk-jd-'+date.value;
     if(weekly){
       // Thursday determines the ISO week year, including at New Year.
       const d=date.valueAsDate;
       d.setUTCDate(d.getUTCDate()+4-(d.getUTCDay()||7));
       const year=d.getUTCFullYear();
       const start=new Date(d);
       start.setUTCMonth(0,1);
       const week=1+Math.floor((d-start)/604800000);
       key='rk-jw-'+String(year).padStart(4,'0')+'-W'+String(week).padStart(2,'0');
     }
     if(!isNote(key)){status.textContent='Use a four-digit year.';return;}
     if(!keys.has(key)){
       keys.add(key);
       period.add(new Option(key.slice(6),key));
     }
     period.value=key;
     loadNote();
     entry.focus();
   }
   document.getElementById('day-note').onclick=()=>openDate(false);
   document.getElementById('week-note').onclick=()=>openDate(true);
   document.getElementById('export-notes').onclick=()=>{
     try{
       const saved=Object.keys(localStorage).filter(isNote).sort();
       if(!saved.length){status.textContent='No saved notes to export.';return;}
       const records=saved.map(key=>{
         const raw=localStorage.getItem(key);
         if(key.startsWith('rk-jd-')){
           try{return {key,day:JSON.parse(raw)};}catch{return {key,raw};}
         }
         return {key,week:raw};
       });
       const file=new Blob([JSON.stringify({version:1,records},null,2)],{type:'application/json'});
       const link=document.createElement('a');
       link.href=URL.createObjectURL(file);
       link.download='raking-journal.json';
       link.click();
       setTimeout(()=>URL.revokeObjectURL(link.href),10000);
       status.textContent='Exported saved entries only. Unsaved edits are excluded.';
     }catch{status.textContent='Unable to export local notes.';}
   };
   let previous;
   function loadNote(){
     save.disabled=entry.disabled=true;
     entry.value='';
     status.textContent='';
     try{
       previous=localStorage.getItem(period.value);
       const value=period.value.startsWith('rk-jd-')?JSON.parse(previous??'{}'): {n:previous};
       if(!value || typeof value!=='object' || Array.isArray(value) ||
          (value.n!=null && typeof value.n!=='string')) throw new Error();
       entry.value=value.n??'';
       save.disabled=entry.disabled=false;
     }catch{status.textContent='Cannot read local notes. Existing data preserved.';}
   }
   notes.addEventListener('toggle',()=>{
     if(!notes.open || period.length) return;
     try{
       for(const key of Object.keys(localStorage)){
         if(isNote(key)) keys.add(key);
       }
       for(const key of [...keys].sort().reverse()) period.add(new Option(key.slice(6),key));
       if(period.length) loadNote();
       else status.textContent='No recorded dates.';
     }catch{status.textContent='Browser storage unavailable.';}
   });
   save.disabled=entry.disabled=true;
   entry.addEventListener('input',()=>{
     period.disabled=true;
     status.textContent='Save before switching periods.';
   });
   period.addEventListener('change',loadNote);
   save.addEventListener('click',()=>{
     const key=period.value;
     if(!keys.has(key)) return;
     try{
       if(localStorage.getItem(key)!==previous){
         status.textContent='Note changed in another tab. Reload before saving.';
         return;
       }
       const value=key.startsWith('rk-jd-')?JSON.stringify({...JSON.parse(previous??'{}'),n:entry.value}):entry.value;
       localStorage.setItem(key,value);
       previous=value;
       period.disabled=false;
       status.textContent='Saved on this browser.';
     }catch{status.textContent='Could not save. Check browser storage.';}
   });
 }
 const recordSearch=document.getElementById('record-search');
 const recordCohort=document.getElementById('record-cohort');
 if(recordSearch && recordCohort){
   const rows=[...document.querySelectorAll('#trade-records tbody tr')];
   const count=document.getElementById('record-count');
   function filterRecords(){
     const term=recordSearch.value.trim().toLowerCase(), cohort=recordCohort.value;
     let visible=0;
     rows.forEach(row=>{ const matches=(!cohort || row.cells[5].textContent===cohort) && (!term || row.textContent.toLowerCase().includes(term)); row.hidden=!matches; if(matches) visible++; });
     count.textContent=rows.length?`${visible} of ${rows.length} records`:'';
   }
   recordSearch.addEventListener('input',filterRecords);recordCohort.addEventListener('change',filterRecords);filterRecords();
 }
 const aliases=new Map([['ov','overview'],['idx','index'],['stk','stock'],
   ['swg','swing'],['flt','filters'],['rep','reports'],['jrn','reports'],['trd','reports'],['pbk','health']]);
 function select(tab){
   tabs.forEach(item=>{
     item.setAttribute('aria-selected',String(item===tab));
     item.tabIndex=item===tab?0:-1;
   });
   document.querySelectorAll('.panel').forEach(panel=>{
     panel.hidden=panel.id!=='panel-'+tab.dataset.tab;
   });
   const nav=tab.parentElement;
   nav.scrollLeft=tab.offsetLeft-(nav.clientWidth-tab.offsetWidth)/2;
 }
 function restore(){
   if(!tabs.length) return;
   const hash=location.hash.slice(1);
   const key=aliases.get(hash)||hash;
   select(tabs.find(tab=>tab.dataset.tab===key)||tabs[0]);
   const section=new Map([['jrn','journal-heading'],['trd','trades-heading'],['pbk','playbook-heading']]).get(hash);
   const heading=section && document.getElementById(section);
   if(heading){heading.focus({preventScroll:true});heading.scrollIntoView({block:'start'});}
 }
 tabs.forEach(tab=>tab.addEventListener('click',()=>{
   const hash='#'+(tab.dataset.tab==='overview'?'ov':tab.dataset.tab);
   if(location.hash!==hash) location.hash=hash;
   select(tab);
 }));
 window.addEventListener('hashchange',restore);
 restore();
})();
</script></body></html>
"""
