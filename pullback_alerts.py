"""Leader-pullback swing signals for NSE stocks -> Telegram (alerts / paper record only - no orders are placed).

Rules (tested in run_rr_research.py on every signal, no cap, Jan 2024 - Dec 2026, 0.30% cost per round trip):
- Stock: NSE company share, price >= 50, 20-day turnover >= 25 cr, close above its 200-day average,
  6-month return in the top 30% of liquid stocks (a market leader). No Nifty filter since 12 Dec 2026 (it was
  Nifty 50 above its 50-day average): run_swingmore_research.py, 2022-26: 1,006 trades vs 449, +74% total profit, +2.2% vs +2.9% per trade.
- Trigger: RSI(2) below 3 (a sharp 1-3 day dip inside an uptrend).
- Entry: buy limit 2% below the signal-day close, valid the next trading day only.
- Stop loss 6 ATR(14) below the limit price (a safety stop; 3 ATR until 7 Dec 2026), target 2 ATR above it, exit at the close of the 10th trading day
  after entry if neither is hit.
Backtest (run_setup_research.py, 4 Dec 2026): ~2.5 trades/week, win 65%, profit factor 2.53, +3.0%/trade after costs,
test half (Jul 2025 on) +1.9%/trade. Old rule (RSI2 < 5, limit 1%, TP 3 ATR): +1.75%/trade, test +0.6%.
Every signal is sent - no cap on the number of stocks or capital.
F&O stocks also get an option PAPER TEST line: buy 1 lot of the ATM call (expiry >= 15 trading days away), exit at
the stock's SL/TP or at the close of day 5 (run_optbuy_research.py, 5 Dec 2026: best option-buying setup, not yet proven).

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

import math

import numpy as np
import pandas as pd

from raking import config, notify

PATH = config.DATA_DIR / "pullback_signals.json"
# SL 3 -> 6 ATR on 7 Dec 2026 (run_swingdeep_research.py, 2022-26): a tight stop sold normal dips at the low.
# Per trade +2.74% -> +3.31% (2022-24) and +1.72% -> +1.93% (2025-26); 2022 -0.19% -> +0.41%.
RSI_MAX, SL_ATR, TP_ATR, HOLD, LIMIT, COST, VERSION = 2, 6.0, 2.0, 10, 0.98, 0.003, 1
STRONG_RSI = 2.0   # RSI(2) below this = a strong signal (run_swingmore_research.py: avg +3.3% vs +2.2% overall)
MIN_TURNOVER_CR = 10   # was 25 until 19 Dec 2026: ~45% more signals, similar quality (data/swinguniv_research.txt)
NIFTY_FILTER = False   # True = only when Nifty 50 is above its 50-day average (the rule until 12 Dec 2026)
SL_CAP = 0.15   # 1 Jan 2027: the stop is never more than 15% below the entry (offline 2022-26: worst loss -32% -> -16%, avg +2.87% -> +2.57%/trade, PF 2.49 -> 2.17)
OLD_SL_TP = ((3.0, 2.0), (3.0, 3.0))   # earlier rules: orders made under them still pass the check
RUNS_CSV, EVENTS_CSV = config.DATA_DIR / "swing_runs.csv", config.DATA_DIR / "swing_events.csv"
RUN_FIELDS = ["run_at", "session", "status", "stocks", "signals", "filled", "exits", "open", "pending", "note"]
EVENT_FIELDS = ["date", "sym", "event", "price", "note"]
MAX_ATR_PCT = 8.0   # a wider daily range means bad data (split/bonus not adjusted) or a freak move: skip
QTY = 10   # shares per trade used for the rupee P&L (alerts only, change freely)
OPT_DAYS, OPT_MIN_LEFT = 5, 15   # option paper test: exit by day 5, expiry with >= 15 trading days left
SOLD_AS = {"SL": "STOP", "TARGET": "TARGET", "TIME": "TIME UP"}


def rs(x: float) -> str:
    return f"₹{x:,.2f}"


def fdate(d: str) -> str:
    return datetime.strptime(d, "%Y-%m-%d").strftime("%d %b")


def inr(x: float) -> str:
    return f"{'+' if x >= 0 else '-'}₹{abs(x):,.0f}"


def qty(price: float) -> int:
    return QTY


def exit_by(entry_date: str) -> str:
    """Last day of the trade: the close of the HOLD-th trading day after the entry day."""
    d = entry_date
    for _ in range(HOLD):
        d = next_trading_day(d)
    return d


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
    nifty_up = (nc > nc.rolling(50).mean()).reindex(idx).fillna(False).values[:, None] if NIFTY_FILTER else True
    r126 = p.C / p.C.shift(126) - 1
    # wider universe from 19 Dec 2026 (run_swinguniv_research.py): turnover >= Rs 10 cr instead of 25 cr, momentum ranked inside it
    turn = (p.C * p.V).rolling(20).mean() / 1e7
    liq = (turn >= MIN_TURNOVER_CR) & (p.C >= 50)
    top = r126.where(liq).rank(axis=1, pct=True) >= 0.7
    sig = (liq & (p.C > p.sma200) & top & nifty_up & (p.rsi < RSI_MAX)).fillna(False)
    p.core = p.liq25   # shares the old Rs 25 cr rule already covered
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
    SL < entry < TP, SL and TP at the rule distances (current or earlier rules), daily range realistic."""
    try:
        lim, sl, tp, atr = float(x["limit"]), float(x["sl"]), float(x["tp"]), float(x["atr_pct"])
    except (KeyError, TypeError, ValueError):
        return "missing numbers"
    if not all(np.isfinite(v) and v > 0 for v in (lim, sl, tp, atr)):
        return "price not positive"
    if not sl < lim < tp:
        return "SL/TP on the wrong side of the entry"
    ratio = (lim - sl) / (tp - lim)   # SL distance / TP distance, e.g. 6 ATR / 2 ATR = 3
    capped = abs(sl - lim * (1 - SL_CAP)) <= 0.02   # wide-ATR stock: stop held at the 15% cap
    if not capped and not any(abs(ratio - a / b) <= 0.03 * a / b + 0.02 for a, b in ((SL_ATR, TP_ATR), *OLD_SL_TP)):
        return "SL and TP not at the rule distances from the entry"
    if atr > MAX_ATR_PCT:
        return f"daily range {atr:.1f}% is above {MAX_ATR_PCT:g}% (bad price data or a freak move)"
    return None


def net(entry: float, exit_: float) -> float:
    return exit_ / entry * (1 - COST / 2) ** 2 - 1


def step(st: dict, p, d: str) -> list[str]:
    """Advance pending orders and open trades through bar d. Returns Telegram lines."""
    msgs, keep, unfilled = [], [], []
    for o in st["pending"]:
        if o["signal"] >= d:
            keep.append(o)
            continue
        b = bar(p, o["sym"], d)
        if b is None:                      # no trade in the stock that day - the order lapses
            event(st, d, o["sym"], "LAPSED", o["limit"], "no trading")
            msgs.append(f"⚪ <b>LAPSED</b> {html.escape(o['sym'])} · no trading {fdate(d)} · cancel the order")
            continue
        if b["l"] > o["limit"] or np.isnan(b["l"]):
            event(st, d, o["sym"], "NOT FILLED", o["limit"], f"low {b['l']:.2f}")
            unfilled.append(html.escape(o['sym']))
            continue
        px = min(b["o"], o["limit"]) if not np.isnan(b["o"]) else o["limit"]
        t = {**o, "entry": round(px, 2), "entry_date": d, "days": 0, "last": b["c"], "qty": qty(px),
             "exit_by": exit_by(d)}
        event(st, d, o["sym"], "BOUGHT", px)
        if b["l"] <= o["sl"]:
            ret = net(px, o["sl"])
            st["closed"].append({**t, "exit": o["sl"], "exit_date": d, "why": "SL (same day)", "ret": round(ret, 4)})
            event(st, d, o["sym"], "SL", o["sl"], f"{ret * 100:+.1f}% same day")
            msgs.append(f"🔴 <b>BOUGHT + STOP HIT</b> {html.escape(o['sym'])} {rs(px)} same day · "
                        f"<b>{ret * 100:+.1f}% ({inr(ret * px * t['qty'])})</b>")
            continue
        st["open"].append(t)
        msgs.append(f"✅ <b>BOUGHT</b> {html.escape(o['sym'])} {rs(px)} × {t['qty']} · SL {rs(o['sl'])} · TP {rs(o['tp'])} · "
                    f"last day {fdate(t['exit_by'])}" + (f"\n   📈 call {html.escape(o['opt']['symbol'])}"
                    + (f" ≈ {rs(o['opt']['entry'])} · SL ≈ {rs(o['opt']['sl'])} · TP ≈ {rs(o['opt']['tp'])}" if o['opt'].get('entry') else "")
                    + f" · exit by {fdate(o['opt']['exit_by'])} close" if o.get("opt") else ""))
    if unfilled:
        msgs.insert(0, f"⚪ <b>NOT FILLED</b> {', '.join(unfilled)} · cancel these orders")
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
                msgs.append(f"⏰ <b>LAST DAY TOMORROW</b> {html.escape(t['sym'])} · sell near the close if SL/TP not hit")
            if t.get("opt") and t["days"] == OPT_DAYS - 1:
                msgs.append(f"📈 <b>CALL LAST DAY TOMORROW</b> {html.escape(t['opt']['symbol'])} · sell near the close")
            still.append(t)
            continue
        ret = net(t["entry"], xp)
        st["closed"].append({**t, "exit": round(xp, 2), "exit_date": d, "why": why, "ret": round(ret, 4)})
        event(st, d, t["sym"], why.split(" (")[0], xp, f"{ret * 100:+.1f}% after {t['days']} days")
        icon = "🟢" if ret > 0 else "🔴"
        q = t.get("qty") or qty(t["entry"])
        msgs.append(f"{icon} <b>SOLD · {SOLD_AS.get(why.split(' (')[0], why)}</b> {html.escape(t['sym'])} {rs(xp)} · day {t['days']} · "
                    f"<b>{ret * 100:+.1f}% ({inr(ret * t['entry'] * q)})</b>"
                    + ("\n   📈 close the call too" if t.get("opt") and t["days"] <= OPT_DAYS else ""))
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
                    "sl": round(max(lim - SL_ATR * atr, lim * (1 - SL_CAP)), 2), "tp": round(lim + TP_ATR * atr, 2),
                    "atr_pct": round(atr / c * 100, 2), "rsi2": round(float(p.rsi.at[d, sym]), 1),
                    "r6m": round(float(r126.at[d, sym]) * 100, 1),
                    "wide": not bool(p.core.at[d, sym])}
        if sane(x) is None:
            # Evidence only; the existing candidate/entry/alert rules are unchanged.
            x["strategy_id"] = "swing-rsi2-pullback"
            x["strategy"] = "Equity swing RSI2 pullback"
            x["conditions"] = {
                "Existing candidate mask": True,
                "No pending or open symbol": True,
                "ATR present and positive": True,
                "Order sanity": True,
                "Strong RSI2 alert classification": bool(x["rsi2"] < STRONG_RSI),
            }
            out.append(x)
    return sorted(out, key=lambda x: x["rsi2"])


def exit_after(entry_date: str, n: int) -> str:
    d = entry_date
    for _ in range(n):
        d = next_trading_day(d)
    return d


def option_idea(api, sigs: list[dict], fill: str) -> None:
    """Add the ATM call of an F&O stock to each new signal (paper test, alerts only). Never stops the swing scan."""
    try:
        m = api.master("NSE")
        ce = m[(m["instrument_type"] == "CE") & (m["segment"] == "NSE_FO") & (m["underlying_type"] == "EQUITY")]
        d0 = datetime.strptime(fill, "%Y-%m-%d").date()
        for x in sigs:
            o = ce[ce["underlying_symbol"] == x["sym"]]
            o = o.loc[np.array([np.busday_count(d0, e) >= OPT_MIN_LEFT for e in o["expiry_date"]], dtype=bool)]
            if o.empty:
                continue
            o = o[o["expiry_date"] == o["expiry_date"].min()]
            r = o.iloc[int((o["strike_price"].astype(float) - x["limit"]).abs().values.argmin())]
            x["opt"] = {"symbol": str(r["trading_symbol"]), "strike": float(r["strike_price"]), "lot": int(r["lot_size"]),
                        "expiry": f"{r['expiry_date']:%Y-%m-%d}", "exit_by": exit_after(fill, OPT_DAYS),
                        "key": str(r["instrument_key"])}
        keys = [x["opt"]["key"] for x in sigs if x.get("opt")]
        q = api.quotes(keys) if keys else {}
        for x in sigs:
            o = x.get("opt")
            if o and (q.get(o["key"]) or {}).get("last_price"):
                o.update(opt_levels(x, o, float(q[o["key"]]["last_price"]), d0))
    except Exception as e:      # the option line is extra: a failure must not stop the stock alerts
        print("Option idea skipped:", safe_error(e))


def _call(S: float, K: float, T: float, v: float) -> float:
    """Black-Scholes call price (rate 0)."""
    if T <= 0 or v <= 0:
        return max(S - K, 0.0)
    d1 = (math.log(S / K) + v * v * T / 2) / (v * math.sqrt(T))
    nd = lambda z: 0.5 * (1 + math.erf(z / math.sqrt(2)))   # noqa: E731
    return S * nd(d1) - K * nd(d1 - v * math.sqrt(T))


def opt_levels(x: dict, o: dict, prem: float, d0) -> dict:
    """Estimated call premium when the stock is at its buy limit, SL and target (IV taken from today's premium)."""
    T = max(np.busday_count(d0, datetime.strptime(o["expiry"], "%Y-%m-%d").date()), 1) / 252
    S, K = x["close"], o["strike"]
    lo, hi = 0.01, 3.0
    for _ in range(60):                       # implied volatility by bisection
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _call(S, K, T, mid) < prem else (lo, mid)
    v, T1 = (lo + hi) / 2, max(T - 1 / 252, 1 / 252)
    at = {k: round(max(_call(x[k], K, T1, v), 0.05), 2) for k in ("limit", "sl", "tp")}
    return {"ltp": round(prem, 2), "iv": round(v * 100, 1), "entry": at["limit"], "sl": at["sl"], "tp": at["tp"]}


def opt_line(s: dict) -> str:
    o = s.get("opt")
    if not o:
        return ""
    head = (f"\n📈 <b>Option</b>\n"
            f"<b>{html.escape(o['symbol'])}</b> · lot {o['lot']}")
    if not o.get("entry"):
        return head + f"\n<i>Exit when the stock hits SL/TP, or {fdate(o['exit_by'])} close</i>"
    e, sl, tp, lot = o["entry"], o["sl"], o["tp"], o["lot"]
    w = max(len(rs(e)), len(rs(sl)), len(rs(tp)))
    box = (f"Entry ≈    {rs(e):<{w}}  (stock at {rs(s['limit'])})\n"
           f"SL ≈       {rs(sl):<{w}}  {(sl / e - 1) * 100:+.0f}%  {inr((sl - e) * lot)}\n"
           f"Target ≈   {rs(tp):<{w}}  {(tp / e - 1) * 100:+.0f}%  {inr((tp - e) * lot)}\n"
           f"Capital    ₹{e * lot:,.0f}\n"
           f"Exit by    {fdate(o['exit_by'])} close")
    return head + f" · now {rs(o['ltp'])} · IV {o['iv']:.0f}%\n<pre>{box}</pre>"


def card(i: int, s: dict) -> str:
    pct, up = ((s["limit"] - s["sl"]) / s["limit"] * 100, (s["tp"] - s["limit"]) / s["limit"] * 100)
    q = qty(s["limit"])
    w = max(len(rs(s["limit"])), len(rs(s["sl"])), len(rs(s["tp"])))
    box = (f"Buy limit  {rs(s['limit']):<{w}}  (close {rs(s['close'])} -2%)\n"
           f"SL         {rs(s['sl']):<{w}}  -{pct:.1f}%  {inr((s['sl'] - s['limit']) * q)}\n"
           f"Target     {rs(s['tp']):<{w}}  +{up:.1f}%  {inr((s['tp'] - s['limit']) * q)}\n"
           f"Qty        {q} · ₹{s['limit'] * q:,.0f}\n"
           f"Valid      {fdate(s['valid'])} only\n"
           f"Last day   {fdate(exit_by(s['valid']))} close")
    tag = "⬆️ Strong" if s["rsi2"] < STRONG_RSI else "↗️ Weak"   # RSI2 < 2: +3.3%/trade, win 67%; 2-3: weaker
    return (f"<b>{i}. {html.escape(s['sym'])}</b> · 🌱 swing (shares) · {tag}\n"
            f"<i>RSI2 {s['rsi2']:.1f} · 6-month {s['r6m']:+.0f}% · ATR {s['atr_pct']:.1f}%" + (" · mid-liquidity" if s.get("wide") else "") + f"</i>\n<pre>{box}</pre>" + opt_line(s))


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
    option_idea(api, new, nxt)
    for x in new:
        event(st, latest, x["sym"], "SIGNAL", x["limit"], f"SL {x['sl']:.2f} · TP {x['tp']:.2f} · buy on {nxt}")
    st["pending"] += new
    st["updated"] = f"{now:%Y-%m-%d %H:%M}"
    st["next_due"] = f"{nxt} 17:30"
    st["rules"] = {"rsi2_below": RSI_MAX, "sl_atr": SL_ATR, "tp_atr": TP_ATR, "max_days": HOLD, "limit_pct": round((1 - LIMIT) * 100),
                   "qty": QTY}
    evs = st["log"][n0:]
    record_run(st, now, "OK", session=latest, stocks=len(frames), signals=len(new),
               filled=sum(e["event"] == "BOUGHT" for e in evs),
               exits=sum(e["event"] in ("SL", "TARGET", "TIME") for e in evs),
               open=len(st["open"]), pending=len(st["pending"]))
    append_csv(EVENTS_CSV, EVENT_FIELDS, evs)
    save_state(st)
    parts = (["\n".join(upd)] if upd else []) + [card(i + 1, x) for i, x in enumerate(new)]
    if st["open"]:
        rows, tot = [], 0.0
        for t in st["open"]:
            q, r = t.get("qty") or qty(t["entry"]), net(t["entry"], t.get("last", t["entry"]))
            tot += r * t["entry"] * q
            rows.append(f"{t['sym']} <b>{r * 100:+.1f}%</b> ({inr(r * t['entry'] * q)}) · "
                        f"day {t['days']}/{HOLD} · exit {fdate(t.get('exit_by') or exit_by(t['entry_date']))}")
        parts.append(f"📊 <b>Open trades {len(rows)} · {inr(tot)}</b>\n" + "\n".join(rows))
    closed = [c for c in st.get("closed", []) if c.get("entry") and c.get("exit")]
    if closed:
        rets = [net(c["entry"], c["exit"]) * 100 for c in closed]
        parts.append(f"📈 <b>Swing record</b> · {len(rets)} closed · win {sum(x > 0 for x in rets) * 100 // len(rets)}% · "
                     f"avg {sum(rets) / len(rets):+.1f}% per trade")
    head = (f"🌱 <b>SWING PLAN · {datetime.strptime(nxt, '%Y-%m-%d'):%a %d %b}</b>\n━━━━━━━━━━━━━━━━\n<i>"
            + (f"{len(new)} new buy{'s' * (len(new) > 1)} · limit orders valid {fdate(nxt)} only · qty {QTY}"
               if new else "no new buy today") + "</i>")
    for m in chunks(parts, head):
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
