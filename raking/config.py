"""Raking the Trader - central settings.

Central live settings and unchanged quality calibration. Research experiment
parameters are separate from the production rules.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)
CACHE_DIR = DATA_DIR / "cache"
CACHE_DIR.mkdir(exist_ok=True)
ENV_FILE = ROOT / ".env"

load_dotenv(ENV_FILE, override=True)

APP_NAME = "Raking the Trader"
TZ = "Asia/Kolkata"

# Bump this whenever a live rule changes (target, grade cut-off, time window...). Every logged
# signal records it, so live results can be compared only between signals made under the same rules.
RULES_VERSION = "2026-12-31a"


def env(name: str, default: str = "") -> str:
    """Read a configuration variable, using its supplied default when unset."""
    return os.getenv(name, default).strip()


def reload_env() -> None:
    """Reload local environment configuration for subsequent reads."""
    load_dotenv(ENV_FILE, override=True)


def upstox_token() -> str:
    """1-year Analytics Token (preferred - no daily login) or the daily access token."""
    return env("UPSTOX_ANALYTICS_TOKEN") or env("UPSTOX_ACCESS_TOKEN")


# ---------------------------------------------------------------------------
# Index options: Nifty 50, Bank Nifty, Sensex
#   spot_key   -> Upstox index key (spot price, ATM strike, option chain)
#   fut_symbol -> underlying_symbol in the Upstox instrument master. The index
#                 itself has no volume, so VWAP and the volume check use the
#                 near-month FUTURE (price, volume).
# ---------------------------------------------------------------------------
INDICES = {
    "NIFTY": {
        "label": "Nifty 50",
        "spot_key": "NSE_INDEX|Nifty 50",
        "fut_symbol": "NIFTY",
        "master": "NSE",
        "segment": "NSE_FO",
        "step": 50,
    },
    "BANKNIFTY": {
        "label": "Bank Nifty",
        "spot_key": "NSE_INDEX|Nifty Bank",
        "fut_symbol": "BANKNIFTY",
        "master": "NSE",
        "segment": "NSE_FO",
        "step": 100,
    },
    # FINNIFTY removed 2 Dec 2026: worst index in the 2024-26 backtest (-40R).
    "SENSEX": {
        "label": "Sensex",
        "spot_key": "BSE_INDEX|SENSEX",
        "fut_symbol": "SENSEX",
        "master": "BSE",
        "segment": "BSE_FO",
        "step": 100,
    },
}

# ---------------------------------------------------------------------------
# Stock options: every NSE F&O stock is checked automatically (no list to keep).
# Step 1 - one batch quote for all stock futures finds stocks that are past their
#          9:15-9:30 range on the right side of VWAP.
# Step 2 - only those candidates get the full strategy (EMA, volume, option OI).
# ---------------------------------------------------------------------------
STOCKS = {
    "enabled": True,
    "max_candidates_per_scan": 999, # no fixed count: every F&O stock past its range on the right side of VWAP
    "scan_budget_sec": 150,         # stop loading new stocks after 150 s so each scan still ends inside its 5-min candle
    "max_break_pct": 3.0,           # more than 3% past the opening range = too late to chase
    "max_trades_per_day": 50,       # practice mode: no real daily cap - every grade A stock signal is sent
    "last_entry": "10:00",          # 2 Dec 2026: stock backtest 2024-26 - only 9:35-10:00 entries held up in 2026
    "max_risk_pct": 1.5,            # 5 Dec 2026 sigfeat_research: stock SL 0.8-1.5% of price (wider SL = real moves)
    "min_risk_pct": 0.5,            # 9 Dec 2026: REAL option prices (stkfilter_research, Oct 24-Nov 26): 0.5% min
                                    # +Rs 80k vs +Rs 30k at 0.9%, better in both periods (0.9% came from the VIX model)
    "index_max_risk_pct": 0.8,      # index chasing check stays at 0.8% (unchanged)
    "min_rel_strength": 1.5,        # 5 Dec 2026: stock must have moved 1.5%+ more than Nifty since the open, in the trade direction
    "max_range_pct": 99,            # late-move block off for stocks: big early movers were the best trades in the test
    "max_day_move_pct": 99,
    "min_score": 80,                # 2 Dec 2026: stock alerts back on (grade A only)
    "sides": ["CE", "PE"],          # 5 Dec 2026: calls back on - with the relative-strength filter both sides made money
    "strategy": {"reward_risk": 3.0, "max_risk_atr": 2.0, "htf_trend": False, "last_entry": "10:00", "skip_entry_window": None},
    # top 50 F&O stocks by median daily turnover 2024-25 (stock_research.txt); others lost money in 2026
    "whitelist": ["HDFCBANK", "RELIANCE", "ICICIBANK", "INFY", "SBIN", "ETERNAL", "TMPV", "BHARTIARTL", "TCS",
                  "AXISBANK", "BSE", "KOTAKBANK", "M&M", "BAJFINANCE", "LT", "HAL", "BEL", "MAZDOCK", "ITC",
                  "MARUTI", "IDEA", "TATASTEEL", "JIOFIN", "DIXON", "SWIGGY", "INDUSINDBK", "HCLTECH", "TRENT",
                  "NTPC", "VEDL", "WAAREEENER", "PAYTM", "INDIGO", "HINDUNILVR", "POWERGRID", "RECLTD", "CDSL",
                  "HINDALCO", "SHRIRAMFIN", "PFC", "SUNPHARMA", "BAJAJ-AUTO", "ADANIPORTS", "BHEL", "TATAPOWER",
                  "ONGC", "ULTRACEMCO", "ADANIENT", "SUZLON", "TITAN"],
    # 7 Dec 2026 context filters (sigfeat_research.xlsx, chosen on 2022-24, checked on 2025-26):
    # with all four (incl. min_risk_pct 0.9) test avg per lot rose Rs 196 -> Rs 715, profit factor 1.10 -> 1.35.
    # Values are signed: + = in the trade direction. None = off. Missing data never blocks.
    "max_prev_day_pct": 2.7,        # skip if the stock already ran > 2.7% yesterday in the trade direction
    "max_vs50_pct": 10.0,           # skip if the stock is > 10% past its 50-day average in the trade direction
    "block_nifty_or_against": True,
    "max_rv20": None,               # removed 18 Dec 2026: the 22 trades it blocked had PF 1.76 (real prices); was 0.55
                                    # (expensive options). 2022-26: profit Rs 4.25L -> 4.50L on 385 vs 470 trades,
                                    # every year positive, pessimistic-pricing loss -4.0L -> -1.7L (edge_research.txt) # skip if Nifty has broken its 9:15-9:30 range AGAINST the trade
    # 15 Dec 2026 tiers + method (run_stockwf_research.py, real option prices Nov 2024 - Nov 2026, held-out PF 2.8):
    "tiers": {"strong_min_sl_pct": 0.85, "average_min_sl_pct": 0.7, "dte_min": 10, "dte_max": 20,
              "itm_strikes": 2,         # buy the option 2 strikes in-the-money (not ATM)
              "hold_days": 1},          # sell at the next day's 15:15 close unless the stock hits SL / 3R first
    "need_nifty_trend": False,      # 3 Dec 2026: off - stock PEs against the Nifty trend were the best group (PF 1.36)
}


def label(name: str) -> str:
    """Display name for an index or a stock symbol."""
    return INDICES[name]["label"] if name in INDICES else name


def stock_spec(symbol: str, underlying_key: str) -> dict:
    """Return the configured instrument specification for an eligible stock."""
    return {"label": symbol, "spot_key": underlying_key, "fut_symbol": symbol,
            "master": "NSE", "segment": "NSE_FO", "step": None}

# ---------------------------------------------------------------------------
# Combined strategy - exactly as in the user's document
# ---------------------------------------------------------------------------
STRATEGY = {
    "candle_minutes": 5,
    # 1. Trend
    "ema_fast": 20,
    "ema_slow": 50,
    "htf_ema_multiplier": 3,     # existing 15-minute equivalent on 5-minute bars
    "market_open": "09:15",       # existing opening-range anchor
    "price_tick": 0.05,           # existing strategy price rounding tick
    # 2. OI confirmation (ATM option long build-up + writing on the other side)
    "oi_lookback_candles": 3,      # "rising" = compared with 3 candles (15 min) earlier
    "atm_oi_min_pct": 1.0,         # ATM option OI must rise at least this %
    "writing_strikes": 3,          # ATM + 2 strikes (below for puts / above for calls)
    "writing_oi_min_pct": 1.0,     # total OI of those strikes must rise at least this %
    "writing_needs_price_fall": True,  # writing = OI up AND premium down
    # 3. Entry
    "orb_minutes": 15,             # opening range 9:15 - 9:30
    "entry_start": "09:30",
    "volume_avg_candles": 20,      # breakout candle volume > average of previous 20 candles
    "breakout_window": 3,          # the range must have broken within the last 3 candles (no late chasing)
    # 4/5. Stop loss = previous candle low/high, target = R:R x risk
    "reward_risk": 4.0,            # 2 Dec 2026 research: 4R target (every index positive in 2024, 2025 and 2026)
    "max_risk_atr": 3.0,           # 31 Dec 2026: was 2.0. Offline test 2022-26: more signals, net -16.6k -> +10.7k (2022-24), +54k -> +71k (2025-26), PF same/better. Index only; stocks keep 2.0
    # Minimum SL size, so normal noise does not stop the trade out (fixes tiny SL / target)
    "min_risk_atr": 0.6,           # SL at least 0.6 ATR away from entry
    "min_risk_pct": 0.15,          # ... and at least 0.15% of the price away
    "min_opt_sl_pct": 12.0,        # option SL at least 12% below the entry premium (target = 2x that)
    "min_premium": 3.0,            # skip options cheaper than Rs 3 (too illiquid, costs eat the move)
    "atr_period": 14,
    # 6. Limits
    "max_trades_per_day": 50,      # practice mode: no real daily cap - every grade A index signal is sent
    "max_trades_per_index": 10,    # re-entry allowed after the previous trade on that instrument has closed
    "last_entry": "10:00",         # 2 Dec 2026 research: index entries only 9:35-10:00 (+132R 2024-26 vs +65R)
    "exit_time": "15:15",          # open trade squared off at this time
    "skip_expiry_day": True,       # on expiry day use the next expiry's options
    "assumed_delta": 0.5,          # for option SL/TP when the live delta is not available
    "fresh_minutes": 10,           # live: only the latest closed candle (+ scan delay) can alert - no late entries
    # 7. Quality pre-check: only grade A (score >= 80) is sent; lower grades are logged, never alerted
    "min_quality": 80,
    # India VIX below this -> index alerts carry a "weaker setup" warning (not blocked): real option prices Oct 2024+, 75 trades, PF 0.8-0.9
    "low_vix": 13.0,
    # opening range >= this x daily ATR -> index alert marked Strong (very wide range: 50% trend days, avg day range 330 pts vs 200;
    # real prices PF 2.1 on 25 trades - small sample, label only)
    "strong_or_width_atr": 0.6,
    # 8. Second setup - PULLBACK: range already broken earlier, price dips back to VWAP / EMA20
    #    and the candle bounces in the trend direction with volume (OI checks the same).
    "pullback_enabled": True,      # evaluated + backtested always; this switch controls live signals
    "pullback_live": False,        # turned on only after the backtest shows it adds profit
    "pullback_touch_atr": 0.3,     # candle low/high must come within 0.3 ATR of VWAP or EMA20
    "max_blocked_per_index": 3,    # blocked signals logged per instrument per day (to measure the pre-check)
    # 9. Accuracy upgrades - each one is backtested on its own; switched on only if it adds profit
    "htf_trend": True,              # 7 Dec 2026 deep dive (run_idxdeep_research.py): back ON for indexes (stocks keep their
                                    # own False in STOCKS["strategy"]). With the wide-range filter, bought ATM option 2022-26:
                                    # -Rs 4k on 280 trades -> +Rs 50k on 203; 2025-26 +30k -> +54k; all 3 indexes positive.
                                    # 15-min trend = EMA60 > EMA150 on 5-min (= 15-min EMA20/50)
    "breakeven_at_r": 0.0,         # move SL to entry once price is +1R in profit (0 = off)
    "skip_entry_window": None,     # not needed: index entries end at 10:00
    "max_losses_per_day": 0,       # stop new entries after this many losing trades in a day (0 = off)
    # 9b. 7 Dec 2026 index filter (run_idxfeat_research.py, cut chosen on 2022-24): the 9:15-9:30 range must be
    #     at least 0.43 x the 14-day daily ATR. Bought ATM option, 4R to 10:00, 2022-26: -Rs 2.91L on 1,013 trades
    #     -> +Rs 0.17L on 299; 2025-26 -Rs 1.09L -> +Rs 0.35L. Narrow-range days rarely trend far enough to pay
    #     for the option. None/0 = off. Missing data never blocks.
    "min_or_width_atr": 0.43,
    # 10. Live risk controls (practice mode: off, so every grade A signal is still measured).
    #     Signals stopped by these are logged as blocked, never alerted. Turn on before trading real money.
    "daily_loss_limit_r": 0,       # e.g. 3 = no new entries once today's closed trades total -3R (0 = off)
    "max_open_trades": 0,          # e.g. 3 = no new entry while 3 alerted trades are open (0 = off)
}

# Quality scoring calibration: values moved verbatim from quality.py.
# These are not candidate research settings; changing any value changes behaviour.
QUALITY_VIX_KEY = "NSE_INDEX|India VIX"
QUALITY_GRADES = (("A", 80), ("B", 65), ("C", 40), ("D", 0))
QUALITY_WEIGHTS = {
    "Trend strength": 15, "Breakout candle": 15, "Volume": 10, "OI build-up": 15,
    "PCR": 10, "Room to OI wall": 15, "Option IV": 10, "India VIX": 5, "Market alignment": 5,
}
QUALITY = {
    "positive_note_min": 0.7, "negative_note_max": 0.3,
    "trend_distance_scale": 1.0, "trend_gap_scale": 0.5,
    "trend_stretched_atr": 3, "trend_stretched_penalty": 0.5,
    "volume_score_scale": 1.5, "oi_score_scale_pct": 5,
    "pcr_low": 0.7, "pcr_high": 1.3, "pcr_range": 0.6,
    "oi_wall_strike_count": 10, "oi_wall_risk_multiple": 2,
    "index_iv_ratio_ceiling": 1.5, "index_iv_ratio_range": 0.4,
    "stock_iv_ceiling": 70, "stock_iv_range": 35,
    "vix_low": 11, "vix_high": 20, "vix_very_high": 25,
    "max_score_notes": 3,
}

UPSTOX_BASE = "https://api.upstox.com"
