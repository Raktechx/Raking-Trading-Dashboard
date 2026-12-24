"""Raking the Trader - combined index and stock options strategy.

Instruments: Nifty 50, Bank Nifty and Sensex index options, plus eligible stock options - 5 minute candles.
Price, VWAP, EMA and volume come from the near-month FUTURE (the index has no volume);
ATM strike comes from the spot index; OI checks use the option contracts.

BUY CE - all together on a closed 5-min candle:
 1. Trend : close > VWAP and EMA20 > EMA50; indexes also require the 15-min EMA20/50 trend
 2. OI    : ATM CALL long build-up (premium up + OI up vs 3 candles ago)
            and PUT writing at ATM + 2 strikes below (their OI up, premium down)
 3. Entry : after 9:30, close breaks the 9:15-9:30 high with volume > average of previous 20 candles
 4. SL    : previous candle low
 5. Target: index entry + 4 x risk; stock target uses its own 3R setting
 6. Limit : index entries through 10:00, with a 15:15 exit
BUY PE - mirror image (VWAP below, EMA20 < EMA50, ATM PUT long build-up + CALL writing at ATM + 2
strikes above, range low breaks with volume, SL previous candle high).
"""
from __future__ import annotations

import math

from dataclasses import dataclass, field
from datetime import date, time, timedelta
from typing import Iterable

import numpy as np
import pandas as pd

from .config import INDICES, STOCKS, STRATEGY as S


def _t(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def r05(x: float) -> float:
    """Round a price to the nearest 0.05 tick."""
    tick = S["price_tick"]
    return round(round(float(x) / tick) * tick, 2)


def bar() -> timedelta:
    """Return the configured candle duration."""
    return timedelta(minutes=S["candle_minutes"])


# ------------------------------------------------------------------ inputs
def prepare_fut(df: pd.DataFrame) -> pd.DataFrame:
    """Future candles (continuous, a few earlier days included for EMA50 warm-up)."""
    d = df.copy().sort_values("ts").reset_index(drop=True)
    d["day"] = d["ts"].dt.date
    d["bar_close"] = d["ts"] + bar()
    tp = (d["high"] + d["low"] + d["close"]) / 3.0
    vol = d["volume"].clip(lower=0).astype(float)
    cum_v = vol.groupby(d["day"]).cumsum()
    d["vwap"] = ((tp * vol).groupby(d["day"]).cumsum() / cum_v.replace(0, np.nan)).fillna(tp)
    d["ema_f"] = d["close"].ewm(span=S["ema_fast"], adjust=False).mean()
    d["ema_s"] = d["close"].ewm(span=S["ema_slow"], adjust=False).mean()
    d["ema_hf"] = d["close"].ewm(span=S["htf_ema_multiplier"] * S["ema_fast"], adjust=False).mean()   # = 15-min EMA20
    d["ema_hs"] = d["close"].ewm(span=S["htf_ema_multiplier"] * S["ema_slow"], adjust=False).mean()   # = 15-min EMA50
    d["vol_avg"] = vol.shift(1).rolling(S["volume_avg_candles"], min_periods=S["volume_avg_candles"]).mean()
    pc = d["close"].shift(1)
    tr = np.maximum(d["high"] - d["low"], np.maximum((d["high"] - pc).abs(), (d["low"] - pc).abs()))
    d["atr"] = tr.ewm(alpha=1 / S["atr_period"], adjust=False).mean()
    return d


@dataclass
class IndexDay:
    """Everything the strategy needs for one index on one day."""
    idx: str
    step: int
    expiry: str                       # option expiry used that day
    fut: pd.DataFrame                 # prepare_fut() output (may include earlier days)
    spot: pd.DataFrame                # spot candles of the day (ts, close ...)
    opts: dict = field(default_factory=dict)   # (strike, "CE"/"PE") -> DataFrame(ts, close, oi)
    fut_symbol: str = ""
    lot_size: int | None = None
    skip_oi: bool = False             # price-only backtest (no option OI data available)
    strikes: list | None = None       # available strikes (stocks have uneven strike gaps)


def _asof(df: pd.DataFrame | None, ts, col: str):
    if df is None or df.empty:
        return None
    i = int(df["ts"].array.searchsorted(pd.Timestamp(ts), side="right")) - 1
    if i < 0:
        return None
    # Provider-validated option series may be sparse. A requested price/OI
    # cannot be carried forward from an earlier candle or inferred from a
    # zero-volume bar. Legacy/research fixtures without that marker retain
    # their existing behavior.
    if df.attrs.get("validated_option_exact") is True:
        if df["ts"].iat[i] != pd.Timestamp(ts) or df["volume"].iat[i] <= 0:
            return None
    return float(df[col].iat[i])


def atm_strike(d: IndexDay, ts: pd.Timestamp) -> int | float | None:
    """Select the nearest available strike using the as-of spot close."""
    px = _asof(d.spot, ts, "close")
    if px is None:
        return None
    if d.strikes:
        return min(d.strikes, key=lambda k: abs(k - px))
    return int(round(px / d.step) * d.step)


def neighbours(d: IndexDay, atm: int | float, side: str, n: int) -> list:
    """ATM plus the next n-1 strikes below (puts, for CE side) or above (calls, for PE side)."""
    if d.strikes:
        ks = sorted(d.strikes)
        i = ks.index(atm)
        return ks[max(0, i - n + 1): i + 1][::-1] if side == "CE" else ks[i: i + n]
    sign = -1 if side == "CE" else 1
    return [atm + sign * i * d.step for i in range(n)]


def fmt_strike(k: int | float) -> str:
    """Format the strike without unnecessary trailing decimal zeros."""
    return f"{k:g}"


def _change(df, ts, col):
    """(now, before, pct) comparing the candle at ts with the one N candles earlier."""
    prev_ts = ts - S["oi_lookback_candles"] * bar()
    now, before = _asof(df, ts, col), _asof(df, prev_ts, col)
    if now is None or before is None:
        return None, None, None
    pct = (now - before) / before * 100 if before else 0.0
    return now, before, pct


def oi_check(d: IndexDay, ts: pd.Timestamp, side: str) -> dict:
    """side CE -> ATM call long build-up + put writing (ATM and below).
       side PE -> ATM put long build-up + call writing (ATM and above)."""
    atm = atm_strike(d, ts)
    out = {"atm": atm, "atm_ok": False, "writing_ok": False, "atm_oi_pct": None, "atm_px_pct": None,
           "writing_oi_pct": None, "writing_strikes": []}
    if atm is None:
        return out
    leg = d.opts.get((atm, side))
    _, _, px_pct = _change(leg, ts, "close")
    _, _, oi_pct = _change(leg, ts, "oi")
    out["atm_px_pct"], out["atm_oi_pct"] = px_pct, oi_pct
    out["atm_ok"] = px_pct is not None and oi_pct is not None and px_pct > 0 and oi_pct >= S["atm_oi_min_pct"]

    w_type = "PE" if side == "CE" else "CE"
    strikes = neighbours(d, atm, side, S["writing_strikes"])
    out["writing_strikes"] = strikes
    if len(strikes) < S["writing_strikes"]:
        return out
    oi_now = oi_before = px_now = px_before = 0.0
    for k in strikes:
        f = d.opts.get((k, w_type))
        a, b, _ = _change(f, ts, "oi")
        c, e, _ = _change(f, ts, "close")
        if a is None or c is None:
            return out          # a strike is missing -> no confirmation (strict)
        oi_now, oi_before, px_now, px_before = oi_now + a, oi_before + b, px_now + c, px_before + e
    w_pct = (oi_now - oi_before) / oi_before * 100 if oi_before else 0.0
    out["writing_oi_pct"] = w_pct
    price_ok = (px_now < px_before) if S["writing_needs_price_fall"] else True
    out["writing_ok"] = w_pct >= S["writing_oi_min_pct"] and price_ok
    return out


def orb_levels(day_fut: pd.DataFrame) -> tuple[float, float] | None:
    """Return the opening-range high and low when sufficient bars exist."""
    first = day_fut["ts"].iloc[0]
    market_open = _t(S["market_open"])
    start = first.replace(hour=market_open.hour, minute=market_open.minute, second=0, microsecond=0)
    orb = day_fut[day_fut["bar_close"] <= start + timedelta(minutes=S["orb_minutes"])]
    if len(orb) < S["orb_minutes"] // S["candle_minutes"]:
        return None
    return float(orb["high"].max()), float(orb["low"].min())


def evaluate(d: IndexDay, pos: int, orb: tuple[float, float], full: bool = True) -> dict:
    """All conditions on candle `pos` of d.fut for both sides."""
    row = d.fut.loc[pos]
    oh, ol = orb
    c = float(row["close"])
    atr = float(row["atr"]) or float(row["high"] - row["low"]) or 1.0
    vol_ok = bool(pd.notna(row["vol_avg"]) and row["volume"] > row["vol_avg"])
    start = d.fut["ts"].searchsorted(row["ts"].normalize())
    day_closes = d.fut["close"].to_numpy()[start:pos + 1]
    w = S["breakout_window"]

    def recent_break(outside) -> bool:
        # closed beyond the level now, and was still inside the range within the last `w` candles
        if not outside(day_closes[-1]):
            return False
        inside = [i for i, x in enumerate(day_closes) if not outside(x)]
        return bool(inside) and (len(day_closes) - 1 - inside[-1]) <= w

    prev = d.fut.loc[pos - 1] if pos - 1 in d.fut.index else row
    tol = S["pullback_touch_atr"] * atr
    vw, ef = float(row["vwap"]), float(row["ema_f"])
    earlier = day_closes[:-1]

    res = {}
    for side in ("CE", "PE"):
        if side == "CE":
            trend = c > row["vwap"] and row["ema_f"] > row["ema_s"]
            if S["htf_trend"] and "ema_hf" in row:
                trend = trend and row["ema_hf"] > row["ema_hs"]
            brk = recent_break(lambda x: x > oh)
            # pullback: range broken before (not fresh), low tagged VWAP/EMA20, bullish close above prev close
            pb = (S["pullback_enabled"] and not brk and bool(len(earlier)) and (earlier > oh).any()
                  and min(float(row["low"]), float(prev["low"])) <= max(vw, ef) + tol
                  and c > float(row["open"]) and c > float(prev["close"]) and c > ef)
        else:
            trend = c < row["vwap"] and row["ema_f"] < row["ema_s"]
            if S["htf_trend"] and "ema_hf" in row:
                trend = trend and row["ema_hf"] < row["ema_hs"]
            brk = recent_break(lambda x: x < ol)
            pb = (S["pullback_enabled"] and not brk and bool(len(earlier)) and (earlier < ol).any()
                  and max(float(row["high"]), float(prev["high"])) >= min(vw, ef) - tol
                  and c < float(row["open"]) and c < float(prev["close"]) and c < ef)
        pb = bool(pb)
        if not full and not (trend and (brk or pb) and vol_ok):
            oi = {"atm": None, "atm_ok": False, "writing_ok": False, "atm_oi_pct": None,
                  "atm_px_pct": None, "writing_oi_pct": None, "writing_strikes": []}
        elif d.skip_oi:
            oi = {"atm": atm_strike(d, row["ts"]), "atm_ok": True, "writing_ok": True, "atm_oi_pct": None,
                  "atm_px_pct": None, "writing_oi_pct": None, "writing_strikes": [], "skipped": True}
        else:
            oi = oi_check(d, row["ts"], side)
        res[side] = {"trend": bool(trend), "breakout": bool(brk), "pullback": pb, "volume": vol_ok,
                     "atm_buildup": bool(oi["atm_ok"]), "writing": bool(oi["writing_ok"]), "oi": oi}
        base = all(res[side][k] for k in ("trend", "volume", "atm_buildup", "writing"))
        res[side]["all"] = base and brk
        res[side]["pb_all"] = base and pb
    res["row"] = row
    res["atr"] = atr
    return res


# ------------------------------------------------------------------ trades
def make_signal(d: IndexDay, pos: int, side: str, ev: dict, orb: tuple[float, float], setup: str = "Breakout") -> dict | None:
    """Construct an option-buy signal from the existing candle and evaluation results."""
    f = d.fut
    row, prev = f.loc[pos], f.loc[pos - 1]
    entry = r05(row["close"])
    if setup == "Pullback":   # SL below / above the pullback low / high (this or previous candle)
        sl = r05(min(prev["low"], row["low"]) if side == "CE" else max(prev["high"], row["high"]))
    else:
        sl = r05(prev["low"] if side == "CE" else prev["high"])
    risk = (entry - sl) if side == "CE" else (sl - entry)
    if risk <= 0 or risk > S["max_risk_atr"] * ev["atr"]:
        return None
    # never a tiny SL: at least min_risk_atr x ATR and min_risk_pct of the price
    floor = max(S["min_risk_atr"] * ev["atr"], S["min_risk_pct"] / 100 * entry)
    if risk < floor:
        risk = floor
        sl = r05(entry - risk) if side == "CE" else r05(entry + risk)
    risk = r05(risk)
    tp = r05(entry + S["reward_risk"] * risk) if side == "CE" else r05(entry - S["reward_risk"] * risk)
    oi = ev[side]["oi"]
    strike = oi["atm"]
    opt_px = _asof(d.opts.get((strike, side)), row["ts"], "close")
    w = "Put" if side == "CE" else "Call"
    lvl = orb[0] if side == "CE" else orb[1]
    if oi.get("skipped"):
        oi_lines = ["OI checks skipped (price-only backtest - no option OI data)"]
    else:
        oi_lines = [
            f"ATM {fmt_strike(strike)} {side} long build-up: premium {oi['atm_px_pct']:+.1f}%, OI {oi['atm_oi_pct']:+.1f}%",
            f"{w} writing ({', '.join(fmt_strike(k) for k in oi['writing_strikes'])}): OI {oi['writing_oi_pct']:+.1f}%"]
    reasons = [
        f"Trend: price {'above' if side == 'CE' else 'below'} VWAP {row['vwap']:.1f}, "
        f"EMA20 {'>' if side == 'CE' else '<'} EMA50",
        *oi_lines,
        (f"Opening range {'high' if side == 'CE' else 'low'} {lvl:.1f} broken, "
         if setup == "Breakout" else
         f"Pullback: range {'high' if side == 'CE' else 'low'} {lvl:.1f} broken earlier, price dipped to "
         f"VWAP/EMA20 and bounced, ")
        + f"volume {row['volume'] / row['vol_avg']:.1f}x (vs 20-candle avg)",
        (f"SL = previous candle {'low' if side == 'CE' else 'high'}" if setup == "Breakout" else
         f"SL = pullback {'low' if side == 'CE' else 'high'}") + f", target 1:{S['reward_risk']:.0f}",
    ]
    sig = {
        "id": f"{row['day']}|{d.idx}|{row['bar_close']:%H:%M}",
        "index": d.idx, "day": str(row["day"]), "side": side, "setup": setup,
        "signal_time": row["bar_close"].strftime("%H:%M"),
        "future": d.fut_symbol, "entry": entry, "sl": sl, "tp": tp, "risk_pts": risk,
        "strike": strike, "expiry": d.expiry, "option": f"{d.idx} {fmt_strike(strike)} {side}",
        "opt_entry": r05(opt_px) if opt_px else None, "opt_sl": None, "opt_tp": None,
        "orb_high": orb[0], "orb_low": orb[1], "vwap": round(float(row["vwap"]), 2),
        "volume_x": round(float(row["volume"] / row["vol_avg"]), 2),
        "atm_oi_pct": None if oi["atm_oi_pct"] is None else round(oi["atm_oi_pct"], 2),
        "writing_oi_pct": None if oi["writing_oi_pct"] is None else round(oi["writing_oi_pct"], 2),
        "lot_size": d.lot_size, "reasons": reasons, "_pos": int(pos),
    }
    if opt_px:
        if opt_px < S["min_premium"]:
            return None
        sig["opt_sl"], sig["opt_tp"] = opt_levels(opt_px, S["assumed_delta"], risk)
    # Add provenance from the exact, already-computed signal candle only.
    # These fields do not participate in eligibility, sizing, alerts or exits.
    evidence = ev[side]
    sig["strategy_id"] = ("index" if d.idx in INDICES else "stock") + "-option-" + setup.lower()
    sig["strategy"] = f"Long option {setup}"
    sig["conditions"] = {
        label: evidence.get(key) if type(evidence.get(key)) is bool else None
        for label, key in (("Trend", "trend"), ("Breakout", "breakout"),
                           ("Pullback", "pullback"), ("Volume", "volume"),
                           ("ATM long build-up", "atm_buildup"), ("Opposite-side writing", "writing"))
    }
    if oi.get("skipped"):
        sig["conditions"]["ATM long build-up"] = None
        sig["conditions"]["Opposite-side writing"] = None
    sig["conditions"]["Underlying risk acceptable"] = True
    sig["conditions"]["Option premium floor"] = True if opt_px else None
    return sig


def opt_levels(opt_px: float, delta: float, risk: float, rr: float | None = None) -> tuple[float, float]:
    """Option SL / target from the underlying risk x delta, never closer than min_opt_sl_pct."""
    mv = max(delta * risk, S["min_opt_sl_pct"] / 100 * opt_px)
    return max(r05(opt_px - mv), 0.05), r05(opt_px + (S["reward_risk"] if rr is None else rr) * mv)


def simulate(sig: dict, d: IndexDay) -> dict:
    """Walk candles after the signal. SL and TP in the same candle -> SL (conservative)."""
    f = d.fut
    sig_ts = pd.Timestamp(f"{sig['day']} {sig['signal_time']}").tz_localize(f["ts"].dt.tz) - bar()
    after = f[(f["day"] == pd.Timestamp(sig["day"]).date()) & (f["ts"] > sig_ts)]
    xt = _t(S["exit_time"])
    leg = d.opts.get((sig["strike"], sig["side"]))
    sl, be = sig["sl"], False
    be_r = S["breakeven_at_r"]
    for _, row in after.iterrows():
        hit = None
        sl_r = 0.0 if be else -1.0
        if sig["side"] == "CE":
            if row["low"] <= sl:
                hit = ("SL", sl, sl_r)
            elif row["high"] >= sig["tp"]:
                hit = ("TP", sig["tp"], round(abs(sig["tp"] - sig["entry"]) / sig["risk_pts"], 2))
            elif be_r and not be and row["high"] >= sig["entry"] + be_r * sig["risk_pts"]:
                be, sl = True, sig["entry"]       # active from the next candle (no look-ahead)
        else:
            if row["high"] >= sl:
                hit = ("SL", sl, sl_r)
            elif row["low"] <= sig["tp"]:
                hit = ("TP", sig["tp"], round(abs(sig["tp"] - sig["entry"]) / sig["risk_pts"], 2))
            elif be_r and not be and row["low"] <= sig["entry"] - be_r * sig["risk_pts"]:
                be, sl = True, sig["entry"]
        if hit is None and row["bar_close"].time() >= xt:
            px = float(row["close"])
            r = (px - sig["entry"]) / sig["risk_pts"] if sig["side"] == "CE" else (sig["entry"] - px) / sig["risk_pts"]
            hit = ("TIME", r05(px), round(r, 2))
        if hit:
            opt_exit = _asof(leg, row["ts"], "close")
            pts = (hit[1] - sig["entry"]) if sig["side"] == "CE" else (sig["entry"] - hit[1])
            return {"result": hit[0], "exit": hit[1], "exit_time": row["bar_close"].strftime("%H:%M"),
                    "r": hit[2], "points": round(pts, 2), "breakeven": bool(be and hit[0] == "SL"),
                    "opt_exit": r05(opt_exit) if opt_exit else None,
                    "opt_points": round(opt_exit - sig["opt_entry"], 2) if opt_exit and sig.get("opt_entry") else None,
                    "_exit_ts": row["ts"]}
    return {"result": "OPEN", "exit": None, "exit_time": None, "r": None, "points": None,
            "opt_exit": None, "opt_points": None, "_exit_ts": None}


def simulate_option(sig: dict, d: IndexDay) -> dict:
    """Paper-only Method-B outcome with its modelled exit and risk premiums persisted.

    SL/TP exits use their trigger premium; TIME uses the option candle close.
    These are candle-model prices, not confirmed executable fills.
    """
    none = {"alt_result": None, "alt_r": None, "alt_exit_premium": None,
            "alt_exit_time": None, "alt_risk_premium": None}
    leg = d.opts.get((sig["strike"], sig["side"]))
    if leg is None or leg.empty or not sig.get("opt_entry"):
        return none
    sig_ts = pd.Timestamp(f"{sig['day']} {sig['signal_time']}").tz_localize(leg["ts"].dt.tz) - bar()
    prev = leg[leg["ts"] < sig_ts]
    if prev.empty:
        return none
    entry, sl = float(sig["opt_entry"]), float(prev["low"].iloc[-1])
    risk = entry - sl
    if risk <= 0:
        return none
    tp = entry + S["reward_risk"] * risk
    xt = _t(S["exit_time"])
    for _, row in leg[leg["ts"] > sig_ts].iterrows():
        exit_time = (row["ts"] + bar()).isoformat()
        if row["low"] <= sl:
            return {"alt_result": "SL", "alt_r": -1.0, "alt_exit_premium": r05(sl),
                    "alt_exit_time": exit_time, "alt_risk_premium": r05(risk)}
        if row["high"] >= tp:
            return {"alt_result": "TP", "alt_r": S["reward_risk"], "alt_exit_premium": r05(tp),
                    "alt_exit_time": exit_time, "alt_risk_premium": r05(risk)}
        if (row["ts"] + bar()).time() >= xt:
            close = float(row["close"])
            return {"alt_result": "TIME", "alt_r": round((close - entry) / risk, 2),
                    "alt_exit_premium": r05(close), "alt_exit_time": exit_time,
                    "alt_risk_premium": r05(risk)}
    return {"alt_result": "OPEN", "alt_r": None, "alt_exit_premium": None,
            "alt_exit_time": None, "alt_risk_premium": r05(risk)}


def day_trades(day: date, days: dict[str, IndexDay], max_total: int | None = None,
               full_check: bool = True, pullback: bool = True) -> tuple[list[dict], dict]:
    """Stocks (full_check=False) run with their own settings from config.STOCKS["strategy"]."""
    over = {} if full_check else dict(STOCKS.get("strategy") or {})
    old = {k: S[k] for k in over}
    S.update(over)
    try:
        return _day_trades(day, days, max_total, full_check, pullback)
    finally:
        S.update(old)


def _day_trades(day, days: dict[str, IndexDay], max_total: int | None = None,
               full_check: bool = True, pullback: bool = True) -> tuple[list[dict], dict]:
    """Run the whole day for all indices in time order, applying the limits.
    Returns (trades, last evaluation per index for the dashboard checklist)."""
    es, le = _t(S["entry_start"]), _t(S["last_entry"])
    max_total = S["max_trades_per_day"] if max_total is None else max_total
    frames, state = {}, {}
    for idx, d in days.items():
        dd = d.fut[d.fut["day"] == day]
        if dd.empty:
            continue
        frames[idx] = (dd, orb_levels(dd), {t: p for p, t in zip(dd.index, dd["ts"])})
        state[idx] = {"n": 0, "busy": None}
    total, trades, checks = 0, [], {}
    times = sorted({t for dd, _, _ in frames.values() for t in dd["ts"]})
    last_ts = {idx: dd["ts"].iloc[-1] for idx, (dd, _, _) in frames.items()}
    for ts in times:
        for idx, (dd, orb, pos_of) in frames.items():
            if orb is None or ts not in pos_of:
                continue
            pos = pos_of[ts]
            bc = dd.loc[pos, "bar_close"].time()
            if bc <= es:
                continue
            ev = evaluate(days[idx], pos, orb, full=full_check and ts == last_ts[idx])
            checks[idx] = ev
            st = state[idx]
            if bc > le or total >= max_total or st["n"] >= S["max_trades_per_index"]:
                continue
            win = S["skip_entry_window"]
            if win and _t(win[0]) <= bc <= _t(win[1]):
                continue
            if S["max_losses_per_day"] and sum(1 for t in trades if (t.get("r") or 0) < 0
                                               and t.get("_exit_ts") is not None
                                               and t["_exit_ts"] < ts) >= S["max_losses_per_day"]:
                continue
            if st["busy"] == "open" or (st["busy"] is not None and ts <= st["busy"]):
                continue
            for side in ("CE", "PE"):
                if ev[side]["all"]:
                    setup = "Breakout"
                elif pullback and ev[side].get("pb_all"):
                    setup = "Pullback"
                else:
                    continue
                sig = make_signal(days[idx], pos, side, ev, orb, setup)
                if not sig:
                    continue
                res = simulate(sig, days[idx])
                sig.update(res)
                trades.append(sig)
                st["n"] += 1
                total += 1
                st["busy"] = res["_exit_ts"] if res["_exit_ts"] is not None else "open"
                break
    return trades, checks


def public(sig: dict) -> dict:
    """Return the serializable public fields of a signal."""
    return {k: v for k, v in sig.items() if not k.startswith("_")}


# ---------------------------------------------------------------- stock context filters (5 Dec 2026 research)
def stock_context(closes: Iterable[float], side: str) -> dict:
    """Previous-day move and distance from the 50-day average, signed so + means 'in the trade direction'.
    `closes` = daily closes up to YESTERDAY (oldest first). Missing history -> None values."""
    sg = 1 if side == "CE" else -1
    c = [float(x) for x in closes if x == x]
    out = {"prev_day_pct": None, "vs50_pct": None, "rv20": None}
    if len(c) >= 2:
        out["prev_day_pct"] = round((c[-1] / c[-2] - 1) * 100 * sg, 2)
    if len(c) >= 21:   # 20-day realised volatility, annualised (0.30 = 30%)
        rets = [math.log(c[i] / c[i - 1]) for i in range(len(c) - 20, len(c))]
        m = sum(rets) / 20
        out["rv20"] = round(math.sqrt(sum((r - m) ** 2 for r in rets) / 19) * math.sqrt(252), 3)
    if len(c) >= 50:
        out["vs50_pct"] = round((c[-1] / (sum(c[-50:]) / 50) - 1) * 100 * sg, 2)
    return out


def nifty_or_side(nifty_bars: pd.DataFrame, hhmm: str, side: str, orb_end: str = "09:30") -> int | None:
    """Where Nifty is versus its 9:15-9:30 range at the signal: +1 broken in the trade direction,
    -1 broken against it, 0 inside. `nifty_bars` = today's 5-min bars (bar_close, high, low, close)."""
    try:
        hm = nifty_bars["bar_close"].dt.strftime("%H:%M")
        orb = nifty_bars[hm <= orb_end]
        now = nifty_bars[hm <= hhmm]
        if orb.empty or now.empty:
            return None
        c, hi, lo = float(now["close"].iloc[-1]), float(orb["high"].max()), float(orb["low"].min())
        pos = 1 if c > hi else (-1 if c < lo else 0)
        return pos * (1 if side == "CE" else -1)
    except (KeyError, AttributeError, ValueError, TypeError):
        return None


def daily_atr(bars: pd.DataFrame, n: int = 14) -> float | None:
    """Average true range of the last n daily candles (`bars`: high, low, close, oldest first)."""
    try:
        h, l, c = (list(map(float, bars[k])) for k in ("high", "low", "close"))
    except (KeyError, TypeError, ValueError):
        return None
    if len(c) < n + 1:
        return None
    tr = [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(len(c) - n, len(c))]
    return sum(tr) / n
