"""One scheduled scan (GitHub Actions runs this every 5 minutes on weekdays).

 * 09:15-15:30 IST : scan Nifty / Bank Nifty / Sensex / F&O stocks, send Telegram alerts for new signals and results
 * first scan of the day : "scanner running" message (or an error message if the token / data fails)
 * after 15:30 IST : one end-of-day summary
 * every run : rebuilds the live page (docs/index.html and LIVE.md)

Run by hand:  python scan_once.py        (python scan_once.py demo -> demo data, no alerts)
"""
import base64
import json
import html
import sys

import pandas as pd

from raking import analysis, config, hold2, live, notify, site, store, tiertrack

STATE = config.DATA_DIR / "state.json"


def load_state(today: str) -> dict:
    try:
        st = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        st = {}
    if st.get("day") != today:
        st = {"day": today, "start_sent": False, "eod_sent": False, "errors_sent": []}
    return st


def lot_pnl(s: dict) -> float | None:
    """1-lot P&L after brokerage, taxes and slippage."""
    return analysis.net_pnl(s)


LINE = "━━━━━━━━━━━━━━━━"


def eod_text(saved: dict, today: str, everything: dict | None = None) -> str:
    """Market-close report: today's trades, result of each, today's R and the running record."""
    icon = {"TP": "🎯", "SL": "🛑", "TIME": "⏱️", "OPEN": "🟡"}
    sigs = store.today_signals(saved, today)
    lines = [f"📊 <b>MARKET CLOSE REPORT</b> · {pd.Timestamp(today):%a %d %b}", LINE]
    if not sigs:
        lines.append("No signal today.")
    else:
        tp = sum(s.get("result") == "TP" for s in sigs)
        sl = sum(s.get("result") == "SL" for s in sigs)
        lines.append(f"<b>Today</b> · {len(sigs)} signal{'s' * (len(sigs) != 1)} · 🎯 {tp} · 🛑 {sl}")
        for s in sigs:
            r, p = s.get("r"), lot_pnl(s)
            lines.append(f"{icon.get(s.get('result'), '•')} {s['signal_time']} <b>{html.escape(s['option'])}</b>")
            lines.append(f"     {notify._rs(s.get('opt_entry'))} → {notify._rs(s.get('opt_exit'))}"
                         + (f" · {float(r):+.1f}R" if r is not None else "")
                         + (f" · ₹{p:+,.0f}" if p is not None else ""))
        rs = [float(s["r"]) for s in sigs if s.get("r") is not None]
        ps = [lot_pnl(s) for s in sigs if lot_pnl(s) is not None]
        if rs:
            lines.append(f"💰 <b>{sum(rs):+.1f}R · ₹{sum(ps):+,.0f}</b> <i>(1 lot, after costs)</i>")
    if everything:
        blk = [s for s in store.today_signals(everything, today, include_blocked=True) if s.get("blocked")]
        if blk:
            lines += ["", f"🚫 <b>Skipped by filters</b> · {len(blk)}"]
            for s in blk[:6]:
                why = html.escape(str(s.get("block_reason") or "filter").split(" (")[0].split(":")[0][:38])
                lines.append(f"{icon.get(s.get('result'), '•')} {html.escape(s['option'])} · {why}")
            if len(blk) > 6:
                lines.append(f"… and {len(blk) - 6} more")
    done = [s for s in saved.values() if s.get("result") in ("TP", "SL", "TIME")]
    if done:
        r = pd.Series([float(s["r"]) for s in done])
        p = sum(lot_pnl(s) or 0 for s in done)
        lines += ["", LINE, f"📈 <b>All-time</b> · {len(done)} trades · win {(r > 0).mean() * 100:.0f}%",
                  f"<b>{r.sum():+.1f}R · ₹{p:+,.0f}</b> <i>(1 lot, after costs)</i>"]
        for name, grp in (("Index", [s for s in done if s["index"] in config.INDICES]),
                          ("Stocks", [s for s in done if s["index"] not in config.INDICES])):
            if grp:
                lines.append(f"• {name}: {len(grp)} · ₹{sum(lot_pnl(s) or 0 for s in grp):+,.0f}")
    tt = tiertrack.summary(saved)
    if tt:
        lines += ["", tt]
    sw = swing_open()
    if sw:
        lines += ["", f"🔄 Swing: {sw} open"]
    return "\n".join(lines)


def market_overview() -> dict:
    """Index levels, change vs previous close, opening gap and India VIX from live quotes (empty dict if unavailable)."""
    try:
        from raking.quality import VIX_KEY
        from raking.upstox import Upstox
        api = Upstox()
        keys = {i: config.INDICES[i]["spot_key"] for i in config.INDICES}
        q = api.quotes(list(keys.values()) + [VIX_KEY])
        out = {}
        for name, k in {**keys, "VIX": VIX_KEY}.items():
            v = q.get(k) or next((x for x in q.values() if str(x.get("symbol", "")).upper() in (k.split("|")[1].upper(),)), None)
            if not v or not v.get("last_price"):
                continue
            ohlc = v.get("ohlc") or {}
            last = float(v["last_price"])
            nc = v.get("net_change")
            pc = last - float(nc) if nc is not None else 0.0   # previous close (ohlc.close is the live/day close)
            out[name] = {"last": last, "chg": (last / pc - 1) * 100 if pc else None,
                         "gap": (float(ohlc["open"]) / pc - 1) * 100 if pc and ohlc.get("open") else None}
        return out
    except Exception as e:   # never block the scan for a greeting
        print("market overview failed:", repr(e)[:120])
        return {}


def _arrow(x) -> str:
    return "" if x is None else f"{'▲' if x >= 0 else '▼'} {abs(x):.2f}%"


def start_text(today: str, saved: dict, mkt: dict | None = None) -> str:
    """Morning message: market overview, yesterday's result, what is open, today's plan."""
    d = pd.Timestamp(today)
    lines = [f"🌅 <b>GOOD MORNING</b> · {d:%a %d %b}", LINE]
    if mkt:
        lines.append("📊 <b>Market</b>")
        for name in config.INDICES:
            m = mkt.get(name)
            if m:
                gap = f" · gap {m['gap']:+.2f}%" if m.get("gap") is not None else ""
                lines.append(f"{config.label(name)}  <b>{m['last']:,.0f}</b>  {_arrow(m['chg'])}{gap}")
        v = mkt.get("VIX")
        if v:
            mood = "low · small moves, weaker setups" if v["last"] < 13 else "normal" if v["last"] < 20 else "high · big swings"
            lines.append(f"India VIX  <b>{v['last']:.1f}</b>  {_arrow(v['chg'])} · {mood}")
        lines.append("")
    prev = sorted({s["day"] for s in saved.values() if s["day"] < today and not s.get("blocked")})
    if prev:
        pd_ = prev[-1]
        ys = [s for s in saved.values() if s["day"] == pd_ and not s.get("blocked") and s.get("result") in ("TP", "SL", "TIME")]
        rs = [float(s["r"]) for s in ys if s.get("r") is not None]
        ps = [lot_pnl(s) for s in ys if lot_pnl(s) is not None]
        if ys:
            lines.append(f"📋 <b>Last session</b> ({pd.Timestamp(pd_):%a %d %b}): {len(ys)} trade{'s' * (len(ys) != 1)} · "
                         f"🎯 {sum(s['result'] == 'TP' for s in ys)} · 🛑 {sum(s['result'] == 'SL' for s in ys)}"
                         + (f" · <b>{sum(rs):+.1f}R · ₹{sum(ps):+,.0f}</b>" if rs and ps else ""))
    done = [s for s in saved.values() if s.get("result") in ("TP", "SL", "TIME")]
    if done:
        r = pd.Series([float(s["r"]) for s in done])
        lines.append(f"📈 Record: {len(done)} trades · win {(r > 0).mean() * 100:.0f}% · ₹{sum(lot_pnl(s) or 0 for s in done):+,.0f}")
    carry = [s for s in tiertrack.open_carry(saved, today) if not s.get("blocked")]
    if carry:
        lines.append(f"🌙 Holding overnight: {', '.join(s['index'] for s in carry)} (exit 15:15)")
    sw = swing_open()
    if sw:
        lines.append(f"🔄 Swing trades open: {sw}")
    return "\n".join(lines)


def swing_open() -> int:
    """Open swing trades (from the swing scan's state file)."""
    try:
        return len(json.loads((config.DATA_DIR / "pullback_signals.json").read_text(encoding="utf-8")).get("open") or [])
    except (OSError, ValueError):
        return 0


def token_days_left() -> int | None:
    """Days until the Upstox token expires (read from the token itself, nothing is sent anywhere)."""
    try:
        part = config.upstox_token().split(".")[1]
        exp = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("exp")
        return int((exp - pd.Timestamp.now(tz="UTC").timestamp()) // 86400) if exp else None
    except (IndexError, ValueError, TypeError):
        return None


def week_text(saved: dict, today: str) -> str:
    """Weekly report: headline result, day by day, best / worst, by segment, side and tier."""
    start = str((pd.Timestamp(today) - pd.Timedelta(days=6)).date())
    done = [s for s in saved.values() if start <= s["day"] <= today and s.get("result") in ("TP", "SL", "TIME")
            and not s.get("blocked") and s.get("r") is not None]
    lines = [f"🗓️ <b>WEEKLY REPORT</b> · {pd.Timestamp(start):%d %b} – {pd.Timestamp(today):%d %b}", LINE]
    if not done:
        lines.append("No closed trades this week.")
        return "\n".join(lines)
    r = pd.Series([float(s["r"]) for s in done])
    pnl = sum(lot_pnl(s) or 0 for s in done)
    gp, gl = r[r > 0].sum(), -r[r <= 0].sum()
    lines += [f"{'🟢' if pnl >= 0 else '🔴'} <b>₹{pnl:+,.0f} · {r.sum():+.1f}R</b> <i>(1 lot, after costs)</i>",
              f"{len(done)} trades · 🎯 {int((r > 0).sum())} · 🛑 {int((r <= 0).sum())} · win {(r > 0).mean() * 100:.0f}%"
              + (f" · profit factor {gp / gl:.1f}" if gl > 0 else ""), "", "<b>Day by day</b>"]
    for day in sorted({s["day"] for s in done}):
        ds = [s for s in done if s["day"] == day]
        dr = sum(float(s["r"]) for s in ds)
        lines.append(f"{'🟩' if dr > 0 else '🟥' if dr < 0 else '⬜'} {pd.Timestamp(day):%a %d} · {len(ds)} trade{'s' * (len(ds) != 1)}"
                     f" · {dr:+.1f}R · ₹{sum(lot_pnl(s) or 0 for s in ds):+,.0f}")
    best = max(done, key=lambda s: lot_pnl(s) or -1e18)
    worst = min(done, key=lambda s: lot_pnl(s) or 1e18)
    lines += ["", f"🏆 Best: <b>{html.escape(best['option'])}</b> ₹{lot_pnl(best) or 0:+,.0f}",
              f"⚠️ Worst: <b>{html.escape(worst['option'])}</b> ₹{lot_pnl(worst) or 0:+,.0f}", "", "<b>By segment</b>"]
    groups = [("Index", [s for s in done if s["index"] in config.INDICES]),
              ("Stocks", [s for s in done if s["index"] not in config.INDICES]),
              ("Calls", [s for s in done if s["side"] == "CE"]), ("Puts", [s for s in done if s["side"] == "PE"])]
    groups += [(f"{tr} tier", [s for s in done if s.get("tier") == tr]) for tr in ("Strong", "Average", "Weak")]
    for name, grp in groups:
        if grp:
            w = sum(1 for s in grp if float(s["r"]) > 0)
            lines.append(f"• {name}: {len(grp)} · win {w * 100 // len(grp)}% · {sum(float(s['r']) for s in grp):+.1f}R · "
                         f"₹{sum(lot_pnl(s) or 0 for s in grp):+,.0f}")
    tt = tiertrack.summary(saved, str(start))
    if tt:
        lines += ["", tt.replace("method:", "method this week:")]
    sw = swing_open()
    if sw:
        lines += ["", f"🔄 Swing trades open: {sw}"]
    return "\n".join(lines)


def save_live_state(out, status: str) -> None:
    """Today's candles, indicators and condition checklist for the online dashboard."""
    path = config.DATA_DIR / "live_state.json"
    if out is None:
        try:
            st = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            st = {}
        st["market"] = status
        st["checked_at"] = pd.Timestamp.now(tz=config.TZ).strftime("%Y-%m-%d %H:%M:%S")
        path.write_text(json.dumps(st), encoding="utf-8")
        return
    charts = {}
    for k, d in out["charts"].items():
        c = d[["bar_close", "open", "high", "low", "close", "vwap", "ema_f", "ema_s"]].copy()
        c["bar_close"] = c["bar_close"].dt.strftime("%Y-%m-%d %H:%M")
        charts[k] = c.round(2).to_dict("list")
    st = {"updated": out["time"].strftime("%Y-%m-%d %H:%M:%S"), "market": status,
          "status": out["status"], "candidates": out.get("candidates", []), "top_stocks": out.get("top_stocks", []),
          "checks": out["checks"], "charts": charts,
          "checked_at": pd.Timestamp.now(tz=config.TZ).strftime("%Y-%m-%d %H:%M:%S")}
    path.write_text(json.dumps(st, default=str), encoding="utf-8")


def scan_gap_minutes(now: pd.Timestamp, path=None) -> float | None:
    """Minutes since the previous scan today, when that gap is too long (> 15 min) - None otherwise.
    A gap means GitHub skipped or restarted the run and signals may have been missed."""
    path = path or config.DATA_DIR / "live_state.json"
    try:
        last = pd.Timestamp(json.loads(path.read_text(encoding="utf-8"))["checked_at"]).tz_localize(config.TZ)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if last.date() != now.date() or (last.hour, last.minute) < (9, 15):
        return None
    gap = (now - last).total_seconds() / 60
    return round(gap) if gap > 15 else None


def exits_only() -> None:
    closed = live.fast_exits()
    for s in closed:
        print(f"  EXIT {s['option']}: {s['result']} at {s['exit_time']} premium {s.get('opt_exit')}")
    print(f"Exit check {pd.Timestamp.now(tz=config.TZ):%H:%M:%S}: {len(closed)} closed")


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "exits":
        return exits_only()
    is_demo = len(sys.argv) > 1 and sys.argv[1] == "demo"
    now = pd.Timestamp.now(tz=config.TZ)
    today = str(now.date())
    st = load_state(today)
    out = None
    weekday = now.weekday() < 5

    if is_demo or live.market_open():
        gap = None if is_demo else scan_gap_minutes(now)
        if gap:
            notify.send(f"⚠️ Scanner was silent for {gap} min - it is running again now. "
                        "Signals in that gap may have been missed.")
        out = live.scan(send_alerts=not is_demo, demo_mode=is_demo)
        print("Scan time:", out["time"].strftime("%Y-%m-%d %H:%M:%S"))
        for idx, msg in out["status"].items():
            print(f"  {idx}: {msg}")
            if not msg.startswith("OK") and msg not in st["errors_sent"] and not is_demo:
                notify.send(f"⚠️ {config.label(idx)}: {msg}")
                st["errors_sent"].append(msg)
        if not st["start_sent"] and not is_demo and all(v.startswith("OK") for v in out["status"].values()):
            notify.send(start_text(today, store.active(store.load()), market_overview()))
            st["start_sent"] = True
        for s in out["today"]:
            print(f"  SIGNAL {s['option']} @ {s['signal_time']}  future entry {s['entry']} SL {s['sl']} "
                  f"target {s['tp']}  premium {s.get('opt_entry')}  result {s.get('result')}")
    else:
        print("Market closed - scan skipped.")

    everything = store.load(store.DEMO_STORE if is_demo else None)
    saved = store.active(everything)
    if weekday and not is_demo and (now.hour, now.minute) > (15, 30) and not st["eod_sent"]:
        notify.send(eod_text(saved, today, everything))
        if now.weekday() == 4:   # Friday: weekly report
            notify.send(week_text(saved, today))
        days = token_days_left()
        if days is not None and days <= 15:
            notify.send(f"🔑 Your Upstox token expires in {days} day(s). "
                        "Generate a new Analytics Token on the Upstox Developer Apps page and update the "
                        "UPSTOX_ANALYTICS_TOKEN secret on GitHub.")
        st["eod_sent"] = True

    status = "🟢 Market open" if live.market_open() else "⚪ Market closed"
    if not is_demo:
        site.build(out, saved, status)
        save_live_state(out, status)
        STATE.write_text(json.dumps(st, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
