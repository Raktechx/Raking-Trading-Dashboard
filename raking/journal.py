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


def all_trades(saved: dict) -> pd.DataFrame:
    """One row per alerted trade (index, stock option, swing), closed or open. Skipped breakouts are not trades."""
    rows = []
    for s in saved.values():
        if s.get("blocked"):
            continue
        idx = s["index"] in config.INDICES
        done = s.get("result") in CLOSED
        rows.append(dict(seg="Index" if idx else "Stock", day=s["day"], time=s.get("signal_time", ""), name=s["option"],
                         tier=s.get("tier") or "", side=s["side"], entry=s.get("opt_entry"), exit=s.get("opt_exit") if done else None,
                         result=s.get("result") or "OPEN", r=float(s["r"]) if done and s.get("r") is not None else None,
                         pnl=_pnl(s) if done else None, note=""))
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
                         note=f"{t.get('days', '')} days" if t.get("days") is not None else ""))
    df = pd.DataFrame(rows, columns=["seg", "day", "time", "name", "tier", "side", "entry", "exit", "result", "r", "pnl", "note"])
    return df.sort_values(["day", "time"]).reset_index(drop=True)


def _inr(x) -> str:
    return "—" if x is None or pd.isna(x) else f"₹{x:+,.0f}"


def _c(x) -> str:
    return "" if x is None or pd.isna(x) or x == 0 else ("g" if x > 0 else "r")


def _num(x, nd=2) -> str:
    return "—" if x is None or pd.isna(x) else f"{x:,.{nd}f}"


def csv_text(df: pd.DataFrame) -> str:
    out = df.copy()
    out["pnl"] = out.pnl.round(0)
    return out.to_csv(index=False)


# ---------------------------------------------------------------- Trades
def trades_page(df: pd.DataFrame, limit: int = 400) -> str:
    if df.empty:
        return "<div class='card'><div class='empty'>No trades yet.</div></div>"
    ctl = ("<div class='ctl'><select id='f-seg' onchange='ftr()'><option value=''>All segments</option><option>Index</option>"
           "<option>Stock</option><option>Swing</option></select>"
           "<select id='f-res' onchange='ftr()'><option value=''>All results</option><option value='win'>Winners</option>"
           "<option value='loss'>Losers</option><option value='open'>Open</option></select>"
           "<select id='f-tier' onchange='ftr()'><option value=''>All tiers</option><option>Strong</option><option>Average</option>"
           "<option>Weak</option></select>"
           "<input id='f-q' placeholder='Search stock / option' oninput='ftr()'></div>")
    rows = ""
    for t in df.sort_values(["day", "time"], ascending=False).head(limit).itertuples():
        kind = "open" if t.result == "OPEN" else ("win" if (t.pnl or 0) > 0 or (t.r or 0) > 0 else "loss")
        tier = f"<span class='tier {t.tier}'>{t.tier}</span>" if t.tier else ""
        rows += (f"<tr data-seg='{t.seg}' data-res='{kind}' data-tier='{t.tier}' data-q='{html.escape(t.name.lower())}'>"
                 f"<td>{t.day[5:]}<div class='mute'>{t.time}</div></td><td><b>{html.escape(t.name)}</b>{tier}"
                 f"<div class='mute'>{t.seg} · {t.side}{(' · ' + t.note) if t.note else ''}</div></td>"
                 f"<td>{_num(t.entry)}<div class='mute'>{_num(t.exit)}</div></td><td><span class='res {t.result}'>{t.result}</span></td>"
                 f"<td class='{_c(t.pnl)}'>{_inr(t.pnl)}<div class='mute'>{'' if t.r is None or pd.isna(t.r) else f'{t.r:+.1f}R'}</div></td></tr>")
    return (ctl + "<div class='card box'><table id='tt'><tr><th>When</th><th>Trade</th><th>Entry<br>Exit</th><th>Result</th>"
            f"<th>Net P&amp;L<br>R</th></tr>{rows}</table></div><div class='mute' id='f-n' style='margin:6px 4px'></div>"
            "<a class='dl' href='trades.csv' download>⬇ Download all trades (CSV)</a>")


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
    skipped: dict = {}
    for s in saved.values():
        if s.get("blocked"):
            skipped.setdefault(s["day"], []).append(str(s.get("block_reason") or ""))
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
           "<div class='lead'>Written automatically. Add your own mood, checklist and notes. They stay on this device only.</div>")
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
                f"{lines}<div class='mute' style='margin:6px 0'>{auto}</div>{form}</details>")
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
function ftr(){var s=document.getElementById('f-seg').value,r=document.getElementById('f-res').value,
t=document.getElementById('f-tier').value,q=document.getElementById('f-q').value.toLowerCase(),n=0,all=0;
document.querySelectorAll('#tt tr[data-seg]').forEach(function(e){all++;var ok=(!s||e.dataset.seg==s)&&(!r||e.dataset.res==r)&&
(!t||e.dataset.tier==t)&&(!q||e.dataset.q.indexOf(q)>=0);e.style.display=ok?'':'none';if(ok)n++});
document.getElementById('f-n').textContent='Showing '+n+' of '+all+' trades'}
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
ul.pb{margin:6px 0 0;padding-left:18px;font-size:.84rem;line-height:1.7;color:#cdd6e8}
"""
