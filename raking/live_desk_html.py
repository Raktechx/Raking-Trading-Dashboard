"""The same self-contained, stage-only design D document is used by both hosts."""
from __future__ import annotations

import base64
import calendar
import hashlib
import html
import json
from pathlib import Path
from typing import Any

from .master_option_study import number

ASSETS = Path(__file__).parent
NAMES = {"NIFTY": "Nifty", "BANKNIFTY": "Bank Nifty", "SENSEX": "Sensex", "STOCKS": "Stocks"}
ICONS = {
    "live": '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
    "trades": '<path d="M4 6h16M4 12h16M4 18h16M7 4v4m7 2v4m-4 4v4"/>',
    "review": '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 15l3-4 3 2 3-5"/>',
    "more": '<circle cx="5" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/>',
}


def e(value: Any) -> str:
    return html.escape("Unavailable" if value is None else str(value), quote=True)


def fmt(value, *, money=False, signed=False):
    n = number(value)
    if n is None:
        return "Unavailable"
    sign = "−" if n < 0 else "+" if n > 0 and signed else ""
    return sign + ("₹" if money else "") + f"{abs(n):,.2f}".rstrip("0").rstrip(".")


def tone(value):
    n = number(value)
    return "profit" if n is not None and n > 0 else "loss" if n is not None and n < 0 else ""


def table(rows, columns):
    return ('<div class="tablewrap" tabindex="0" role="region" aria-label="Recorded data table"><table><thead><tr>'
            + "".join(f'<th scope="col">{e(label)}</th>' for _, label in columns)
            + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{e(row.get(k))}</td>" for k, _ in columns) + "</tr>" for row in rows) + "</tbody></table></div>"
            if rows else '<p class="empty">No recorded data available.</p>')


def signal_card(r):
    return ('<article class="signal"><div class="top"><div><div class="symbol">' + e(r["symbol"]) + " · signal at " + e(r["time"])
            + '</div><div class="buy">Buy ' + e(fmt(r["strike"])) + " " + e(r["side"]) + '</div></div><span class="grade">GRADE ' + e(r["grade"]) + "</span></div>"
            + '<div class="levels">' + "".join(f'<div class="level"><div class="label">{label}</div><div class="num {cls}">{e(fmt(r[key]))}</div></div>'
                                               for key, label, cls in (("entry", "ENTRY", ""), ("stop", "STOP", "loss"), ("target", "TARGET", "profit"))) + "</div>"
            + ('<p class="signal-foot">1 lot · alert sent to Telegram · paper trade, no real order</p>' if r["quantity"] else '<p class="signal-foot">Lot unavailable · confirmed Telegram alert · paper trade, no real order</p>')
            + ('<p class="signal-foot">Recorded targets: ' + e(", ".join(fmt(x) for x in r["targets"])) + "</p>" if len(r["targets"]) > 1 else "") + "</article>")


def paper_card(r):
    entry, stop, target, mark = (number(r[k]) for k in ("entry", "stop", "target", "mark"))
    track = '<div class="track" aria-label="Stop to target levels unavailable"></div>'
    if None not in (entry, stop, target) and stop < entry < target:
        p = 100 * (entry - stop) / (target - stop)
        marker = ""
        if mark is not None:
            m = max(0.0, min(100.0, 100 * (mark-stop)/(target-stop)))
            marker = f'<span class="marker" data-current hidden style="left:{m:.2f}%" aria-label="Recorded price marker"></span>' if r["group"] != "SWING" else f'<span class="marker" style="left:{m:.2f}%" aria-label="Recorded daily mark"></span>'
        track = (f'<div class="track" aria-label="Stop to target range"><span class="loss-track" style="width:{p:.2f}%"></span>'
                 f'<span class="profit-track" style="width:{100-p:.2f}%"></span>{marker}</div>')
    option = r["group"] != "SWING"
    units = "premium pts" if option else "pts"
    move = number(r["points"])
    percent = f" · {fmt(100*move/entry, signed=True)}%" if not option and move is not None and entry is not None and entry > 0 else ""
    pairs = f'<span class="num points {tone(r["points"])}" data-current{" hidden" if option else ""}>{e(fmt(r["points"], signed=True))} {units}{e(percent)}</span>'
    net = f'<span class="num net {tone(r["net"])}" data-current hidden>{e(fmt(r["net"], money=True, signed=True))} modeled net</span>'
    attrs = f' data-option-mark="{e(r["mark_at"] or "")}" data-mark-value="{e(fmt(r["mark"]))}"' if option else ""
    line = ('<span data-mark-label>Recorded mark unavailable</span>' if option else
            f'Last recorded daily mark {e(r["mark_at"] or "Unavailable")} · verified costs unavailable')
    return (f'<article class="card paper"{attrs}><div class="top"><div><div class="title">{e(r["contract"] or r["symbol"])}</div><small>{e(r["group"])} · {e(r["date"])}</small></div>'
            '<div style="text-align:right">' + pairs + ("<br>" + net if option else "<br><small>Net unavailable</small>")
            + ('<span data-unavailable-current class="muted">Current P&L unavailable</span>' if option else "") + "</div></div>"
            + track + '<div class="track-labels">' + "".join(f"<span>{label} {e(fmt(r[key]))}</span>" for key,label in (("stop","Stop"),("entry","Entry"),("target","Target"))) + "</div>"
            + '<div class="muted">' + line + '</div><div class="muted">'
            + (f'In trade at observed mark: {e(r["minutes"])}'+(' min' if r['minutes'] is not None else '')+' · exits at stop, target or time limit' if option
               else f'Recorded holding days: {e(r["holding_days"])} · exits at stop, target or time limit')
            + "</div></article>")


def _check_side(row):
    met, known = row["met"] or 0, row["known"]
    segments = "".join('<span class="' + ("met" if i < met else "" if i < known else "unknown") + '"></span>' for i in range(6))
    text = f'{met} of 6' if known == 6 else f'{met} met · {known} known / 6' if known else "Unavailable"
    missing = ", ".join(row["missing"]) if row["missing"] else ("None recorded" if known == 6 else "Checks unavailable")
    return (f'<div class="check-side"><div class="split"><span>{e(row["side"])} · recorded</span><span class="num muted">{e(text)}</span></div>'
            f'<div class="segments" aria-label="{e(text)}">{segments}</div><p class="muted">Missing: {e(missing)}'
            + (f' · {6-known} unobserved' if known < 6 else "") + '</p>'
            f'<p class="muted" data-check-at="{e(row["observed"] or "")}">Checklist unavailable</p></div>')


def _checks(rows):
    parts = []
    for index in ("NIFTY", "BANKNIFTY", "SENSEX"):
        sides = [r for r in rows if r["index"] == index]
        known = [r for r in sides if r["known"]]
        if not known:
            block = (f'<div class="check-index"><div class="split"><h3>{e(NAMES[index])}</h3><span class="num muted">Unavailable</span></div>'
                     '<div class="check-side"><div class="segments" aria-label="Six unobserved checks">'+'<span class="unknown"></span>'*6
                     +'</div><p class="muted">Missing: no CE or PE checklist recorded.</p></div></div>')
        else:
            # Prefer a complete recorded side. Partial evidence is never described as nearest.
            complete = [r for r in known if r["known"] == 6]
            primary = max(complete or known, key=lambda r: (r["known"], r["met"]))
            other = next((r for r in sides if r["side"] != primary["side"]), None)
            block = f'<div class="check-index"><h3>{e(NAMES[index])}</h3>'+_check_side(primary)
            if other and other["known"]:
                block += f'<details class="check-other"><summary>{e(other["side"])} checklist · {e(other["met"])} of {e(other["known"])} observed met</summary>'+_check_side(other)+'</details>'
            elif other:
                block += f'<p class="muted">{e(other["side"])} checklist unavailable.</p>'
            block += "</div>"
        parts.append(block)
    return '<div class="card checks">' + "".join(parts) + "</div>"

def _today(r):
    metrics = (("TODAY NET", fmt(r["net"], money=True, signed=True), tone(r["net"])), ("TRADES", e(r["trades"]), ""),
               ("WIN / LOSS", f'{r["wins"]} / {r["losses"]}' if r["wins"] is not None and r["losses"] is not None else "Unavailable", ""))
    return '<div class="today" id="today-metrics" hidden>' + "".join(f'<div class="metric"><div class="label">{label}</div><div class="num {css}">{e(value)}</div></div>' for label,value,css in metrics) + '</div><p class="empty" id="today-stale">Today’s session evidence is unavailable. See dated reports.</p><p class="note">Options only · dated net after modeled costs; swing costs unavailable. Missing evidence is not zero.</p>'


def _trade_view(rows):
    headers = ("Instrument", "Book", "Cohort", "Day", "Status", "Entry", "Exit", "Modeled net")
    tr, cards = [], []
    for r in rows:
        attrs = f' data-trade data-search="{e(r["symbol"]+" "+r["day"])}" data-group="{e(r["group"])}" data-cohort="{e(r["cohort"])}"'
        values = [r["symbol"],r["group"],r["cohort"],r["day"],r["status"],fmt(r["entry"]),fmt(r["exit"]),fmt(r["net_pnl"],money=True,signed=True)]
        tr.append(f'<tr{attrs}>'+"".join(f"<td>{e(v)}</td>" for v in values)+"</tr>")
        cards.append(f'<article class="trade-card"{attrs}><b>{e(r["symbol"])} · {e(r["status"])}</b><b class="{tone(r["net_pnl"])}">{e(values[-1])}</b><p>{e(r["group"])} · {e(r["cohort"])} · {e(r["day"])}</p><p>Entry {e(values[5])} · Exit {e(values[6])}</p></article>')
    return ('<div class="card"><h2>RECORDED TRADES</h2><p class="note">Blocked counterfactuals are not taken trades. Paper outcomes only.</p>'
            '<div class="tools"><label>Search <input id="trade-search" type="search" maxlength="100" placeholder="Symbol or date"></label>'
            '<label>Book <select id="trade-book"><option value="">All</option><option>INDEX</option><option>STOCK</option><option>SWING</option></select></label>'
            '<label>Cohort <select id="trade-cohort"><option value="">All</option><option>unblocked-recorded</option><option>blocked-counterfactual</option><option>unknown</option></select></label></div>'
            '<p class="note" id="trade-count"></p><div class="tablewrap trade-desktop"><table><thead><tr>'
            + "".join(f'<th scope="col">{h}</th>' for h in headers) + "</tr></thead><tbody>" + "".join(tr) + '</tbody></table></div><div class="trade-mobile">' + "".join(cards) + "</div></div>")


def _calendar(days, trades):
    lookup = {r["day"]: r for r in days}
    months = sorted({r["day"][:7] for r in days} | {r["day"][:7] for r in trades}, reverse=True)[:3]
    out = []
    for month in months:
        year,m = map(int, month.split("-"))
        cells = ['<div class="weekday">'+x+'</div>' for x in ("Mon","Tue","Wed","Thu","Fri","Sat","Sun")]
        for week in calendar.Calendar().monthdayscalendar(year,m):
            for d in week:
                if not d:
                    cells.append('<div class="spacer"></div>')
                    continue
                key=f"{month}-{d:02}"
                r=lookup.get(key)
                cells.append(f'<button type="button" class="date {tone(r["net"]) if r else "none"}" data-journal-date="{e(key)}" aria-pressed="false" title="{e(key)}">{d}<b>{e(fmt(r["net"],money=True,signed=True) if r else "—")}</b></button>')
        out.append(f'<article class="card review-block"><h3>{e(month)}</h3><div class="calendar">'+"".join(cells)+"</div></article>")
    details = []
    for month in months:
        year, m = map(int, month.split("-"))
        for d in range(1, calendar.monthrange(year,m)[1]+1):
            key=f"{month}-{d:02}"
            selected = [r for r in trades if key in (r["day"],r["exit_day"])]
            rows = "".join(f'<div class="statline"><span><b>{e(r["symbol"])}</b><br>{e(r["group"])} · {e(r["cohort"])} · {e(r["status"])}</span><span class="num {tone(r["net_pnl"])}">{e(fmt(r["net_pnl"],money=True,signed=True))}</span></div>' for r in selected)
            details.append(f'<article class="card review-block" data-journal-detail="{e(key)}" hidden><h3>{e(key)} recorded events</h3>'+(rows or '<p class="note">No recorded row on this date; no inference about opportunities.</p>')+"</article>")
    return ("".join(out)+'<div id="journal-detail"><p class="note" id="journal-instruction">Choose a day to inspect its recorded rows.</p>'+"".join(details)+"</div>") if out else '<p class="empty">No dated priced journal available.</p>'


def _review(model):
    week = table(model["weekly"], (("week","Week"),("closed","Closed"),("priced","Priced"),("net","Complete modeled net INR"),("wins","Wins"),("losses","Losses")))
    discipline = table(model["discipline"], (("code","Recorded rule check"),("count","Flagged"),("evaluable","Evaluable")))
    reports = table(model["reports"], (("group","Book"),("cohort","Cohort"),("closed","Closed"),("priced_closed","Priced"),("missing_closed","Missing"),("net_pnl","Complete modeled net INR")))
    filters = "".join(f'<div class="filter-reason"><span>{e(r["reason"])}</span><b class="num">{e(r["count"])}</b></div>' for r in model["filters"])
    tabs = ("Journal","Reports","Filters","Playbook")
    nav = '<div class="subnav" aria-label="Review sections">'+"".join(f'<button type="button" data-review="{p.lower()}" aria-pressed="{str(i==0).lower()}">{p}</button>' for i,p in enumerate(tabs))+"</div>"
    return (nav+'<div data-review-panel="journal"><h3 class="subheading">Trading journal</h3><p class="note">Calendar uses dated unblocked option closures; blank dates are not evidence of no activity. Unpriced rows stay unavailable.</p>'
            +_calendar(model["days"], model["trades"])+'<div class="report-grid"><article class="card"><h3>Weekly review</h3>'+week+'</article><article class="card"><h3>Discipline evidence</h3><p class="note">Recorded policy inconsistencies, not judgments about behavior.</p>'+discipline+'</article></div></div>'
            +'<div data-review-panel="reports" hidden><article class="card"><h3>Net-of-cost reports</h3><p class="note">Do not pool blocked counterfactuals with unblocked records. Missing cost coverage suppresses complete net.</p>'+reports+'</article><article class="card review-block" style="margin-top:10px"><h3>Week by week · unblocked options</h3>'+week+'</article><article class="card"><h3>Day by day · unblocked options</h3>'+table(model["days"],(("day","Date"),("closed","Closed"),("priced","Priced"),("net","Complete modeled net INR"),("wins","Wins"),("losses","Losses")))+'</article></div>'
            +'<div data-review-panel="filters" hidden><article class="card"><h3>Filter evidence</h3><p class="note">Reasons counted from blocked records, not trades or missed profits.</p>'+(filters or '<p class="empty">No recorded block reasons.</p>')+'</article></div>'
            +'<div data-review-panel="playbook" hidden><article class="card playbook"><h3>Playbook</h3><ul><li>Paper trading and alerts only. No real order route.</li><li>Options buying only: index and stock CE / PE, one lot.</li><li>Equity swing: 10 shares, Strong RSI2 below 2.</li><li>Blocked candidates stay separate. No strategy rules, cost models or alerts changed by this preview.</li></ul><p class="note">Use the approved strategy code and rulebook for current criteria.</p></article></div>')


def render_live_desk(model):
    css=(ASSETS/"live_desk.css").read_text(encoding="utf-8")
    script=(ASSETS/"live_desk.js").read_text(encoding="utf-8")
    digest=base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy=f"default-src 'none'; script-src 'sha256-{digest}'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'; object-src 'none'"
    feeds="".join(f'<span class="{"inactive" if f["status"]=="market_closed" else "bad" if f["status"]!="ok" or f["fallback"] else ""}">{e(NAMES[f["name"]])} {e("Closed" if f["status"]=="market_closed" else "OK" if f["status"]=="ok" and not f["fallback"] else "Stale" if f["fallback"] else f["status"].title())}</span>' for f in model["feeds"])
    attrs=" ".join(f'data-{k}="{e(model[k] or "")}"' for k in ("market","scan","source","reported","day"))
    # Render safe default before JS verifies current age. No stale action card on initial paint.
    initial_state="MARKET CLOSED" if model["market"]=="closed" else "MARKET STATUS UNKNOWN"
    initial_class="closed" if model["market"]=="closed" else "unknown"
    banner=f'<div class="banner {initial_class}" id="market-banner" {attrs} data-fresh="{str(model["fresh"]).lower()}" data-today-state="{e(model["today_state"])}" data-active="{len(model["active"])}"><div class="banner-top"><strong><i class="dot"></i><span id="market-state">{initial_state}</span></strong><span class="banner-time" id="market-time">Last scan unavailable</span></div><div class="health">{feeds}</div><p id="market-caption">Recorded snapshot; age being checked.</p></div>'
    active=''.join(signal_card(r) for r in model["active"])
    active_html='<div id="active-cards" class="stack" hidden>'+active+'</div><p class="empty" id="active-empty"><strong id="empty-title">Signal status unavailable.</strong><span id="empty-detail">Awaiting source-age verification.</span></p><p class="empty" id="active-stale" hidden>Recorded active signals exist, but data is not current. Review historical records in Trades.</p>'
    options=[r for r in model["open"] if r["group"]!="SWING"]
    swing=[r for r in model["open"] if r["group"]=="SWING"]
    positions=('<div class="stack">'+("".join(paper_card(r) for r in options) or '<p class="empty">No recorded open option paper trades.</p>')
               +'<details><summary>Equity swing · '+str(len(swing))+' open</summary><div class="stack" style="margin-top:8px">'+("".join(paper_card(r) for r in swing) or '<p class="empty">No open swing records.</p>')+'</div></details></div>')
    nav="".join(f'<a href="#{k}"{"" if k!="live" else " aria-current=\"page\""}><svg viewBox="0 0 24 24" aria-hidden="true">{ICONS[k]}</svg>{k.title()}</a>' for k in ("live","trades","review","more"))
    live=('<div class="live-grid"><div class="group act"><h2 class="gold">ACT NOW</h2>'+active_html+'</div><div class="group positions"><h2>OPEN PAPER TRADES</h2>'+positions+'</div><div class="group today-group"><h2>TODAY</h2>'+_today(model["today"])+'</div><div class="group near"><h2>CLOSE TO A SIGNAL</h2>'+_checks(model["near"])+'</div></div>')
    more='<article class="card"><h3>Data & safety</h3><p class="note">Staging preview only. Original dashboard remains live. No real orders or external requests.</p><div class="statline"><span>Snapshot date</span><b>'+e(model["day"])+'</b></div><div class="statline"><span>Observed source</span><b>'+e(model["source"])+'</b></div><div class="statline"><span>Last health report</span><b>'+e(model["reported"])+'</b></div><p class="note">All prior research/workbench views remain in the separate existing staging workbench. Review data is read-only.</p></article>'
    # The payload is for parity/audit only; it is escaped and not executable.
    payload=json.dumps(model,ensure_ascii=True,separators=(",",":"),allow_nan=False).replace("<","\\u003c")
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta http-equiv="Content-Security-Policy" content="{e(policy)}"><title>Raking · Live Desk D · Staging</title><style>{css}</style></head><body>'
            '<a class="skip" href="#main">Skip to dashboard</a><div class="frame"><header class="identity"><h1>RAKING · LIVE DESK</h1><span class="stage">STAGING · PAPER ONLY</span></header>'
            +banner+'<main id="main" tabindex="-1"><section id="live" data-page>'+live+'</section><section id="trades" data-page hidden>'+_trade_view(model["trades"])+'</section><section id="review" data-page hidden>'+_review(model)+'</section><section id="more" data-page hidden>'+more+'</section></main>'
            '<footer class="footer">Journal, Reports, Filters and Playbook are under Review. Paper trading only · no real orders.</footer></div><nav class="bottom" aria-label="Dashboard navigation">'+nav+'</nav>'
            f'<script type="application/json" id="live-desk-data">{payload}</script><script>{script}</script></body></html>\n')
