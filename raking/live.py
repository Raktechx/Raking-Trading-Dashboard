"""Live scanner: today's candles -> combined-strategy signals -> fixed store + Excel + Telegram."""
from __future__ import annotations

import sys
from datetime import datetime

import pandas as pd

from . import config, data, demo, hold2, holidays, notify, quality, store, tier, tiertrack
from .config import STRATEGY as S
from .strategy import fmt_strike, opt_levels, public, r05, simulate, simulate_option
from .strategy import _asof, _t, daily_atr, day_trades, evaluate, nifty_or_side, orb_levels, stock_context
from .upstox import Upstox, UpstoxError, chain_delta, skey


def _warn(where: str, e: Exception) -> None:
    """Log a non-fatal problem to the run log instead of hiding it (the scan keeps going)."""
    print(f"  WARN {where}: {type(e).__name__}: {e}", file=sys.stderr)


def daily_loss_hit(saved: dict, tday: str) -> bool:
    """True once today's closed alerted trades have lost the daily limit (config: daily_loss_limit_r, 0 = off)."""
    lim = float(S.get("daily_loss_limit_r") or 0)
    if lim <= 0:
        return False
    r = sum(float(s["r"]) for s in store.today_signals(saved, tday)
            if s.get("result") in ("TP", "SL", "TIME") and s.get("r") is not None)
    return r <= -lim


def max_open_hit(saved: dict, tday: str) -> bool:
    """True when the number of open alerted trades has reached config max_open_trades (0 = off)."""
    mx = int(S.get("max_open_trades") or 0)
    return mx > 0 and sum(s.get("result") == "OPEN" for s in store.today_signals(saved, tday)) >= mx


def context_block(rec: dict) -> str | None:
    """Reason to block a stock signal on the 7 Dec 2026 context filters, or None. Missing data never blocks."""
    C = config.STOCKS
    pd_, v50, nor = rec.get("prev_day_pct"), rec.get("vs50_pct"), rec.get("nifty_or")
    if C.get("max_prev_day_pct") is not None and pd_ is not None and pd_ > C["max_prev_day_pct"]:
        return f"already ran {pd_:+.1f}% yesterday (max {C['max_prev_day_pct']}%)"
    if C.get("max_vs50_pct") is not None and v50 is not None and v50 > C["max_vs50_pct"]:
        return f"stretched {v50:+.1f}% past its 50-day average (max {C['max_vs50_pct']}%)"
    rv = rec.get("rv20")
    if C.get("max_rv20") is not None and rv is not None and rv > C["max_rv20"]:
        return f"too volatile for option buying: 20-day volatility {rv:.0%} (max {C['max_rv20']:.0%})"
    if C.get("block_nifty_or_against") and nor == -1:
        return "Nifty has broken its opening range against the trade"
    return None


def now_ist() -> datetime:
    """Return the current time in the configured exchange timezone."""
    return pd.Timestamp.now(tz=config.TZ).to_pydatetime()


def market_open(t: datetime | None = None) -> bool:
    """Return whether the supplied time is inside the current scanner session."""
    t = t or now_ist()
    if t.weekday() >= 5:
        return False
    return (9, 15) <= (t.hour, t.minute) <= (15, 30) and not holidays.closed("NSE", t)


def _checklist(ev: dict | None) -> dict | None:
    if not ev:
        return None
    row = ev["row"]
    out = {"time": row["bar_close"].strftime("%H:%M"), "price": float(row["close"]),
           "vwap": float(row["vwap"]), "ema20": float(row["ema_f"]), "ema50": float(row["ema_s"]),
           "vol_x": float(row["volume"] / row["vol_avg"]) if pd.notna(row["vol_avg"]) and row["vol_avg"] else None}
    for side in ("CE", "PE"):
        e = ev[side]
        out[side] = {"Trend (VWAP + EMA20/50)": e["trend"], "ATM long build-up": e["atm_buildup"],
                     ("Put" if side == "CE" else "Call") + " writing": e["writing"],
                     "Range " + ("high" if side == "CE" else "low") + " break" + (" / pullback" if S["pullback_live"] else ""):
                         e["breakout"] or (S["pullback_live"] and e.get("pullback", False)),
                     "Volume > 20-candle avg": e["volume"]}
        out[side + "_atm"] = e["oi"].get("atm")
    if S.get("htf_trend"):   # the trend tick already includes the 15-min trend when it is on
        for side in ("CE", "PE"):
            out[side] = {("Trend (VWAP + EMA20/50 + 15-min)" if k.startswith("Trend") else k): v
                         for k, v in out[side].items()}
    return out


def _add_range_gate(chk: dict | None, d, api, idx: str, today, demo_mode: bool) -> None:
    """Index checklist: is today's 9:15-9:30 range wide enough (min_or_width_atr x daily ATR)?"""
    mw = S.get("min_or_width_atr")
    if not chk or not mw or demo_mode:
        return
    try:
        orb = orb_levels(d.fut[d.fut["day"] == today])
        atr = daily_atr(data.daily_bars(api, config.INDICES[idx]["spot_key"], today))
        if not orb or not atr:
            return
        w = (orb[0] - orb[1]) / atr
        chk["or_width_atr"] = round(w, 2)
        for side in ("CE", "PE"):
            chk[side][f"Wide opening range ({w:.2f} of {mw}× ATR)"] = w >= mw
    except Exception as e:
        _warn("checklist range", e)


def _price_rules_timeline(d, day, side: str) -> tuple[str | None, float | None]:
    """First time today the 3 price rules (trend + range break + volume) all held, and the latest volume x avg."""
    dd = d.fut[d.fut["day"] == day]
    orb = orb_levels(dd) if not dd.empty else None
    if orb is None:
        return None, None
    first, es = None, _t(S["entry_start"])
    for pos in dd.index:
        bc = dd.loc[pos, "bar_close"]
        if bc.time() <= es:
            continue
        e = evaluate(d, pos, orb, full=False)[side]
        if e["trend"] and e["breakout"] and e["volume"]:
            first = bc.strftime("%H:%M")
            break
    row = dd.iloc[-1]
    vx = float(row["volume"] / row["vol_avg"]) if pd.notna(row["vol_avg"]) and row["vol_avg"] else None
    return first, (round(vx, 1) if vx is not None else None)


def _group(sig: dict) -> str:
    return "INDEX" if sig.get("index") in config.INDICES else "STOCK"


def _rr(sig: dict) -> float:
    """Target R of a signal: stocks use their own settings (config.STOCKS["strategy"])."""
    if _group(sig) == "STOCK":
        return float((config.STOCKS.get("strategy") or {}).get("reward_risk", S["reward_risk"]))
    return float(S["reward_risk"])


def _fresh(sig: dict) -> bool:
    t = pd.Timestamp(f"{sig['day']} {sig['signal_time']}").tz_localize(config.TZ)
    return (pd.Timestamp.now(tz=config.TZ) - t) <= pd.Timedelta(minutes=S["fresh_minutes"])


def _store_new(trades: list, saved: dict, tday: str, group: str, max_total: int, api, demo_mode: bool,
               send_alerts: bool, days: dict | None = None, ctx: dict | None = None) -> None:
    ctx = ctx if ctx is not None else {}
    for t in trades:
        mine = [s for s in store.today_signals(saved, tday) if _group(s) == group]
        if t["id"] in saved or len(mine) >= max_total:
            continue
        if not demo_mode and not _fresh(t):
            continue   # never send an old signal (e.g. a stock that is only now being checked)
        if any(s["result"] == "OPEN" and s["index"] == t["index"] for s in mine):
            continue
        n_blocked = [s for s in store.today_signals(saved, tday, t["index"], include_blocked=True) if s.get("blocked")]
        if len([s for s in mine if s["index"] == t["index"]]) >= S["max_trades_per_index"]:
            continue
        rec = public(t)
        rec["group"] = group
        chain = None
        if not demo_mode:
            try:
                chain = api.option_chain(t["index"], pd.Timestamp(rec["expiry"]).date())
            except Exception as e:
                _warn('live', e)
                chain = None
        if chain and rec.get("opt_entry"):
            try:   # use the live delta for the option SL / target
                dl = chain_delta(chain, rec["strike"], rec["side"])
                if dl:
                    rec["opt_sl"], rec["opt_tp"] = opt_levels(rec["opt_entry"], min(max(dl, 0.2), 0.9),
                                                              rec["risk_pts"], _rr(rec))
                    rec["delta"] = round(dl, 2)
            except Exception as e:
                _warn('live', e)
        if not demo_mode:
            try:   # option instrument key, so exits can be checked every minute on the live premium
                rec["opt_key"] = api.listed_option_keys(
                    t["index"], pd.Timestamp(rec["expiry"]).date()).get((skey(rec["strike"]), rec["side"]))
            except Exception as e:
                _warn('live', e)
        try:   # quality score (pre-check below)
            if "vix" not in ctx:
                ctx["vix"] = None if demo_mode else quality.vix(api)
            d = (days or {}).get(t["index"])
            if d is not None:
                rec.update(quality.score({**t, "group": group}, d, chain, ctx["vix"], ctx.get("market")))
                rec.pop("_pos", None)
        except Exception as e:
            _warn('live', e)
        if group == "INDEX" and ctx.get("vix"):   # low-volatility flag (real-price test: VIX < 13 lost money, PF 0.8-0.9)
            rec["vix_at"] = round(float(ctx["vix"]), 1)
            rec["low_vix"] = bool(ctx["vix"] < config.STRATEGY["low_vix"])
        if group == "STOCK":   # tier (Strong / Average / Weak) and the in-the-money option to buy
            try:
                rec["dte"] = tier.dte(tday, rec.get("expiry"))
                rec["sl_pct"] = round(float(rec["risk_pts"]) / float(rec["entry"]) * 100, 2)
                rec["tier"] = tier.classify(rec["sl_pct"], rec["dte"])
                itm = tier.itm_strike(chain, rec["strike"], rec["side"])
                if itm:
                    rec["itm_strike"], rec["itm_premium"] = itm
                    rec["itm_option"] = f"{rec['index']} {fmt_strike(itm[0])} {rec['side']}"
                    if not demo_mode:
                        rec["itm_key"] = api.listed_option_keys(
                            t["index"], pd.Timestamp(rec["expiry"]).date()).get((skey(itm[0]), rec["side"]))
            except Exception as e:
                _warn("tier", e)
        rec["rules_version"] = config.RULES_VERSION
        rec["created_at"] = now_ist().strftime("%Y-%m-%d %H:%M:%S")
        if group == "STOCK":   # late-move check: the stock already made its move before the breakout
            try:
                d = (days or {}).get(t["index"])
                dd = d.fut[d.fut["day"] == pd.Timestamp(tday).date()]
                rng = (float(rec["orb_high"]) - float(rec["orb_low"])) / float(rec["orb_low"]) * 100
                mv = abs(float(rec["entry"]) / float(dd["open"].iloc[0]) - 1) * 100
                rec["range_pct"], rec["day_move_pct"] = round(rng, 2), round(mv, 2)
                rec["late_move"] = bool(rng > config.STOCKS.get("max_range_pct", 2.5)
                                        or mv > config.STOCKS.get("max_day_move_pct", 3.0))
            except Exception as e:
                _warn('live', e)
        if group == "STOCK":   # relative strength: stock move from the open minus Nifty move, in the trade direction
            try:
                d = (days or {}).get(t["index"])
                so = float(d.fut[d.fut["day"] == pd.Timestamp(tday).date()]["open"].iloc[0])
                nd = ctx["nifty_dd"]
                nrow = nd[nd["bar_close"].dt.strftime("%H:%M") <= rec["signal_time"]]
                nm = float(nrow["close"].iloc[-1]) / float(nd["open"].iloc[0]) - 1
                rec["rel_strength"] = round((float(rec["entry"]) / so - 1 - nm) * 100 * (1 if rec["side"] == "CE" else -1), 2)
            except Exception as e:
                _warn('live', e)
                rec["rel_strength"] = None
        if group == "STOCK":   # 7 Dec 2026 context: yesterday's move, 50-day average, Nifty vs its opening range
            try:
                closes = [] if demo_mode else data.daily_closes(api, api.spec(t["index"])["spot_key"], pd.Timestamp(tday).date())
                rec.update(stock_context(closes, rec["side"]))
            except Exception as e:
                _warn("daily context", e)
                rec.update(stock_context([], rec["side"]))
            rec["nifty_or"] = nifty_or_side(ctx.get("nifty_dd"), rec["signal_time"], rec["side"])
        if group == "INDEX":   # 7 Dec 2026: opening-range width vs the daily ATR (idxfeat_research)
            try:
                atr = None if demo_mode else daily_atr(data.daily_bars(api, config.INDICES[t["index"]]["spot_key"],
                                                                     pd.Timestamp(tday).date()))
                rec["or_width_atr"] = (round((float(rec["orb_high"]) - float(rec["orb_low"])) / atr, 2)
                                       if atr else None)
            except Exception as e:
                _warn("index daily ATR", e)
                rec["or_width_atr"] = None
        why = None
        mw = S.get("min_or_width_atr")
        if group == "INDEX" and mw and rec.get("or_width_atr") is not None and rec["or_width_atr"] < mw:
            why = f"narrow opening range: {rec['or_width_atr']:.2f} x daily ATR (need {mw}+)"
        if group == "STOCK":
            nb = (ctx.get("market") or {}).get("NIFTY")
            rec["nifty_trend"] = "with" if nb == (1 if rec["side"] == "CE" else -1) else "against"   # tracked even with the filter off
            if config.STOCKS.get("need_nifty_trend", True) and nb != (1 if rec["side"] == "CE" else -1):
                why = "against Nifty trend (" + {1: "Nifty up", -1: "Nifty down"}.get(nb, "Nifty mixed") + ")"
            elif rec["side"] not in config.STOCKS.get("sides", ("CE", "PE")):
                why = f"stock {rec['side']} off in settings"
            elif config.STOCKS.get("min_rel_strength") is not None and (
                    rec.get("rel_strength") is None or rec["rel_strength"] < config.STOCKS["min_rel_strength"]):
                why = (f"weak vs Nifty: {rec.get('rel_strength')}% stronger than Nifty "
                       f"(need {config.STOCKS['min_rel_strength']}%+)")
            elif why_ctx := context_block(rec):
                why = why_ctx
            elif rec["signal_time"] > config.STOCKS.get("last_entry", "13:30"):
                why = f"after {config.STOCKS.get('last_entry', '13:30')} (afternoon stock entries)"
        if not why:   # chasing check: a wide SL means the entry came after the move already happened
            try:
                rp = float(rec["risk_pts"]) / float(rec["entry"]) * 100
                mx = config.STOCKS.get("max_risk_pct", 0.6) if group == "STOCK" else config.STOCKS.get("index_max_risk_pct", 0.8)
                if rp > mx:
                    why = f"chasing: SL {rp:.2f}% away (max {mx}%)"
                elif group == "STOCK" and rp < config.STOCKS.get("min_risk_pct", 0):
                    why = f"SL too tight: {rp:.2f}% away (min {config.STOCKS.get('min_risk_pct')}%)"
                elif group == "STOCK" and (rec.get("score") or 0) < config.STOCKS.get("min_score", 0):
                    why = f"not top grade: {rec.get('score')}/100 (stocks need {config.STOCKS.get('min_score')})"
            except (TypeError, ValueError, KeyError, ZeroDivisionError):
                pass
        if not why and not demo_mode and daily_loss_hit(saved, tday):
            why = f"daily loss limit hit ({S['daily_loss_limit_r']:g}R) - no new entries today"
        elif not why and not demo_mode and max_open_hit(saved, tday):
            why = f"{S['max_open_trades']} trades already open (max open trades)"
        late = bool(rec.get("late_move"))
        if why or late or not quality.passes(rec, S["min_quality"]):
            if len(n_blocked) >= S["max_blocked_per_index"]:
                continue
            rec["blocked"] = True   # quality pre-check failed: logged, result tracked, never alerted
            rec["block_reason"] = (why if why else f"late move: opening range {rec.get('range_pct')}%, day move "
                                   f"{rec.get('day_move_pct')}% (measuring)" if late else
                                   "quality could not be checked" if rec.get("score") is None else
                                   f"grade {rec.get('grade')} ({rec.get('score')}/100): "
                                   + ("; ".join((rec.get("score_notes") or {}).get("minus") or []) or "overall quality too low"))
        for k in ("result", "exit", "exit_time", "r", "points", "opt_exit", "opt_points", "alt_result", "alt_r"):
            rec[k] = None   # filled by the result check, never from look-ahead
        rec["result"] = "OPEN"
        if store.add_if_new(saved, rec) and send_alerts and not rec.get("blocked"):
            _deliver(saved, rec, "signal")


RETRY_MAX = 3   # retries after the first send; only today's alerts are eligible
RETRY_COOLDOWN_SECONDS = 60   # throttle repeated delivery attempts, never initial signals
_KEYS = {"signal": ("sent_tg", "tg_state", "sig_tries"), "result": ("result_sent", "result_state", "res_tries")}


def _confirmed(s: dict, kind: str) -> bool:
    sent, state, _ = _KEYS[kind]
    return s.get(sent) is True or s.get(state) == "sent"


def _eligible(s: dict, kind: str) -> bool:
    return not s.get("blocked") and (s.get("result") == "OPEN" if kind == "signal"
                                     else s.get("result") not in (None, "OPEN"))


def _retry_scope(s: dict) -> tuple | None:
    # Do not infer strategy identity from rules version, tier, or symbol.
    sym, strategy = s.get("index"), s.get("strategy_id")
    if not isinstance(sym, str) or not sym.strip():
        return None
    return (str(s.get("day")), sym, strategy if isinstance(strategy, str) and strategy.strip() else None)


def _retry_wait(saved: dict, s: dict, kind: str, now: datetime) -> bool:
    """Throttle retry traffic by symbol/explicit strategy and alert kind; unknown identity stays unknown."""
    scope = _retry_scope(s)
    for other in saved.values():
        if not isinstance(other, dict):
            continue
        if other is not s and (scope is None or _retry_scope(other) != scope):
            continue
        # A distinct signal's first alert is never throttled by another alert's retry;
        # only repeat attempts consult the durable timestamps.
        stamp = other.get(f"{kind}_attempt_at")
        if not stamp:
            continue
        try:
            previous = datetime.fromisoformat(stamp)
            if previous.tzinfo is not None and (now - previous).total_seconds() < RETRY_COOLDOWN_SECONDS:
                return True
        except (TypeError, ValueError, OverflowError):
            continue   # malformed legacy timestamps do not invent a cooldown
    return False


def _needs_retry(s: dict, kind: str) -> bool:
    sent, state, tries = _KEYS[kind]
    try:
        count = int(s.get(tries) or 0)
    except (TypeError, ValueError, OverflowError):
        return False   # unknown budget cannot justify resending
    if count < 0 or count >= RETRY_MAX or _confirmed(s, kind):
        return False
    return s.get(sent) is False or s.get(state) in ("pending", "failed", "unconfirmed")


def _delivery_save(saved: dict) -> bool:
    try:
        store.save(saved)
        return True
    except Exception:
        # Never log exception contents (transport/storage configuration can contain secrets).
        print("  WARN alert state persistence failed", file=sys.stderr)
        return False


def _deliver(saved: dict, s: dict, kind: str, repeat: bool = False, *, retry: bool = False) -> bool:
    """Persist attempt before transport and terminal outcome immediately afterward.

    The store's serialized scan transaction owns the stable signal identity. Confirmed
    sends never repeat; an ambiguous crash can only be retried as an explicit Repeat
    because Telegram does not provide a caller-supplied idempotency key.
    """
    sent, state, tries = _KEYS[kind]
    record_id = s.get("id")
    if isinstance(record_id, str) and record_id in saved and saved[record_id] is not s:
        return False   # stale record copy cannot create a second delivery
    if not _eligible(s, kind) or _confirmed(s, kind):
        return False
    if kind == "signal" and not notify.wants_signal_alert(s):
        s[sent] = None   # intentional Weak entry suppression, not transport failure
        s[state] = "skipped"
        _delivery_save(saved)
        return False
    now = now_ist()
    if retry:
        if not _needs_retry(s, kind):
            return False
        if _retry_wait(saved, s, kind, now):
            field = f"{kind}_retry_deferred"
            if s.get(field) != "delivery cooldown":
                s[field] = "delivery cooldown"
                _delivery_save(saved)
            return False
        s[tries] = int(s.get(tries) or 0) + 1
    elif s.get(state) in ("pending", "failed", "unconfirmed") or s.get(sent) is False:
        return False   # repeated call must use the bounded retry path
    repeat = repeat or s.get(state) in ("pending", "unconfirmed")
    s.pop(f"{kind}_retry_deferred", None)
    s[f"{kind}_attempt_at"] = now.isoformat()
    s[state] = "pending"
    if not _delivery_save(saved):
        s[state], s[sent] = "failed", False  # transport was never invoked
        return False
    notify.OUTCOME["last"] = "unknown"   # never reuse previous delivery's outcome
    try:
        with notify.repeating(repeat):
            ok = bool(notify.signal_alert(s) if kind == "signal" else notify.result_alert(s))
    except Exception:
        ok = False
        print("  WARN alert formatting or transport failed", file=sys.stderr)
    out = notify.OUTCOME.get("last")
    s[sent] = ok
    s[state] = "sent" if ok else ("failed" if out in ("rejected", "skipped") else "unconfirmed")
    _delivery_save(saved)   # do not wait for the rest of the scan to finish
    return ok


def retry_unsent(saved: dict, send_alerts: bool = True, today: str | None = None) -> int:
    """Retry today's eligible alerts independently, without delaying new paper signals."""
    if not send_alerts:
        return 0
    today = today or str(now_ist().date())
    n = 0
    candidates = [s for s in saved.values() if isinstance(s, dict) and not s.get("blocked")
                  and str(s.get("day")) == today]
    for kind in ("signal", "result"):
        def last_attempt(s: dict) -> float:
            try:
                stamp = datetime.fromisoformat(s.get(f"{kind}_attempt_at"))
                return stamp.timestamp() if stamp.tzinfo is not None else float("-inf")
            except (TypeError, ValueError, OverflowError, OSError):
                return float("-inf")
        # Oldest attempt first within each delivery kind: repeated failures on one
        # record cannot exhaust all available retry windows ahead of its peers.
        for s in sorted(candidates, key=last_attempt):
            try:
                if _eligible(s, kind) and _needs_retry(s, kind):
                    n += _deliver(saved, s, kind, retry=True)
            except Exception:
                print("  WARN alert retry failed", file=sys.stderr)
    return n


def _load(api, idx, today, demo_mode, status, days, *, session_windows=None, calendar_checked=False):
    if not demo_mode:
        now = now_ist()
        if calendar_checked:
            known_closed = session_windows is not None and not any(a <= now <= b for a, b in session_windows)
        else:
            known_closed = idx == "SENSEX" and bool(holidays.closed("BSE", now))
        if known_closed:
            status[idx] = holidays.EXCHANGE_CLOSED_STATUS
            return
    try:
        if demo_mode:
            d = demo.live_day(idx, today)
        elif session_windows is not None:
            d = data.live_day(api, idx, today, session_windows=session_windows)
        else:
            d = data.live_day(api, idx, today)
        if d is None:
            status[idx] = ("OK (waiting for first candle)" if now_ist().strftime("%H:%M") < "09:35" else "No candles after 9:35 - Upstox data delayed (or exchange holiday)")
            return
        days[idx] = d
        status[idx] = "OK"
    except UpstoxError as e:
        status[idx] = str(e)
    except Exception as e:  # keep the others running
        status[idx] = f"Error: {e}"


def _scan_state_path(args, kwargs):
    demo_mode = kwargs.get("demo_mode", args[2] if len(args) > 2 else False)
    return store.DEMO_STORE if demo_mode else store.STORE


@store.serialized(_scan_state_path)
def scan(api: Upstox | None = None, send_alerts: bool = True, demo_mode: bool = False) -> dict:
    """Run the existing scanner cycle and return its resulting state summary."""
    api = api or (None if demo_mode else Upstox())
    spath, xpath = (store.DEMO_STORE, store.DEMO_XLSX) if demo_mode else (None, None)
    if demo_mode:
        send_alerts = False
    saved = store.load(spath)
    retry_unsent(saved, send_alerts)
    today = now_ist().date()
    tday = str(today)
    status, days = {}, {}

    # Resolve exchange windows once per cycle; unknown retains existing regular-session behavior.
    sessions = {} if demo_mode else holidays.calendar_sessions_map(("NSE", "BSE"), now_ist())
    # ---------------- index options
    for idx in config.INDICES:
        _load(api, idx, today, demo_mode, status, days,
              session_windows=sessions.get("BSE" if idx == "SENSEX" else "NSE"),
              calendar_checked=not demo_mode)
    charts = {k: d.fut[d.fut["day"] == today].copy() for k, d in days.items()}
    checks = {}
    ctx = {"market": {k: quality.bias(d) for k, d in days.items()}}
    if "NIFTY" in days:   # today's Nifty bars: stock strength vs Nifty at the signal
        ctx["nifty_dd"] = days["NIFTY"].fut[days["NIFTY"].fut["day"] == today]
    if days:
        trades, evs = day_trades(today, days, S["max_trades_per_day"], pullback=S["pullback_live"])
        checks = {k: _checklist(v) for k, v in evs.items()}
        for k in checks:
            _add_range_gate(checks[k], days[k], api, k, today, demo_mode)
        _store_new(trades, saved, tday, "INDEX", S["max_trades_per_day"], api, demo_mode, send_alerts,
                   days, ctx)

    # ---------------- stock options (two-step, all F&O stocks)
    stock_days, cands, top = {}, [], []
    open_stocks = [s["index"] for s in store.today_signals(saved, tday, include_blocked=True)
                   if _group(s) == "STOCK" and s.get("result") == "OPEN"]
    open_stocks += [s["index"] for s in tiertrack.open_carry(saved, tday)]
    open_stocks += [s["index"] for s in hold2.open_carry(saved, tday)]   # 2-day hold shadow test
    if config.STOCKS["enabled"] and not demo_mode:
        try:
            now = now_ist()
            late = (now - pd.Timedelta(minutes=10)).strftime("%H:%M") > config.STOCKS.get("last_entry", "15:00")
            if (now.hour, now.minute) >= (9, 35) and not late:  # after the entry window: only open trades are loaded
                orb = data.stock_orbs(api, today)
                top = data.stock_candidates(api, orb, config.STOCKS["max_candidates_per_scan"])
                wl = set(config.STOCKS.get("whitelist") or [])
                if wl:  # backtest 2024-26: only the 50 most liquid stocks held up
                    top = [r for r in top if r["symbol"] in wl]
                cands = [r["symbol"] for r in top]
            t0, budget = now_ist(), config.STOCKS.get("scan_budget_sec", 150)
            for sym in dict.fromkeys(open_stocks + cands):   # open trades first, then strongest first
                if sym not in open_stocks and (now_ist() - t0).total_seconds() > budget:
                    continue   # time budget used: weaker movers wait for the next scan, alerts stay on time
                _load(api, sym, today, demo_mode, status, stock_days,
                      session_windows=sessions.get("NSE"), calendar_checked=not demo_mode)
            done = [c for c in cands if c in stock_days]
            status["STOCKS"] = (f"OK ({len(cands)} stocks past their range, {len(done)} fully checked: "
                                f"{', '.join(done) or '-'})")
        except UpstoxError as e:
            status["STOCKS"] = str(e)
        except Exception as e:
            status["STOCKS"] = f"Error: {e}"
        for sym in list(status):   # a failing single stock is not an error worth an alert
            if sym not in config.INDICES and sym != "STOCKS":
                status.pop(sym)
        if stock_days:
            st_trades, st_evs = day_trades(today, stock_days, config.STOCKS["max_trades_per_day"], full_check=False,
                                           pullback=S["pullback_live"])
            for r in top:   # how many of the price rules each listed stock meets right now
                e = (st_evs.get(r["symbol"]) or {}).get(r["side"])
                if e:
                    r["rules"] = int(bool(e["trend"])) + int(bool(e["breakout"])) + int(bool(e["volume"]))
                if r["symbol"] in stock_days:
                    try:
                        r["rules3_at"], r["vol_x"] = _price_rules_timeline(stock_days[r["symbol"]], today, r["side"])
                    except Exception as e:
                        _warn('live', e)
            _store_new(st_trades, saved, tday, "STOCK", config.STOCKS["max_trades_per_day"], api, demo_mode,
                       send_alerts, stock_days, ctx)

    # ---------------- results of today's open signals, using the FIXED stored numbers
    every = {**days, **stock_days}
    for s in store.today_signals(saved, tday, include_blocked=True):
        if s.get("alt_result") in (None, "OPEN") and s["index"] in every:
            try:
                s.update(simulate_option(s, every[s["index"]]))
            except Exception as e:   # the shadow test must never stop the real scan
                _warn('live', e)
        if s.get("result") == "OPEN" and s["index"] in every:
            res = simulate(s, every[s["index"]])
            if res["result"] != "OPEN":
                res.pop("_exit_ts", None)
                res["exit_by"] = "5-min candle"
                try:   # judge the result on the option premium we would really hold, not the underlying
                    risk = float(s["opt_entry"]) - float(s["opt_sl"])
                    if res.get("opt_exit") is not None and risk > 0:
                        pr = round((float(res["opt_exit"]) - float(s["opt_entry"])) / risk, 2)
                        res["r"] = max(min(pr, _rr(s)), -1.0) if res["result"] != "TIME" else pr
                        if res["result"] == "TP" and pr <= 0:
                            res["result"] = "SL" if pr <= -1 else "TIME"
                except (TypeError, ValueError, KeyError):
                    pass
                s.update(res)
                if send_alerts and not s.get("blocked"):
                    _deliver(saved, s, "result")
        if _group(s) == "STOCK":
            try:
                hold2.start(s)
            except Exception as e:
                _warn('hold2 start', e)
            try:
                tiertrack.start(s)
                if s.get("t_src") == "est" and s.get("itm_key") and api is not None and not demo_mode:
                    tiertrack.refine(s, api.intraday(s["itm_key"]))   # real option candle instead of the estimate
            except Exception as e:
                _warn('tier start', e)
    try:
        _hold2_carry(api, saved, tday, today, every)
    except Exception as e:   # the shadow test must never stop the real scan
        _warn('hold2 carry', e)
    try:
        _tier_carry(api, saved, tday, today, every)
    except Exception as e:
        _warn('tier carry', e)
    store.save(saved, spath)
    store.write_excel(saved, xpath)
    return {"signals": saved, "today": store.today_signals(saved, tday), "status": status,
            "charts": charts, "checks": checks, "time": now_ist(), "candidates": cands, "top_stocks": top}


def _hold2_carry(api, saved: dict, tday: str, today, every: dict) -> None:
    """2-day hold shadow test: walk today's candles for signals still open from earlier days."""
    for s in hold2.open_carry(saved, tday):
        if s.get("h2_last") != tday:
            s["h2_day"], s["h2_last"] = int(s.get("h2_day") or 0) + 1, tday
        try:
            expired = pd.Timestamp(s["expiry"]).date() < today
        except (KeyError, ValueError, TypeError):
            expired = False
        if expired:
            s.update(h2_result="EXPIRED", h2_exit_day=tday)
            continue
        d = every.get(s["index"])
        if d is None:
            continue
        f = d.fut[d.fut["day"] == today]
        bars = list(zip(f["bar_close"].dt.strftime("%H:%M"), f["open"], f["high"], f["low"], f["close"]))
        hit = hold2.walk(s, bars, final=s["h2_day"] >= hold2.HOLD_DAYS)
        if not hit:
            continue
        ts = f[f["bar_close"].dt.strftime("%H:%M") == hit["h2_exit_time"]]["ts"]
        px = _asof(d.opts.get((s["strike"], s["side"])), ts.iloc[0], "close") if len(ts) else None
        if px is None and s.get("opt_key") and api is not None:
            px = (api.quotes([s["opt_key"]]).get(s["opt_key"]) or {}).get("last_price")
        s.update(hit, h2_exit_day=tday, h2_opt_exit=r05(float(px)) if px else None)
        s["h2_pnl"] = hold2.pnl(s)


def _tier_carry(api, saved: dict, tday: str, today, every: dict) -> None:
    """Tiered method: signals still open from an earlier day, sold at 15:15 of the next trading day."""
    for s in tiertrack.open_carry(saved, tday):
        if s.get("t_last") != tday:
            s["t_day"], s["t_last"] = int(s.get("t_day") or 0) + 1, tday
        try:
            expired = pd.Timestamp(s["expiry"]).date() < today
        except (KeyError, ValueError, TypeError):
            expired = False
        if expired:
            s.update(t_result="EXPIRED", t_exit_day=tday)
            continue
        d = every.get(s["index"])
        if d is None:
            continue
        f = d.fut[d.fut["day"] == today]
        bars = list(zip(f["bar_close"].dt.strftime("%H:%M"), f["open"], f["high"], f["low"], f["close"]))
        hit = tiertrack.walk(s, bars, final=s["t_day"] >= tiertrack.HOLD_DAYS)
        if not hit:
            continue
        px = None
        key = s.get("itm_key")
        if key and api is not None and hit["t_result"] == "TIME":
            px = (api.quotes([key]).get(key) or {}).get("last_price")
        tiertrack.apply_hit(s, hit, tday, px)


def check_exit(s: dict, ltp: float | None, hhmm: str) -> dict | None:
    """Live-premium exit: premium at/above the option target -> TP, at/below the option SL -> SL."""
    if ltp is None or s.get("result") != "OPEN" or not s.get("opt_entry"):
        return None
    if s.get("opt_tp") and ltp >= s["opt_tp"]:
        res, r = "TP", float((config.STOCKS.get("strategy") or {}).get("reward_risk", S["reward_risk"])
                             if _group(s) == "STOCK" else S["reward_risk"])
    elif s.get("opt_sl") and ltp <= s["opt_sl"]:
        res, r = "SL", -1.0
    else:
        return None
    return {"result": res, "exit": None, "exit_time": hhmm, "r": r,
            "points": round(r * s["risk_pts"], 2) if s.get("risk_pts") else None,
            "opt_exit": r05(ltp), "opt_points": round(ltp - s["opt_entry"], 2), "exit_by": "live premium"}


@store.serialized(timeout=0.25, on_timeout=list)
def fast_exits(api: Upstox | None = None, send_alerts: bool = True) -> list[dict]:
    """Every-minute check between the 5-minute scans: has an open trade hit its option target / SL?"""
    now = now_ist()
    if not market_open(now) or (now.hour, now.minute) >= tuple(map(int, S["exit_time"].split(":"))):
        return []   # the 15:15 time exit stays with the 5-minute scan
    saved = store.load()
    tday = str(now.date())
    open_ = [s for s in store.today_signals(saved, tday, include_blocked=True)
             if s.get("result") == "OPEN" and s.get("opt_entry") and (s.get("opt_sl") or s.get("opt_tp"))]
    if any(s.get("index") == "SENSEX" for s in open_) and holidays.closed("BSE", now):
        # Do not interpret stale holiday quotations as an intraday exit.
        open_ = [s for s in open_ if s.get("index") != "SENSEX"]
    if not open_:
        return []
    api = api or Upstox()
    for s in open_:
        if not s.get("opt_key"):
            try:
                s["opt_key"] = api.listed_option_keys(
                    s["index"], pd.Timestamp(s["expiry"]).date()).get((skey(s["strike"]), s["side"]))
            except Exception as e:
                _warn('live', e)
    keys = [s["opt_key"] for s in open_ if s.get("opt_key")]
    q = api.quotes(keys) if keys else {}
    hhmm = now.strftime("%H:%M")
    closed = []
    for s in open_:
        ltp = (q.get(s.get("opt_key")) or {}).get("last_price")
        if ltp:                      # live premium for the dashboard's running-trades table
            s["ltp"], s["ltp_time"] = float(ltp), hhmm
        res = check_exit(s, float(ltp) if ltp else None, hhmm)
        if res:
            s.update(res)
            closed.append(s)
            if send_alerts and not s.get("blocked"):
                _deliver(saved, s, "result")
    store.save(saved)
    if closed:
        store.write_excel(saved)
    return closed
