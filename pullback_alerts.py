"""Leader-pullback swing signals for NSE stocks -> Telegram (alerts / paper record only - no orders are placed).

Rules (tested in run_rr_research.py on every signal, no cap, Jan 2024 - Dec 2026, 0.30% cost per round trip):
- Stock: NSE company share, price >= 50, 20-day turnover >= 25 cr, close above its 200-day average,
  6-month return in the top 30% of liquid stocks (a market leader), Nifty 50 above its 50-day average.
- Trigger: RSI(2) below 5 (a sharp 1-3 day dip inside an uptrend).
- Entry: buy limit 1% below the signal-day close, valid the next trading day only.
- Stop loss 3 ATR(14) below the limit price, target 3 ATR above it, exit at the close of the 10th trading day
  after entry if neither is hit.
Backtest: ~5.5 trades a week, win 57%, avg win +7.2% vs avg loss -5.5% (payoff 1.31), profit factor 1.73,
+1.7% per trade after costs, positive in both train (Jan 2024 - Jun 2025) and test (Jul 2025 - Dec 2026) halves.
Every signal is sent - no cap on the number of stocks or capital.

Run once each trading day after the close. Keeps data/pullback_signals.json (pending orders, open trades,
closed trades, recent log) and permanent logs data/swing_runs.csv (one line per run, OK or ERROR) and
data/swing_events.csv (every signal, fill, lapse and exit). Sends Telegram messages for new signals, fills,
stop/target/time exits, and an alert if a run fails. No token is printed.
"""
from __future__ import annotations

import csv
import html
import json
import re
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from raking import config, notify

PATH = config.DATA_DIR / "pullback_signals.json"
RSI_MAX, SL_ATR, TP_ATR, HOLD, LIMIT, COST, VERSION = 5, 3.0, 3.0, 10, 0.99, 0.003, 1
RUNS_CSV, EVENTS_CSV = config.DATA_DIR / "swing_runs.csv", config.DATA_DIR / "swing_events.csv"
RUN_FIELDS = ["run_at", "session", "status", "stocks", "signals", "filled", "exits", "open", "pending", "note"]
EVENT_FIELDS = ["date", "sym", "event", "price", "note"]
MAX_ATR_PCT = 8.0   # a wider daily range means bad data (split/bonus not adjusted) or a freak move: skip


def rs(x: float) -> str:
    return f"₹{x:,.2f}"


def fdate(d: str) -> str:
    return datetime.strptime(d, "%Y-%m-%d").strftime("%d %b")


def load(api, now: pd.Timestamp):
    """Daily panel of liquid NSE company shares + Nifty, with today's bar added from live quotes if needed.
    `now` is the start time of the run (so a run that crosses midnight still treats the same day as today)."""
    today = now.date()
    import run_short_research as rsr
    from raking.upstox import UpstoxError
    from run_swing_research import equities
    rsr.FROM = f"{today - timedelta(days=460):%Y-%m-%d}"
    nkey = config.INDICES["NIFTY"]["spot_key"]
    nf = rsr.daily(api, nkey, today)[["open", "high", "low", "close", "volume"]]
    frames, keys = {}, {}
    for sym, key in equities(api):
        try:
            d = rsr.daily(api, key, today)
        except UpstoxError:
            continue
        if len(d) > 220 and (d["close"] * d["volume"]).tail(260).mean() >= 1e8:
            frames[sym], keys[sym] = d[["open", "high", "low", "close", "volume"]], key
    tstr = f"{today:%Y-%m-%d}"
    sess = last_session(now)
    if sess is None:   # market open: never use today's unfinished candle
        nf = nf[nf.index < tstr]
        frames = {s: d[d.index < tstr] for s, d in frames.items()}
    elif nf.index[-1] < (tstr := sess):
        # today's daily candle is not in the history yet: build it from the end-of-day quotes
        qs = api.quotes([nkey] + list(keys.values()))

        def add(d: pd.DataFrame, qt: dict | None) -> pd.DataFrame:
            if tstr in d.index or not qt or not qt.get("last_price"):
                return d
            o = qt.get("ohlc") or {}
            row = pd.DataFrame({"open": [o.get("open")], "high": [o.get("high")], "low": [o.get("low")],
                                "close": [qt["last_price"]], "volume": [qt.get("volume") or 0]}, index=[tstr])
            return pd.concat([d, row.astype(float)])
        nf = add(nf, qs.get(nkey))
        frames = {s: add(d, qs.get(keys[s])) for s, d in frames.items()}
    return nf, frames


def last_session(now: pd.Timestamp) -> str | None:
    """Date of the last finished NSE session (before the open or on a holiday: the previous one), None while open."""
    from raking import holidays
    d, hm = datetime(now.year, now.month, now.day), (now.hour, now.minute)
    ok = lambda x: x.weekday() < 5 and not holidays.closed("NSE", x.replace(hour=12))
    if ok(d) and hm >= (9, 15):
        return f"{d:%Y-%m-%d}" if hm >= (15, 40) else None
    d -= timedelta(days=1)
    while not ok(d):
        d -= timedelta(days=1)
    return f"{d:%Y-%m-%d}"


def indicators(nf: pd.DataFrame, frames: dict):
    from run_short_research import Panel
    from run_pullback_research import extras
    idx = nf.index
    p = Panel(frames, idx)
    extras(p)
    nc = nf["close"]
    nifty_up = (nc > nc.rolling(50).mean()).reindex(idx).fillna(False).values[:, None]
    sig = (p.liq25 & (p.C > p.sma200) & p.F["F1"] & nifty_up & (p.rsi < RSI_MAX)).fillna(False)
    r126 = p.C / p.C.shift(126) - 1
    return p, sig, r126


def bar(p, sym: str, d: str) -> dict | None:
    if sym not in p.C.columns or d not in p.C.index:
        return None
    o, h, l, c = (float(X.at[d, sym]) for X in (p.O, p.H, p.L, p.C))
    return None if np.isnan(c) else {"o": o, "h": h, "l": l, "c": c}


def append_csv(path, fields: list[str], rows: list[dict]) -> None:
    """Permanent log: one line per run / per signal event (the JSON keeps only the recent ones)."""
    if not rows:
        return
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerows(rows)


def event(st: dict, d: str, sym: str, what: str, price=None, note: str = "") -> None:
    st.setdefault("log", []).append({"date": d, "sym": sym, "event": what,
                                     "price": None if price is None else round(float(price), 2), "note": note})


def record_run(st: dict, now: pd.Timestamp, status: str, **kw) -> None:
    row = {"run_at": f"{now:%Y-%m-%d %H:%M}", "status": status, **kw}
    st.setdefault("runs", []).append(row)
    st["runs"] = st["runs"][-60:]
    append_csv(RUNS_CSV, RUN_FIELDS, [row])


def safe_error(e: Exception) -> str:
    """Short error text for logs and Telegram, with anything that looks like a key or token masked."""
    return re.sub(r"[A-Za-z0-9_\-:.]{30,}", "***", f"{type(e).__name__}: {e}")[:160]


def sane(x: dict) -> str | None:
    """Why a signal's numbers are wrong, or None if they are fine: entry, SL and TP positive,
    SL < entry < TP, SL and TP the same distance from entry (3 ATR each), daily range realistic."""
    try:
        lim, sl, tp, atr = float(x["limit"]), float(x["sl"]), float(x["tp"]), float(x["atr_pct"])
    except (KeyError, TypeError, ValueError):
        return "missing numbers"
    if not all(np.isfinite(v) and v > 0 for v in (lim, sl, tp, atr)):
        return "price not positive"
    if not sl < lim < tp:
        return "SL/TP on the wrong side of the entry"
    if abs((tp - lim) - (lim - sl)) > 0.02 + 0.001 * lim:
        return "SL and TP not the same distance from the entry"
    if atr > MAX_ATR_PCT:
        return f"daily range {atr:.1f}% is above {MAX_ATR_PCT:g}% (bad price data or a freak move)"
    return None


def net(entry: float, exit_: float) -> float:
    return exit_ / entry * (1 - COST / 2) ** 2 - 1


def step(st: dict, p, d: str) -> list[str]:
    """Advance pending orders and open trades through bar d. Returns Telegram lines."""
    msgs, keep = [], []
    for o in st["pending"]:
        if o["signal"] >= d:
            keep.append(o)
            continue
        b = bar(p, o["sym"], d)
        if b is None:                      # no trade in the stock that day - the order lapses
            event(st, d, o["sym"], "LAPSED", o["limit"], "no trading")
            msgs.append(f"⚪ <b>{o['sym']}</b> limit {rs(o['limit'])} lapsed (no trading {fdate(d)}).")
            continue
        if b["l"] > o["limit"] or np.isnan(b["l"]):
            event(st, d, o["sym"], "NOT FILLED", o["limit"], f"low {b['l']:.2f}")
            msgs.append(f"⚪ <b>{o['sym']}</b> not filled on {fdate(d)} (low {rs(b['l'])} > limit {rs(o['limit'])}) - "
                        f"cancel the order.")
            continue
        px = min(b["o"], o["limit"]) if not np.isnan(b["o"]) else o["limit"]
        t = {**o, "entry": round(px, 2), "entry_date": d, "days": 0, "last": b["c"]}
        event(st, d, o["sym"], "BOUGHT", px)
        if b["l"] <= o["sl"]:
            ret = net(px, o["sl"])
            st["closed"].append({**t, "exit": o["sl"], "exit_date": d, "why": "SL (same day)", "ret": round(ret, 4)})
            event(st, d, o["sym"], "SL", o["sl"], f"{ret * 100:+.1f}% same day")
            msgs.append(f"🔴 <b>{o['sym']}</b> filled {rs(px)} and hit SL {rs(o['sl'])} the same day: {ret * 100:+.1f}%")
            continue
        st["open"].append(t)
        msgs.append(f"✅ <b>{o['sym']}</b> bought {rs(px)} on {fdate(d)} · SL {rs(o['sl'])} · TP {rs(o['tp'])}")
    st["pending"] = keep
    still = []
    for t in st["open"]:
        if t["entry_date"] >= d:
            still.append(t)
            continue
        b = bar(p, t["sym"], d)
        if b is None:
            still.append(t)
            continue
        t["days"] += 1
        sl, tp, xp, why = t["sl"], t["tp"], None, ""
        if not np.isnan(b["o"]) and b["o"] <= sl:
            xp, why = b["o"], "SL (gap open below)"
        elif b["l"] <= sl:
            xp, why = sl, "SL"
        elif not np.isnan(b["o"]) and b["o"] >= tp:
            xp, why = b["o"], "TARGET (gap open above)"
        elif b["h"] >= tp:
            xp, why = tp, "TARGET"
        elif t["days"] >= HOLD:
            xp, why = b["c"], f"TIME ({HOLD} days)"
        if xp is None:
            t["last"] = b["c"]
            if t["days"] == HOLD - 1:
                msgs.append(f"⏰ <b>{t['sym']}</b> last day tomorrow: sell near the close if SL/TP not hit "
                            f"(now {rs(b['c'])}, {net(t['entry'], b['c']) * 100:+.1f}%).")
            still.append(t)
            continue
        ret = net(t["entry"], xp)
        st["closed"].append({**t, "exit": round(xp, 2), "exit_date": d, "why": why, "ret": round(ret, 4)})
        event(st, d, t["sym"], why.split(" (")[0], xp, f"{ret * 100:+.1f}% after {t['days']} days")
        icon = "🟢" if ret > 0 else "🔴"
        msgs.append(f"{icon} <b>{t['sym']}</b> exit {why} {rs(xp)} on {fdate(d)} after {t['days']} days: "
                    f"<b>{ret * 100:+.1f}%</b> (entry {rs(t['entry'])})")
    st["open"] = still
    return msgs


def new_signals(st: dict, p, sig: pd.DataFrame, r126: pd.DataFrame, d: str, nxt: str) -> list[dict]:
    busy = {x["sym"] for x in st["pending"] + st["open"]}
    out = []
    for sym in sig.columns[sig.loc[d].values]:
        if sym in busy:
            continue
        c, atr = float(p.C.at[d, sym]), float(p.atr.at[d, sym])
        if np.isnan(atr) or atr <= 0:
            continue
        lim = round(c * LIMIT, 2)
        x = {"sym": sym, "signal": d, "valid": nxt, "close": round(c, 2), "limit": lim,
                    "sl": round(lim - SL_ATR * atr, 2), "tp": round(lim + TP_ATR * atr, 2),
                    "atr_pct": round(atr / c * 100, 2), "rsi2": round(float(p.rsi.at[d, sym]), 1),
                    "r6m": round(float(r126.at[d, sym]) * 100, 1)}
        if sane(x) is None:
            out.append(x)
    return sorted(out, key=lambda x: x["rsi2"])


def card(i: int, s: dict) -> str:
    return (f"<b>{i}. {html.escape(s['sym'])}</b>\n"
            f"Entry: <b>{rs(s['limit'])}</b> (buy limit)\n"
            f"SL: <b>{rs(s['sl'])}</b> (-{(s['limit'] - s['sl']) / s['limit'] * 100:.1f}%)\n"
            f"TP: <b>{rs(s['tp'])}</b> (+{(s['tp'] - s['limit']) / s['limit'] * 100:.1f}%)\n"
            f"Hold: up to {HOLD} trading days")


def chunks(lines: list[str], head: str) -> list[str]:
    out, cur = [], head
    for ln in lines:
        if len(cur) + len(ln) > 3800:
            out.append(cur)
            cur = head + " (cont.)"
        cur += "\n\n" + ln
    out.append(cur)
    return out


def next_trading_day(d: str) -> str:
    from raking import holidays
    x = datetime.strptime(d, "%Y-%m-%d") + timedelta(days=1)
    while x.weekday() >= 5 or holidays.closed("NSE", x.replace(hour=12)):
        x += timedelta(days=1)
    return f"{x:%Y-%m-%d}"


def load_state() -> dict:
    try:
        st = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    if st.get("version") != VERSION:
        st = {"version": VERSION, "last_bar": None, "pending": [], "open": [], "closed": []}
    st.setdefault("log", [])
    st.setdefault("runs", [])
    return st


def save_state(st: dict) -> None:
    st["log"] = st["log"][-300:]
    st["closed"] = st["closed"][-500:]
    PATH.write_text(json.dumps(st, indent=1), encoding="utf-8")


def run(st: dict, now: pd.Timestamp) -> None:
    from raking.upstox import Upstox
    bad = [(o, sane(o)) for o in st["pending"] if sane(o)]
    if bad:   # orders already sent whose numbers fail the check: cancel them at once and say so
        st["pending"] = [o for o in st["pending"] if not sane(o)]
        for o, why in bad:
            event(st, f"{now:%Y-%m-%d}", o["sym"], "CANCELLED", o["limit"], why)
        append_csv(EVENTS_CSV, EVENT_FIELDS, st["log"][-len(bad):])
        save_state(st)
        for m in chunks([f"<b>{html.escape(o['sym'])}</b>: {html.escape(w)}" for o, w in bad],
                        "⚠️ <b>Swing signal cancelled - do not buy</b>"):
            notify.send(m)
    if st["last_bar"] and st["last_bar"] == last_session(now):
        print("Already done for", st["last_bar"])   # extra timer runs stop here, before loading any data
        return
    api = Upstox()
    api.min_gap = 0.2
    nf, frames = load(api, now)
    p, sig, r126 = indicators(nf, frames)
    dates = [d for d in p.dates if not st["last_bar"] or d > st["last_bar"]]
    if not dates:
        if st["last_bar"]:
            st["next_due"] = f"{next_trading_day(st['last_bar'])} 17:30"
        record_run(st, now, "OK", session=st["last_bar"], stocks=len(frames), note="nothing new (already done)")
        save_state(st)
        print("Nothing new since", st["last_bar"])
        return
    latest = dates[-1]
    n0 = len(st["log"])
    upd = []
    for d in dates:
        upd += step(st, p, d)
    st["last_bar"] = latest
    nxt = next_trading_day(latest)
    new = new_signals(st, p, sig, r126, latest, nxt)
    for x in new:
        event(st, latest, x["sym"], "SIGNAL", x["limit"], f"SL {x['sl']:.2f} · TP {x['tp']:.2f} · buy on {nxt}")
    st["pending"] += new
    st["updated"] = f"{now:%Y-%m-%d %H:%M}"
    st["next_due"] = f"{nxt} 17:30"
    st["rules"] = {"rsi2_below": RSI_MAX, "sl_atr": SL_ATR, "tp_atr": TP_ATR, "max_days": HOLD, "limit_pct": 1}
    evs = st["log"][n0:]
    record_run(st, now, "OK", session=latest, stocks=len(frames), signals=len(new),
               filled=sum(e["event"] == "BOUGHT" for e in evs),
               exits=sum(e["event"] in ("SL", "TARGET", "TIME") for e in evs),
               open=len(st["open"]), pending=len(st["pending"]))
    append_csv(EVENTS_CSV, EVENT_FIELDS, evs)
    save_state(st)
    parts = [card(i + 1, x) for i, x in enumerate(new)]
    if new:
        parts.append(f"Buy orders valid {fdate(nxt)} only - cancel if not filled. "
                     f"Exit at the close of day {HOLD} if SL/TP is not hit.")
    else:
        parts.append("No new signal today.")
    parts += upd
    if st["open"]:
        parts.append("<b>Open:</b> " + ", ".join(
            f"{t['sym']} {net(t['entry'], t.get('last', t['entry'])) * 100:+.1f}% (day {t['days']}/{HOLD})"
            for t in st["open"]))
    for m in chunks(parts, f"🌱 <b>Swing signals · {fdate(nxt)}</b>"):
        notify.send(m)
    print(f"Bar {latest}: {len(new)} new signals, {len(st['open'])} open, {len(st['pending'])} pending, "
          f"{len(upd)} updates, {len(frames)} stocks.")


def main() -> None:
    now = pd.Timestamp.now(tz=config.TZ)
    try:
        run(load_state(), now)
    except Exception as e:
        err = safe_error(e)
        st = load_state()          # log the failure on the last good state, never on a half-updated one
        record_run(st, now, "ERROR", session=st.get("last_bar"), note=err)
        save_state(st)
        notify.send(f"⚠️ <b>Swing scan failed</b> ({now:%d %b %H:%M})\n{html.escape(err)}\n"
                    "The backup run will try again; no orders are affected.")
        raise


if __name__ == "__main__":
    main()
