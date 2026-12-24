"""Dashboard pages: Trades (log with filters), Journal (day by day), Reports (periods and statistics), Playbook (the rules).

Pure HTML strings from the saved signals and the swing file. No network, no secrets. Paper trades only.
Journal notes are typed in the browser and kept on that device only (localStorage); nothing is sent anywhere.
"""
from __future__ import annotations

import html
import json

import pandas as pd

from . import analysis, config, reports

CLOSED = ("TP", "SL", "TIME")


def _pnl(s: dict):
    try:
        return analysis.net_pnl(s)
    except Exception:
        return None


TG_START = "2026-12-19"   # from this day Weak stock-option signals are no longer sent to Telegram


def reason_kind(r: str) -> str:
    """Classify a recorded block-reason string for presentation."""
    r = str(r or "")
    return ("Weak vs Nifty" if "vs Nifty" in r else "Stop too tight" if "too tight" in r else "Chasing / late move"
            if ("chasing" in r or "late move" in r) else "Quality grade" if "grade" in r else "Nifty trend" if
            ("Nifty" in r or "trend" in r) else "Narrow opening range" if "range" in r else "Other filter")


def status_of(s: dict) -> str:
    """Sent = it reached Telegram. Not sent = Weak stock tier (hidden since 19 Dec). Blocked = a filter stopped it."""
    if s.get("blocked"):
        return "Blocked"
    if s.get("tg_state") == "pending":  # the process died mid-send (or a retry did): we do not know whether it arrived
        return "Unconfirmed"
    if "sent_tg" in s:                 # recorded delivery (from 21 Dec): True sent, False failed, None Weak tier
        if s["sent_tg"] is True:
            return "Sent"
        if s["sent_tg"] is None:
            return "Not sent"                       # Weak tier: not sent by design
        return "Unconfirmed" if s.get("tg_state") == "unconfirmed" else "Failed"   # a Telegram delivery problem, not a strategy choice
    if s["index"] not in config.INDICES and s.get("tier") == "Weak" and s["day"] >= TG_START:
        return "Not sent"
    return "Sent"


def result_delivery_status(s: dict) -> str | None:
    """Return the recorded result-alert delivery state without inferring legacy success."""
    if s.get("result") not in ("TP", "SL", "TIME"):
        return None
    state = s.get("result_state")
    if state in ("pending", "failed", "sent", "unconfirmed"):
        return state
    if s.get("result_sent") is True:
        return "sent"
    return "legacy-unknown"


def all_trades(saved: dict, scope: str = "taken") -> pd.DataFrame:
    """scope 'taken': alerted trades (index, stock options, swing). scope 'all': also not-sent and blocked signals (blocked = shadow
    results: what would have happened if the signal had been taken)."""
    rows = []
    for s in saved.values():
        st = status_of(s)
        if scope == "taken" and st != "Sent":
            continue
        idx = s["index"] in config.INDICES
        done = s.get("result") in CLOSED
        rows.append(dict(seg="Index" if idx else "Stock", day=s["day"], time=s.get("signal_time", ""), name=s["option"],
                         tier=s.get("tier") or "", side=s["side"], entry=s.get("opt_entry"), exit=s.get("opt_exit") if done else None,
                         result=s.get("result") or "OPEN", r=float(s["r"]) if done and s.get("r") is not None else None,
                         pnl=_pnl(s) if done else None, note="", status=st, result_delivery=result_delivery_status(s),
                         reason=reason_kind(s.get("block_reason")) if st == "Blocked" else ("Weak tier" if st == "Not sent" else "Telegram failed" if st == "Failed" else "Telegram unconfirmed" if st == "Unconfirmed" else ""),
                         detail=str(s.get("block_reason") or ""), rules=s.get("rules_version") or MIXED))
    try:
        d = json.loads((config.DATA_DIR / "pullback_signals.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    for t in (d.get("closed") or []) + (d.get("open") or []):
        if not t.get("entry"):
            continue
        done = "exit" in t
        px = t.get("exit") if done else t.get("last")
        ret = t.get("ret") if done else ((px / t["entry"] - 1) if px else None)
        risk = (t["entry"] - t["sl"]) / t["entry"] if t.get("sl") else None
        res = ({"TARGET": "TP", "STOP": "SL"}.get(t.get("why"), "TIME") if done else "OPEN")
        rows.append(dict(seg="Swing", day=t.get("entry_date") or t.get("signal"), time="", name=f"{t['sym']} (shares)", tier="",
                         side="BUY", entry=t["entry"], exit=t.get("exit") if done else None, result=res,
                         r=(ret / risk if (done and ret is not None and risk) else None),
                         pnl=(ret * t["entry"] * (t.get("qty") or 0) if (done and ret is not None) else None),
                         note=f"{t.get('days', '')} days" if t.get("days") is not None else "", status="Sent", result_delivery=None, reason="", detail="", rules="-"))
    df = pd.DataFrame(rows, columns=["seg", "day", "time", "name", "tier", "side", "entry", "exit", "result", "r", "pnl", "note", "status", "reason", "detail", "rules", "result_delivery"])
    return df.sort_values(["day", "time"]).reset_index(drop=True)


def _inr(x) -> str:
    return "—" if x is None or pd.isna(x) else f"₹{x:+,.0f}"


def _c(x) -> str:
    return "" if x is None or pd.isna(x) or x == 0 else ("g" if x > 0 else "r")


def _num(x, nd=2) -> str:
    return "—" if x is None or pd.isna(x) else f"{x:,.{nd}f}"


def csv_text(df: pd.DataFrame) -> str:
    """Serialize a DataFrame to CSV text."""
    out = df.drop(columns=["detail", "rules"], errors="ignore").copy()
    out["pnl"] = out.pnl.round(0)
    return out.to_csv(index=False)


# ---------------------------------------------------------------- Trades
STATUS_CHIP = {"Sent": "<span class='chip ok'>📨 Sent</span>", "Not sent": "<span class='chip'>🔕 Weak, not sent</span>",
               "Failed": "<span class='chip bl'>⚠️ Telegram failed</span>", "Unconfirmed": "<span class='chip bl'>⚠️ Telegram unconfirmed</span>"}
RESULT_STATUS_CHIP = {
    "sent": "<span class='chip ok'>📨 Result alert sent</span>",
    "failed": "<span class='chip bl'>⚠️ Result alert failed</span>",
    "pending": "<span class='chip bl'>⏳ Result alert pending</span>",
    "unconfirmed": "<span class='chip bl'>⚠️ Result alert unconfirmed</span>",
    "legacy-unknown": "<span class='chip'>❔ Result alert status unknown</span>",
}


def trades_page(df: pd.DataFrame, limit: int = 500) -> str:
    """Render the trade journal HTML from recorded trade rows."""
    if df.empty:
        return "<div class='card'><div class='empty'>No trades yet.</div></div>"
    cnt = df.status.value_counts().to_dict()
    n_sent, n_ns, n_bl = cnt.get("Sent", 0), cnt.get("Not sent", 0), cnt.get("Blocked", 0)
    n_dp = cnt.get("Failed", 0) + cnt.get("Unconfirmed", 0)
    sig = n_sent - int((df.seg == "Swing").sum())
    strip = (f"<div class='card' style='padding:10px 14px'><div class='mute'>Index and stock-option signals found: <b>{sig + n_ns + n_bl + n_dp}</b> · "
             f"📨 sent to Telegram <b class='g'>{sig}</b> · 🔕 Weak, not sent <b>{n_ns}</b> · 🚫 blocked by filters <b class='r'>{n_bl}</b>"
             + (f" · ⚠️ Telegram not delivered <b class='r'>{n_dp}</b>" if n_dp else "")
             + "<br>Swing trades are listed with the sent ones.</div></div>")
    modes = ("<div class='tbs' style='margin-top:8px'>"
             f"<button class='tb on' data-m='taken' onclick=\"fmode('taken',this)\">✅ Taken ({n_sent})</button>"
             f"<button class='tb' data-m='skip' onclick=\"fmode('skip',this)\">🚫 Skipped ({n_ns + n_bl + n_dp})</button>"
             "<button class='tb' data-m='all' onclick=\"fmode('all',this)\">All</button></div>"
             "<div class='lead'><b>Taken</b> = alerts you received. <b>Skipped</b> = signals the filters blocked, Weak ones we chose not to send, and any alert Telegram did not deliver (marked ⚠️); "
             "their result is a <i>what-if</i> (if we had taken it), shown faded.</div>")
    ctl = ("<div class='ctl'><select id='f-seg' onchange='ftr()'><option value=''>All segments</option><option>Index</option>"
           "<option>Stock</option><option>Swing</option></select>"
           "<select id='f-res' onchange='ftr()'><option value=''>All results</option><option value='win'>Winners</option>"
           "<option value='loss'>Losers</option><option value='open'>Open</option></select>"
           "<select id='f-tier' onchange='ftr()'><option value=''>All tiers</option><option>Strong</option><option>Average</option>"
           "<option>Weak</option></select>"
           "<input id='f-q' placeholder='Search stock / option / reason' oninput='ftr()'></div>")
    rows = ""
    for t in df.sort_values(["day", "time"], ascending=False).head(limit).itertuples():
        kind = "open" if t.result == "OPEN" else ("win" if (t.pnl or 0) > 0 or (t.r or 0) > 0 else "loss")
        tier = f"<span class='tier {t.tier}'>{t.tier}</span>" if t.tier else ""
        chip = STATUS_CHIP.get(t.status) or f"<span class='chip bl'>🚫 {html.escape(t.reason)}</span>"
        result_chip = RESULT_STATUS_CHIP.get(getattr(t, "result_delivery", None), "") if t.result != "OPEN" else ""
        why = f"<div class='mute rs'>{html.escape(t.detail[:110])}</div>" if t.status == "Blocked" and t.detail else ""
        dim = " sh" if t.status != "Sent" else ""
        grp = "taken" if t.status == "Sent" else "skip"
        q = html.escape((t.name + " " + t.reason + " " + t.detail).lower())
        rows += (f"<tr class='{dim.strip()}' data-grp='{grp}' data-seg='{t.seg}' data-res='{kind}' data-tier='{t.tier}' data-q='{q}'>"
                 f"<td>{t.day[5:]}<div class='mute'>{t.time}</div></td><td><b>{html.escape(t.name)}</b>{tier}"
                 f"<div class='mute'>{t.seg} · {t.side}{(' · ' + t.note) if t.note else ''}</div><div style='margin-top:3px'>{chip}</div><div style='margin-top:3px'>{result_chip}</div>{why}</td>"
                 f"<td>{_num(t.entry)}<div class='mute'>{_num(t.exit)}</div></td>"
                 f"<td class='{_c(t.pnl)}'><span class='res {t.result}'>{t.result}</span><div>{_inr(t.pnl)}</div>"
                 f"<div class='mute'>{'' if t.r is None or pd.isna(t.r) else f'{t.r:+.1f}R'}</div></td></tr>")
    return (strip + modes + ctl + "<div class='card box'><table id='tt'><tr><th>When</th><th>Trade</th><th>Entry<br>Exit</th>"
            f"<th>Result<br>P&amp;L</th></tr>{rows}</table></div><div class='mute' id='f-n' style='margin:6px 4px'></div>"
            "<a class='dl' href='trades.csv' download>⬇ Download all (CSV)</a>")


# ---------------------------------------------------------------- Filters (what we block, and was it right)
def _bar(label: str, n: int, top: int, cls: str = "") -> str:
    w = 0 if top == 0 else max(3, round(n / top * 100))
    return (f"<div class='fn'><div class='fl'>{label}</div><div class='fb'><i class='{cls}' style='width:{w}%'></i></div>"
            f"<div class='fv'>{n}</div></div>")


MIXED = "before versioning"   # signals saved before rules versions were recorded: several regimes pooled


def _rcell(g: pd.DataFrame) -> str:
    r = g.r.dropna()
    if r.empty:
        return "<span class='mute'>none</span>"
    gain, loss = float(r[r > 0].sum()), float(-r[r < 0].sum())
    pf = "∞" if loss == 0 and gain > 0 else f"{gain / loss:.2f}" if loss else "-"
    return f"{len(r)} · {r.mean():+.2f}R · med {r.median():+.2f} · PF {pf}"


def _boot_diff(s_: pd.DataFrame, b_: pd.DataFrame, n: int = 600):
    """95% range of (mean R sent - mean R blocked), resampling whole trading days because same-day signals are correlated."""
    import numpy as np
    s_, b_ = s_.dropna(subset=["r"]), b_.dropna(subset=["r"])
    days = sorted(set(s_.day) | set(b_.day))
    if len(s_) < 2 or len(b_) < 2 or len(days) < 3:
        return None
    pos = {d: i for i, d in enumerate(days)}

    def agg(g):
        sm, ct = np.zeros(len(days)), np.zeros(len(days))
        for d, r in zip(g.day, g.r):
            sm[pos[d]] += float(r)
            ct[pos[d]] += 1
        return sm, ct
    (ss, sc), (bs, bc), rng, out = agg(s_), agg(b_), np.random.default_rng(7), []
    for _ in range(n):
        w = np.bincount(rng.integers(0, len(days), len(days)), minlength=len(days))
        sn, bn = (w * sc).sum(), (w * bc).sum()
        if sn and bn:
            out.append((w * ss).sum() / sn - (w * bs).sum() / bn)
    if len(out) < 50:
        return None
    lo, hi = np.percentile(out, [2.5, 97.5])
    return float(lo), float(hi)


def filters_page(df: pd.DataFrame) -> str:
    """Render the current filter-analysis HTML."""
    sg = df[df.seg != "Swing"]
    if sg.empty:
        return "<div class='card'><div class='empty'>No signals recorded yet.</div></div>"
    sent, bl, ns = sg[sg.status == "Sent"], sg[sg.status == "Blocked"], sg[sg.status == "Not sent"]
    dp = sg[sg.status.isin(["Failed", "Unconfirmed"])]
    done = lambda x: x[x.result.isin(CLOSED) & x.pnl.notna()]
    won = int((done(sent).pnl > 0).sum())
    top = len(sg)
    funnel = ("<div class='card'><div class='mute' style='margin-bottom:6px'>From breakout to alert (index + stock options)</div>"
              + _bar("Breakouts found", len(sg), top) + _bar("Blocked by filters", len(bl), top, "r")
              + _bar("Weak, not sent", len(ns), top, "y") + (_bar("Telegram not delivered", len(dp), top, "r") if len(dp) else "")
              + _bar("Sent to Telegram", len(sent), top, "g")
              + _bar("…of which winners", won, top, "g") + "</div>")
    cmp_rows = ""
    for lab, x in (("📨 Sent (taken)", done(sent)), ("🚫 Blocked (what-if)", done(bl)), ("🔕 Weak, not sent (what-if)", done(ns))):
        if x.empty:
            continue
        cmp_rows += (f"<tr><td><b>{lab}</b></td><td>{len(x)}</td><td>{(x.pnl > 0).mean() * 100:.0f}%</td>"
                     f"<td class='{_c(x.r.mean())}'>{x.r.mean():+.2f}</td><td class='{_c(x.pnl.sum())}'>{_inr(x.pnl.sum())}</td></tr>")
    compare = ("<div class='card box'><div class='mute' style='margin:2px 8px 4px'>Did the filters pick the better trades?</div><table>"
               "<tr><th>Group</th><th>Closed</th><th>Win</th><th>Avg R</th><th>Net P&amp;L (proxy)</th></tr>" + cmp_rows + "</table></div>")
    sc_rows, notes = "", []
    d = done(bl)
    for reason, x in sorted(d.groupby("reason"), key=lambda kv: kv[1].pnl.sum()):
        n, p = len(x), float(x.pnl.sum())
        allb = int((bl.reason == reason).sum())
        if n < 10:
            verdict = "<span class='mute'>too few to judge</span>"
        elif p < 0:
            verdict = f"<span class='g'>✅ saved ₹{-p:,.0f}</span>"
            notes.append(f"<b>{reason}</b> is protecting you: the {n} signals it blocked would have lost ₹{-p:,.0f}. Keep it.")
        else:
            verdict = f"<span class='y'>⚠️ cost ₹{p:,.0f}</span>"
            notes.append(f"<b>{reason}</b> blocked {n} signals that would have made ₹{p:,.0f}. Worth a closer look "
                         "(check them by tier and days to expiry before changing anything).")
        sc_rows += (f"<tr><td><b>{html.escape(reason)}</b></td><td>{allb}</td><td>{(x.pnl > 0).mean() * 100:.0f}%</td>"
                    f"<td class='{_c(p)}'>{_inr(p)}</td><td>{verdict}</td></tr>")
    score = ("<div class='card box'><div class='mute' style='margin:2px 8px 4px'>Filter scorecard: what each blocked signal would have earned "
             "(paper what-if, 1 lot)</div><table><tr><th>Filter</th><th>Blocked</th><th>Would win</th><th>If taken</th><th>Verdict</th></tr>"
             + (sc_rows or "<tr><td colspan='5' class='mute'>No closed blocked signals yet.</td></tr>") + "</table></div>")
    ver_rows = ""
    for ver, x in sorted(sg.groupby("rules"), key=lambda kv: (kv[0] != MIXED, kv[0])):
        s_, b_ = done(x[x.status == "Sent"]), done(x[x.status == "Blocked"])
        if s_.empty and b_.empty:
            continue
        mixed = ver == MIXED
        n_min, days = min(len(s_), len(b_)), x.day.nunique()
        sample = ("<span class='y'>mixed rules</span>" if mixed else "<span class='y'>thin</span>" if n_min < 30
                  else "<span class='g'>evidence</span>" if (n_min >= 100 and days >= 30) else "<span class='y'>building</span>")
        ci = _boot_diff(s_, b_)
        diff = ("<span class='mute'>not enough data</span>" if ci is None else
                f"{s_.r.mean() - b_.r.mean():+.2f}R [{ci[0]:+.2f}, {ci[1]:+.2f}]"
                + (" <span class='y'>includes zero</span>" if ci[0] <= 0 <= ci[1] else ""))
        name = html.escape(str(ver)) + (" <span class='mute'>(mixed rules, not comparable)</span>" if mixed else "")
        ver_rows += f"<tr><td><b>{name}</b></td><td>{_rcell(s_)}</td><td>{_rcell(b_)}</td><td>{diff}</td><td>{sample}</td></tr>"
    byver = ("<div class='card box'><div class='mute' style='margin:2px 8px 4px'>Same rules only: sent vs blocked inside each rules version "
             "(trades · mean R · median R · profit factor R). Difference = sent minus blocked, with a 95% range from resampling whole trading days. "
             "thin = under 30 closed trades on a side; evidence = 100+ per side over 30+ days. Compare rows of one version, not across versions."
             "</div><table><tr><th>Rules version</th><th>Sent</th><th>Blocked (what-if)</th><th>Difference</th><th>Sample</th></tr>"
             + (ver_rows or "<tr><td colspan='5' class='mute'>No closed trades yet.</td></tr>") + "</table>"
             "<div class='mute' style='margin:4px 8px'>Caution: blocked signals are capped per day, signals skipped while a trade was open are in neither group, "
             "filters may use data from just after the signal, and one reason hides overlapping filters. Treat this as a guide, not proof.</div></div>")
    gen = []
    if len(done(sent)) and len(d):
        a, b = done(sent).pnl.mean(), d.pnl.mean()
        gen.append(f"Average sent trade: {_inr(a)}. Average blocked trade (if taken): {_inr(b)}. "
                   + ("The filters are picking better trades." if a > b else "Blocked trades did as well or better: review the filters."))
    if len(ns):
        gen.append(f"{len(ns)} Weak stock signals were not sent since 19 Dec (still tracked).")
    box = ("<div class='card'><h3>What to improve next</h3><ul class='pb'>" + "".join(f"<li>{i}</li>" for i in gen + notes)
           + "<li class='mute'>Only change a filter after 30+ closed what-if trades per filter and a real option-price test. "
           "What-if results use the same stop and target but simplified option prices.</li></ul></div>")
    return (f"<div class='lead'>How many signals we find, how many the filters block, and whether blocking was right.</div>"
            f"{funnel}<div class='sec'>Sent vs blocked</div>{compare}<div class='sec'>Sent vs blocked, same rules version</div>{byver}"
            f"<div class='sec'>Filter scorecard</div>{score}"
            f"<div class='sec'>Notes for future improvement</div>{box}")


# ---------------------------------------------------------------- Journal
CHECKS = (("c1", "Took only the alerted signals"), ("c2", "Used the sizes from the Playbook"), ("c3", "No revenge or fear trades"))


def _cal(daily: pd.Series, weeks: int = 6) -> str:
    """Calendar heat map, Monday to Friday, newest week last. Green = profit, red = loss, grey = no closed trade."""
    today = pd.Timestamp.now(tz=config.TZ).tz_localize(None).normalize()
    start = today - pd.Timedelta(days=today.weekday()) - pd.Timedelta(weeks=weeks - 1)
    mx = max(float(daily.abs().max()) if len(daily) else 1.0, 1.0)
    head = "".join(f"<div class='ch'>{d}</div>" for d in ("Mon", "Tue", "Wed", "Thu", "Fri"))
    cells = ""
    for w in range(weeks):
        for d in range(5):
            day = start + pd.Timedelta(weeks=w, days=d)
            k = f"{day:%Y-%m-%d}"
            v = daily.get(k)
            if day > today:
                cells += "<div class='cc off'></div>"
            elif v is None or pd.isna(v):
                cells += f"<div class='cc' onclick=\"jgo('{k}')\"><span>{day.day}</span></div>"
            else:
                a = 0.18 + 0.62 * min(abs(v) / mx, 1.0)
                col = f"rgba(34,197,139,{a:.2f})" if v > 0 else f"rgba(240,85,106,{a:.2f})" if v < 0 else "#1a2540"
                cells += (f"<div class='cc' style='background:{col}' onclick=\"jgo('{k}')\"><span>{day.day}</span>"
                          f"<i>{v / 1000:+.1f}k</i></div>")
    return f"<div class='cal'>{head}{cells}</div>"


def _summary(df: pd.DataFrame) -> str:
    c = df[df.result.isin(CLOSED) & df.pnl.notna()]
    if c.empty:
        return ""
    daily = c.groupby("day").pnl.sum()
    d = pd.to_datetime(pd.Series(daily.index, index=daily.index))
    wk = daily[d.dt.strftime("%G-%V") == d.max().strftime("%G-%V")].sum()
    mo = daily[d.dt.strftime("%Y-%m") == d.max().strftime("%Y-%m")].sum()
    gstreak = cur = 0
    for v in daily.values:
        cur = cur + 1 if v > 0 else 0
        gstreak = max(gstreak, cur)
    tiles = [("Latest week", _inr(wk), _c(wk)), ("Latest month", _inr(mo), _c(mo)), ("Trading days", str(len(daily)), ""),
             ("Green days", f"{(daily > 0).mean() * 100:.0f}%", ""), ("Best green run", f"{gstreak} days", ""),
             ("Discipline", "<span id='jscore'>—</span>", "")]
    return "<div class='kpis' style='grid-template-columns:repeat(auto-fit,minmax(110px,1fr))'>" + "".join(
        reports._kpi(l, v, k) for l, v, k in tiles) + "</div>"


def _weeks(df: pd.DataFrame, n: int = 4) -> str:
    c = df[df.result.isin(CLOSED) & df.pnl.notna()]
    if c.empty:
        return ""
    wk = pd.to_datetime(c.day).dt.strftime("%G-W%V")
    out = ""
    for w in sorted(set(wk), reverse=True)[:n]:
        x = c[wk == w]
        day = x.groupby("day").pnl.sum()
        wr = (x.pnl > 0).mean() * 100
        out += (f"<div class='card jd' style='margin-top:10px'><h3>{w}<span class='{_c(x.pnl.sum())}'>{_inr(x.pnl.sum())}</span></h3>"
                f"<div class='mute'>{len(x)} trades · {wr:.0f}% won · best day {_inr(day.max())} · worst day {_inr(day.min())}</div>"
                f"<textarea class='jf-i wn' data-w='{w}' rows='2' placeholder='What did I learn this week? What will I change?' "
                f"oninput='jwsave(this)'></textarea></div>")
    return out


def journal_page(df: pd.DataFrame, saved: dict, days: int = 40) -> str:
    """Render the existing journal HTML for the selected date window."""
    skipped: dict = {}
    sk_rows: dict = {}
    for s in saved.values():
        if s.get("blocked"):
            skipped.setdefault(s["day"], []).append(str(s.get("block_reason") or ""))
            sk_rows.setdefault(s["day"], []).append((s.get("signal_time", ""), s["option"], reason_kind(s.get("block_reason")),
                                                     s.get("result") or "OPEN", _pnl(s) if s.get("result") in CLOSED else None))
    all_days = sorted(set(df.day) | set(skipped), reverse=True)[:days]
    if not all_days:
        return "<div class='card'><div class='empty'>The journal fills in after the first trading day.</div></div>"
    closed_all = df[df.result.isin(CLOSED) & df.pnl.notna()]
    daily = closed_all.groupby("day").pnl.sum() if len(closed_all) else pd.Series(dtype=float)
    out = (_summary(df) + "<div class='sec'>Calendar (last 6 weeks)</div><div class='card'>" + _cal(daily) +
           "<div class='mute' style='margin-top:6px'>Tap a day to open its card. Green = profit, red = loss, plain = no closed trade.</div></div>"
           "<div class='sec'>Weekly review</div>" + _weeks(df) +
           "<div class='sec'>Day by day</div><div class='ctl'><label class='mute'><input type='checkbox' id='j-hide' checked "
           "onchange='jhide()'> Hide days with no trade</label></div>"
           "<div class='card leg' style='margin-bottom:8px'><b>How to read a day</b><br>"
           "<span class='chip ok'>📨 Taken</span> trades from alerts you received (green/red = result).<br>"
           "<span class='chip bl'>🚫 Skipped</span> breakouts the filters blocked. Faded = what would have happened if taken.<br>"
           "<span class='mute'>Add your mood, the 3 checks and notes under each day. They stay on this device only.</span></div>")
    n_open = 0
    for d in all_days:
        x = df[df.day == d]
        closed = x[x.result.isin(CLOSED)]
        sk = skipped.get(d, [])
        val = closed.pnl.fillna(closed.r.fillna(0)) if len(closed) else pd.Series(dtype=float)
        wins, pnl = int((val > 0).sum()), (closed.pnl.sum() if len(closed) else 0.0)
        chips = [f"<span class='chip'>{len(x)} trades</span>"] if len(x) else []
        if len(closed):
            chips.append(f"<span class='chip {'ok' if wins * 2 >= len(closed) else ''}'>{wins}/{len(closed)} won</span>")
        if (x.result == "OPEN").any():
            chips.append(f"<span class='chip'>{int((x.result == 'OPEN').sum())} open</span>")
        if sk:
            chips.append(f"<span class='chip'>{len(sk)} skipped</span>")
        lines = "".join(
            f"<div class='jl'><span class='res {t.result}'>{t.result}</span> <b>{html.escape(t.name)}</b> "
            f"<span class='mute'>{t.seg}{(' · ' + t.tier) if t.tier else ''} · {t.time}</span>"
            f"<span class='{_c(t.pnl)}' style='float:right'>{_inr(t.pnl)}</span></div>" for t in x.itertuples())
        auto = ""
        if len(closed):
            b, w = closed.loc[val.idxmax()], closed.loc[val.idxmin()]
            auto = f"Best: {html.escape(b['name'])} ({_inr(b['pnl'])}). Worst: {html.escape(w['name'])} ({_inr(w['pnl'])})."
        if sk:
            top = max(set(sk), key=sk.count)
            auto += f" Most common skip reason: {html.escape(top[:70])}."
        if not len(x):
            auto = "No trade: every breakout was blocked by the filters (the filters working)."
        sk_html = ""
        if sk_rows.get(d):
            lst = sorted(sk_rows[d])
            sk_html = ("<div class='mute' style='margin-top:6px'>🚫 Skipped by filters (what-if if taken):</div>" + "".join(
                f"<div class='jl sh'><span class='mute'>{t}</span> {html.escape(n)} <span class='chip bl'>{html.escape(k)}</span>"
                f"<span class='mute' style='float:right'>{r} {_inr(p) if p is not None else ''}</span></div>" for t, n, k, r, p in lst[:6])
                + (f"<div class='mute'>…and {len(lst) - 6} more (see the Trades tab, Skipped)</div>" if len(lst) > 6 else ""))
        has = len(x) > 0
        op = " open" if has and n_open < 3 else ""
        n_open += 1 if has and op else 0
        dow = pd.Timestamp(d).strftime("%a")
        form = ("<div class='jf'><label>Day was <select class='jf-i' data-k='m' onchange='jsave(this)'><option value=''>—</option>"
                "<option>Great</option><option>OK</option><option>Poor</option></select></label>" +
                "".join(f"<label><input type='checkbox' class='jf-i' data-k='{k}' onchange='jsave(this)'> {html.escape(t)}</label>"
                        for k, t in CHECKS) +
                f"</div><textarea class='jf-i' data-k='n' rows='2' placeholder='My notes for {d}…' oninput='jsave(this)'></textarea>")
        out += (f"<details class='card jd' id='d-{d}' data-d='{d}' data-has='{int(has)}'{op}><summary><b>{d}</b> <span class='mute'>{dow}</span>"
                f" {''.join(chips)}<span class='{_c(pnl)}' style='float:right'>{_inr(pnl) if len(closed) else ''}</span></summary>"
                f"{lines}{sk_html}<div class='mute' style='margin:6px 0'>{auto}</div>{form}</details>")
    return out + "<button class='dl' onclick='jexport()'>⬇ Export my journal (text file)</button>"


# ---------------------------------------------------------------- Reports
def _period(df: pd.DataFrame, key: pd.Series, title: str, n: int = 12) -> str:
    g = df.assign(k=key).groupby("k")
    t = pd.DataFrame({"n": g.size(), "win": g.apply(lambda x: ((x.pnl > 0).mean() * 100)), "r": g.r.sum(), "pnl": g.pnl.sum()})
    t = t.sort_index(ascending=False).head(n)
    rows = "".join(f"<tr><td><b>{k}</b></td><td>{int(v.n)}</td><td>{v.win:.0f}%</td><td class='{_c(v.r)}'>{v.r:+.1f}</td>"
                   f"<td class='{_c(v.pnl)}'>{_inr(v.pnl)}</td></tr>" for k, v in t.iterrows())
    return (f"<div class='card box'><div class='mute' style='margin:2px 8px 4px'>{title}</div><table><tr><th>Period</th><th>Trades</th>"
            f"<th>Win</th><th>R</th><th>Net P&amp;L</th></tr>{rows}</table></div>")


def _streaks(win: list[bool]) -> tuple[int, int]:
    bw = bl = cw = cl = 0
    for w in win:
        cw, cl = (cw + 1, 0) if w else (0, cl + 1)
        bw, bl = max(bw, cw), max(bl, cl)
    return bw, bl


def reports_page(df: pd.DataFrame) -> str:
    """Render the report section for the supplied recorded trade rows."""
    c = df[df.result.isin(CLOSED) & df.pnl.notna()].sort_values(["day", "time"]).reset_index(drop=True)
    if len(c) < 2:
        return "<div class='card'><div class='empty'>Reports appear after a few closed trades.</div></div>"
    p = c.pnl
    wins, losses = p[p > 0], p[p <= 0]
    eq = p.cumsum()
    dd = eq - eq.cummax()
    sw, sl = _streaks(list(p > 0))
    daily = c.groupby("day").pnl.sum()
    exp = p.mean()
    kp = "".join(reports._kpi(l, v, cl) for l, v, cl in [
        ("Trades", str(len(c)), ""), ("Win rate", f"{(p > 0).mean() * 100:.0f}%", ""),
        ("Profit factor", f"{wins.sum() / -losses.sum():.2f}" if losses.sum() < 0 else "—", ""),
        ("Expectancy / trade", _inr(exp), _c(exp)), ("Avg win", _inr(wins.mean()), "g"), ("Avg loss", _inr(losses.mean()), "r"),
        ("Best day", _inr(daily.max()), "g"), ("Worst day", _inr(daily.min()), "r"),
        ("Max drawdown", _inr(dd.min()), "r"), ("Win / loss streak", f"{sw} / {sl}", ""),
        ("Net P&L", _inr(p.sum()), _c(p.sum())), ("Costs", "incl.", "")])
    days = pd.to_datetime(c.day)
    c = c.assign(wk=days.dt.strftime("%G-W%V"), mo=days.dt.strftime("%Y-%m"), wd=days.dt.day_name().str[:3],
                 hr=c.time.str[:2].where(c.time != "", "—"))
    wd = _period(c, c.wd.map({k: f"{i}-{k}" for i, k in enumerate(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"])}), "By weekday", 7)
    seg = _period(c, c.seg, "By segment", 4)
    out = (f"<div class='kpis' style='grid-template-columns:repeat(auto-fit,minmax(125px,1fr))'>{kp}</div>"
           f"<div class='sec'>Equity curve (net P&amp;L, 1 lot)</div><div class='card'>{reports._curve(list(eq), '₹')}</div>"
           f"<div class='sec'>Drawdown</div><div class='card'>{reports._curve(list(dd), '₹')}</div>"
           f"<div class='sec'>By period</div><div class='grid'>"
           f"{_period(c, c.day, 'Day by day (last 12)')}{_period(c, c.wk, 'Week by week (last 12)')}{_period(c, c.mo, 'Month by month')}</div>"
           f"<div class='sec'>Where the money comes from</div><div class='grid'>{seg}{wd}"
           f"{_period(c[c.hr != '—'], c[c.hr != '—'].hr + ':00', 'By hour of entry', 8) if (c.hr != '—').any() else ''}"
           f"{_period(c[c.tier != ''], c[c.tier != ''].tier, 'Stock tiers', 3) if (c.tier != '').any() else ''}</div>"
           "<a class='dl' href='trades.csv' download>⬇ Download all trades (CSV)</a>")
    return out


# ---------------------------------------------------------------- Playbook
def playbook_page() -> str:
    """Render the existing strategy playbook HTML."""
    S, K, T = config.STRATEGY, config.STOCKS, config.STOCKS.get("tiers", {})
    card = lambda title, items: (f"<div class='card'><h3>{title}</h3><ul class='pb'>" + "".join(f"<li>{i}</li>" for i in items) + "</ul></div>")
    return ("<div class='lead'>The rules the scanner follows, in plain words. Paper trading only. Buy options only, never sell.</div><div class='grid'>"
            + card("📈 Index options", [
                f"Nifty, Bank Nifty, Sensex. Opening range {S['orb_minutes']} minutes (9:15–9:30).",
                f"Entry: a candle closes past the opening range with the trend, until {S['last_entry']}.",
                "Only on wide-range days (opening range at least 0.43 × daily ATR).",
                f"Stop at the previous candle; target {S['reward_risk']:.0f}R.",
                "⬆️ Strong: very wide range, or a Friday. ⚠️ Low volatility (VIX under 13): skip or half size."])
            + card("🏢 Stock options", [
                f"F&amp;O stocks, entries until {K['last_entry']}. Stock must beat Nifty by {K['min_rel_strength']}%+ in the trade direction.",
                f"Stop {K['min_risk_pct']}–{K['max_risk_pct']}% of the share price; target {K['strategy']['reward_risk']:.0f}R.",
                f"Tiers need {T.get('dte_min', 10)}–{T.get('dte_max', 20)} days to expiry: ⬆️ Strong (stop 0.85%+) full size, "
                "↗️ Average (0.7–0.85%) half size, Weak not alerted.",
                f"Trade = the option {T.get('itm_strikes', 2)} strikes in the money; sold at the stock stop or target, else next day 15:15."])
            + card("🌱 Swing (shares)", [
                "Liquid shares (turnover ₹10 cr+), above the 200-day average, top 30% six-month momentum.",
                "Strong only: RSI(2) below 2. Limit buy 2% under the close, valid the next day only.",
                "Stop 6 ATR, target 2 ATR, sell at the 10th day's close at the latest."])
            + card("🛡️ Risk habits", [
                "One lot per trade while testing. No real orders from this system.",
                "Judge results after 6–8 weeks, not a few days.",
                "Good Strong stock-option results: win rate near 40%+ and profit factor above 1.3.",
                "Skipped signals are not losses: the filters are protecting you."])
            + "</div>")


JS = r"""
var jm='taken';
function fmode(m,b){jm=m;document.querySelectorAll('[data-m]').forEach(function(x){x.classList.toggle('on',x===b)});ftr()}
function ftr(){var s=document.getElementById('f-seg').value,r=document.getElementById('f-res').value,
t=document.getElementById('f-tier').value,q=document.getElementById('f-q').value.toLowerCase(),n=0,all=0;
document.querySelectorAll('#tt tr[data-seg]').forEach(function(e){var g=jm=='all'||e.dataset.grp==jm;if(g)all++;
var ok=g&&(!s||e.dataset.seg==s)&&(!r||e.dataset.res==r)&&(!t||e.dataset.tier==t)&&(!q||e.dataset.q.indexOf(q)>=0);e.style.display=ok?'':'none';if(ok)n++});
document.getElementById('f-n').textContent='Showing '+n+' of '+all+' rows'}
function jday(e){return e.closest('.jd')}
function jsave(e){try{var d=jday(e),o={};d.querySelectorAll('.jf-i').forEach(function(i){o[i.dataset.k]=i.type=='checkbox'?i.checked:i.value});
localStorage.setItem('rk-jd-'+d.dataset.d,JSON.stringify(o));jscore()}catch(x){}}
function jwsave(e){try{localStorage.setItem('rk-jw-'+e.dataset.w,e.value)}catch(x){}}
function jscore(){var t=0,k=0;document.querySelectorAll('.jd[data-d][data-has="1"]').forEach(function(d){var v=null;try{v=JSON.parse(localStorage.getItem('rk-jd-'+d.dataset.d))}catch(x){}
if(v){['c1','c2','c3'].forEach(function(c){t++;if(v[c])k++})}});var s=document.getElementById('jscore');if(s)s.textContent=t?Math.round(k/t*100)+'%':'—'}
function jhide(){var h=document.getElementById('j-hide').checked;document.querySelectorAll('.jd[data-d]').forEach(function(d){d.style.display=(h&&d.dataset.has=='0')?'none':''})}
function jgo(k){var d=document.getElementById('d-'+k);if(!d)return;var c=document.getElementById('j-hide');if(c&&c.checked&&d.dataset.has=='0'){c.checked=false;jhide()}d.open=true;d.scrollIntoView({behavior:'smooth',block:'center'})}
function jexport(){var o=[];document.querySelectorAll('.jd[data-d]').forEach(function(d){var v=null;try{v=JSON.parse(localStorage.getItem('rk-jd-'+d.dataset.d))}catch(x){}
if(v&&(v.n||v.m||v.c1||v.c2||v.c3))o.push(d.dataset.d+'  mood: '+(v.m||'-')+'  checks: '+['c1','c2','c3'].filter(function(c){return v[c]}).length+'/3\n'+(v.n||'')+'\n')});
document.querySelectorAll('.wn').forEach(function(e){if(e.value.trim())o.push('WEEK '+e.dataset.w+'\n'+e.value+'\n')});
var b=new Blob([o.join('\n')||'No notes yet.'],{type:'text/plain'}),a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='trading-journal.txt';a.click()}
try{document.querySelectorAll('.jd[data-d]').forEach(function(d){var v=null;try{v=JSON.parse(localStorage.getItem('rk-jd-'+d.dataset.d))}catch(x){}
if(v)d.querySelectorAll('.jf-i').forEach(function(i){if(i.type=='checkbox')i.checked=!!v[i.dataset.k];else if(v[i.dataset.k]!=null)i.value=v[i.dataset.k]})});
document.querySelectorAll('.wn').forEach(function(e){var v=localStorage.getItem('rk-jw-'+e.dataset.w);if(v)e.value=v})}catch(x){}
try{jhide();jscore()}catch(x){}
try{ftr()}catch(x){}
"""

CSS = """
.ctl{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 10px}.ctl select,.ctl input{background:#0e1829;color:var(--tx);border:1px solid var(--line);
border-radius:10px;padding:9px 10px;font-size:.85rem;flex:1 1 130px;min-width:0}
.dl{display:inline-block;margin:12px 0;padding:10px 16px;border-radius:99px;background:#d9b46a1f;color:var(--gold);border:1px solid #d9b46a55;
font-weight:600;font-size:.85rem;text-decoration:none;cursor:pointer}
.jd{margin-top:10px}.jl{font-size:.84rem;padding:4px 0;border-bottom:1px solid #16203a}.jl:last-of-type{border-bottom:0}
.jf{display:flex;flex-wrap:wrap;gap:6px 14px;margin:6px 0;font-size:.82rem;color:#cdd6e8;align-items:center}.jf select{background:#0a1120;color:var(--tx);border:1px solid var(--line);border-radius:8px;padding:5px}
.jd summary{cursor:pointer;list-style:none;font-size:.9rem}.jd summary::-webkit-details-marker{display:none}.jd[open] summary{margin-bottom:6px}
.cal{display:grid;grid-template-columns:repeat(5,1fr);gap:6px}.ch{color:var(--mute);font-size:.68rem;text-align:center;text-transform:uppercase}
.cc{min-height:46px;border-radius:9px;background:#0e1829;border:1px solid var(--line);padding:4px 5px;cursor:pointer;display:flex;flex-direction:column;justify-content:space-between}
.cc span{font-size:.72rem;color:#cdd6e8}.cc i{font-style:normal;font-size:.66rem;color:#fff;text-align:right}.cc.off{opacity:.25;cursor:default}
.jn,.jf-i[data-k='n'],.wn{width:100%;margin-top:4px;background:#0a1120;color:var(--tx);border:1px solid var(--line);border-radius:10px;padding:8px;font-family:inherit;font-size:.85rem}
.chip.bl{color:var(--r);border-color:#f0556a55;background:#f0556a12}tr.sh td{opacity:.62}#tt td,#tt th{padding:8px 5px}#tt{font-size:.76rem}#tt .chip{padding:2px 7px;font-size:.66rem}.rs{font-size:.7rem;line-height:1.35;margin-top:2px}
.fn{display:flex;align-items:center;gap:8px;margin:7px 0;font-size:.82rem}.fl{flex:0 0 130px;color:#cdd6e8}.fb{flex:1;height:10px;border-radius:9px;background:#1a2540;overflow:hidden}
.fb i{display:block;height:100%;background:var(--b)}.fb i.g{background:var(--g)}.fb i.r{background:var(--r)}.fb i.y{background:var(--y)}.fv{flex:0 0 34px;text-align:right;font-weight:600}
ul.pb{margin:6px 0 0;padding-left:18px;font-size:.84rem;line-height:1.7;color:#cdd6e8}
"""
