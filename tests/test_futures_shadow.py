"""Offline #167 contract logger and paper shadow lifecycle regressions."""
from datetime import date, datetime, time, timedelta
import json
from pathlib import Path
import subprocess

import pandas as pd
import pytest
import yaml

from raking import futures_shadow as fs
from raking.costs import fut_charges_detail

DAY = date(2026, 12, 24)
NEXT = date(2026, 12, 28)


def session(exchange, day):
    return day.weekday() < 5 and day != date(2026, 12, 25)


def contract(symbol, expiry=date(2026, 12, 29), key=1):
    exchange = "BSE" if symbol == "SENSEX" else "NSE"
    return dict(instrument_key=f"{exchange}_FO|{key}", segment=exchange + "_FO",
                underlying_key="NSE_EQ|INE123A01001",
                underlying_type="INDEX" if symbol in fs.INDEX_SYMBOLS else "EQUITY",
                underlying_symbol=symbol, instrument_type="FUT",
                trading_symbol=f"{symbol} FUT {expiry.day} DEC 26",
                expiry_date=expiry, lot_size=10)


class FakeAPI:
    def __init__(self, today):
        self.today = today
        self.calls = []
        self.missing = set()
        self.rows = [contract("NIFTY", key=1), contract("BANKNIFTY", key=2),
                     contract("SENSEX", key=3), contract("ABC", key=4),
                     contract("XYZ", expiry=DAY, key=5),
                     contract("XYZ", expiry=date(2027, 1, 28), key=6)]

    def futures(self, symbol):
        return pd.DataFrame([x for x in self.rows if x["underlying_symbol"] == symbol])

    def master(self, exchange):
        assert exchange == "NSE"
        return pd.DataFrame(self.rows)

    def daily(self, key, start, end):
        self.calls.append((key, start, end))
        if key in self.missing:
            raise RuntimeError("provider error must not be logged")
        dates = [d.date() for d in pd.bdate_range(start, end) if session("NSE", d.date())]
        return pd.DataFrame([dict(ts=pd.Timestamp(d, tz=fs.TZ), open=100,
                                  high=105 if d != self.today else 125, low=95,
                                  close=100 if d != self.today else 120,
                                  volume=1000, oi=500) for d in dates])

    def daily_today(self, key):
        return self.daily(key, self.today, self.today)

    def many(self, fn, items):
        return [fn(x) for x in items]


def sources(path, day=DAY):
    d = day.isoformat()
    opts = {
        "a": dict(index="NIFTY", day=d, setup="Breakout", group="INDEX",
                  side="PE", future="NIFTY FUT 29 DEC 26", risk_pts=5,
                  tp=80, entry=100, signal_time="09:40"),
        "b": dict(index="ABC", day=d, setup="Breakout", group="STOCK",
                  side="CE", future="ABC FUT 29 DEC 26", risk_pts=4,
                  tp=108, entry=100, signal_time="10:15"),
        "blocked": dict(index="ABC", day=d, setup="Breakout", group="STOCK",
                        blocked=True, side="CE", future="ABC FUT 29 DEC 26",
                        risk_pts=4, tp=108, entry=100, signal_time="10:20"),
    }
    swing = dict(last_bar=d, pending=[
        dict(sym="ABC", signal=d, rsi2=1.2, limit=100, sl=90, tp=105),
        dict(sym="XYZ", signal=d, rsi2=2, limit=100, sl=90, tp=105),
    ], open=[], closed=[])
    (path / "live_state.json").write_text(json.dumps({"updated": d + " 15:30:00"}))
    (path / "signals.json").write_text(json.dumps(opts))
    (path / "pullback_signals.json").write_text(json.dumps(swing))


def capture(data, out, api, day=DAY):
    return fs.run(api, data, out, datetime.combine(day, time(21), fs.TZ), session)


def bar(day=NEXT, **kw):
    row = dict(day=day.isoformat(), symbol="NIFTY", exchange="NSE",
               contract="NIFTY FUT 29 DEC 26", instrument_key="NSE_FO|1",
               expiry="2026-12-29", lot=10, role="near", open=100,
               high=102, low=98, close=101, volume=500, oi=100,
               spot_close=99, basis=2, source="upstox_intraday_daily_contract")
    row.update(kw)
    return fs.string_row(row, fs.DAILY_FIELDS)


def pending(direction="long", **kw):
    row = fs.shadow_row(bar(DAY), "B_breakout20", "test_2d", direction,
                        "daily_close", 5, 2, 2)
    row.update(kw)
    return row


def advance(row, b, day=NEXT, cal=session):
    return fs.advance(row, day, {b["symbol"]: b}, {b["instrument_key"]: b}, cal)


def test_end_to_end_contract_capture_next_open_and_dedup(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    first, second, repeat = tmp_path / "first", tmp_path / "second", tmp_path / "repeat"
    sources(data)
    api = FakeAPI(DAY)
    health = capture(data, first, api)
    assert health["expected_contracts"] == health["captured_contracts"] == 1
    daily = fs.read_rows(first / fs.DAILY, fs.DAILY_FIELDS)
    assert len(daily) == 1 and daily[0]["symbol"] == "ABC"
    assert daily[0]["role"] == "near"
    assert all(x["day"] == DAY.isoformat() and x["source"] == "upstox_intraday_daily_contract" for x in daily)
    assert all(x["oi"] == "500.0" and x["lot"] == "10" for x in daily)
    assert all(x["basis"] == "0.0" for x in daily)
    ledger = fs.read_rows(first / fs.SHADOW, fs.SHADOW_FIELDS)
    assert len(ledger) == 1
    row = ledger[0]
    assert row["status"] == "pending" and not row["entry"]
    assert row["signal_day"] == DAY.isoformat()
    assert row["family"] == fs.FAMILY and row["variant"] == fs.VARIANT
    assert row["direction"] == "long" and row["hold"] == "10" and not row["target_r"]
    assert float(row["stop_distance"]) == 2 * float(row["signal_atr"])
    assert not any(k[0] in ("NSE_FO|1", "NSE_FO|2", "BSE_FO|3", "NSE_FO|5") for k in api.calls)
    # Copy original source snapshots; a rerun must be byte-identical.
    sources(first)
    capture(first, repeat, FakeAPI(DAY))
    for filename in (fs.DAILY, fs.SHADOW, fs.STATUS):
        assert (first / filename).read_bytes() == (repeat / filename).read_bytes()
    sources(first, NEXT)
    capture(first, second, FakeAPI(NEXT), NEXT)
    later = fs.read_rows(second / fs.SHADOW, fs.SHADOW_FIELDS)
    old = [r for r in later if r["signal_day"] == DAY.isoformat()]
    assert all(r["entry_day"] == NEXT.isoformat() and r["entry"] == "100.0" for r in old)
    assert len(fs.read_rows(second / fs.DAILY, fs.DAILY_FIELDS)) == 2


def test_missing_contract_and_spot_are_not_fabricated(tmp_path):
    sources(tmp_path)
    api = FakeAPI(DAY)
    api.missing.add("NSE_FO|4")
    out = tmp_path / "out"
    status = capture(tmp_path, out, api)
    rows = fs.read_rows(out / fs.DAILY, fs.DAILY_FIELDS)
    assert status["captured_contracts"] == 0 and not rows
    assert status["diagnostics"]["missing_contract_bar"] == 1
    ledger = fs.read_rows(out / fs.SHADOW, fs.SHADOW_FIELDS)
    assert ledger[0]["status"] == "unpriced" and ledger[0]["exit_reason"] == "signal_contract_bar_unavailable"
    api = FakeAPI(DAY)
    api.missing.add("NSE_EQ|INE123A01001")
    out = tmp_path / "out2"
    capture(tmp_path, out, api)
    rows = fs.read_rows(out / fs.DAILY, fs.DAILY_FIELDS)
    assert len(rows) == 1 and not rows[0]["spot_close"] and not rows[0]["basis"]
    ledger = fs.read_rows(out / fs.SHADOW, fs.SHADOW_FIELDS)
    assert ledger[0]["status"] == "unpriced" and ledger[0]["exit_reason"] == "signal_atr_unavailable"


def test_next_session_missing_no_delayed_entry():
    row = pending()
    later = date(2026, 12, 29)
    advance(row, bar(later), later)
    assert row["status"] == "unpriced" and row["exit_reason"] == "intervening_session_missing"
    assert not row["entry"] and not row["net"]


def test_missing_open_not_zero():
    row = pending()
    fs.advance(row, NEXT, {}, {}, session)
    assert row["status"] == "unpriced" and not row["entry"] and not row["net"]


def test_intraday_stop_target_ambiguity_stop_first():
    row = advance(pending(), bar(high=120, low=90))
    assert row["status"] == "closed" and row["exit"] == "95.0"
    assert row["exit_reason"] == "stop" and float(row["net"]) < float(row["gross"]) < 0


def test_short_gap_stop_and_cost_sell_date():
    row = advance(pending("short"), bar())
    assert row["status"] == "open"
    # Sell date is the first session; an adverse open gap is not the stop price.
    later = date(2026, 12, 29)
    advance(row, bar(later, open=110, high=112, low=108, close=111), later)
    assert row["exit_reason"] == "gap_stop" and row["exit"] == "110.0"
    expected = fut_charges_detail(110 * (1 + fs.SLIPPAGE), 100 * (1 - fs.SLIPPAGE), 10, NEXT)["total"]
    assert float(row["charges"]) == pytest.approx(expected)
    assert float(row["net"]) == pytest.approx(-100 - 210 * 10 * fs.SLIPPAGE - expected)


def test_bse_net_unavailable_and_expiry_exit():
    b = bar(NEXT, symbol="SENSEX", exchange="BSE", instrument_key="BSE_FO|5", expiry=NEXT.isoformat())
    row = fs.shadow_row(bar(DAY, symbol="SENSEX", exchange="BSE", instrument_key="BSE_FO|5"),
                        "B_breakout20", "test", "long", "daily_close", 5, None, 10)
    advance(row, b)
    assert row["status"] == "closed" and row["exit_reason"] == "expiry_close_no_roll"
    assert row["gross"] and row["slippage"] and not row["charges"] and not row["net"]
    assert row["cost_status"] == "bse_rate_unverified"


def test_expiry_or_symbol_mismatch_not_substituted():
    row = advance(pending(), bar())
    assert row["status"] == "open"
    later = date(2026, 12, 29)
    b = bar(later, instrument_key="NSE_FO|99")
    advance(row, b, later)
    assert row["status"] == "unpriced" and row["exit_reason"] == "held_contract_unavailable"
    assert not row["net"]


def test_qualified_session_only_and_calendar_unknown(tmp_path):
    api = FakeAPI(DAY)
    status = fs.run(api, tmp_path, tmp_path / "out", datetime.combine(DAY, time(21), fs.TZ),
                    lambda exchange, day: None if exchange == "BSE" else False)
    assert status["exchange_sessions"] == {"NSE": "closed", "BSE": "unknown"}
    assert status["expected_contracts"] == 0 and not api.calls
    with pytest.raises(ValueError):
        fs.run(api, tmp_path, tmp_path / "bad", datetime.combine(DAY, time(15), fs.TZ), session)


def test_missing_oi_and_duplicate_bar_validation():
    frame = pd.DataFrame([dict(ts=pd.Timestamp(DAY, tz=fs.TZ), open=100, high=102, low=90, close=101, volume=100, oi=0)])
    rows = fs.normalized_bars(frame, DAY, future=True)
    assert rows[DAY][2] is None
    duplicate = pd.concat([frame, frame.assign(close=102)], ignore_index=True)
    with pytest.raises(ValueError, match="conflicting"):
        fs.normalized_bars(duplicate, DAY, future=True)
    with pytest.raises(ValueError, match="future bar"):
        fs.normalized_bars(frame, DAY - timedelta(days=1), future=True)


def test_only_actual_strong_signal_and_one_frozen_candidate(tmp_path):
    sources(tmp_path)
    src, diagnostics = fs.strong_signals(tmp_path, DAY)
    assert src == {"ABC": DAY.isoformat() + "|ABC"}
    assert not diagnostics
    b = bar(DAY, symbol="ABC", instrument_key="NSE_FO|4")
    rows, _ = fs.source_rows(src, {"ABC": dict(b)}, {"NSE_FO|4": b}, {"ABC": 2.5})
    assert len(rows) == 1
    row = rows[0]
    assert row["family"] == fs.FAMILY and row["variant"] == fs.VARIANT
    assert row["direction"] == "long" and row["hold"] == "10" and row["stop_distance"] == "5.0"
    assert not row["target_r"] and not row["cost_filter_pass"]


def test_workflow_scope_and_shell_syntax():
    text = (Path(__file__).resolve().parents[1] / ".github/workflows/scan.yml").read_text()
    workflow = yaml.safe_load(text)
    shell = next(s["run"] for s in workflow["jobs"]["scan"]["steps"] if s.get("name", "").startswith("Scan every"))
    subprocess.run(["bash", "-n"], input=shell, text=True, check=True)
    guard = shell.index('"-ge 2030') if '"-ge 2030' in shell else shell.index("-ge 2030")
    assert guard < shell.index("python -m raking.futures_shadow") < shell.index("python scan_once.py;")
    assert '"$FUTURES_REPO_PRIVATE" = "true"' in shell
    assert "--private-storage-confirmed" in shell
    assert "timeout 480s env -u TELEGRAM_BOT_TOKEN -u TELEGRAM_CHAT_ID -u GH_TOKEN" in shell
    assert "git add data/futures_daily.csv.gz data/futures_shadow.csv.gz data/futures_shadow_status.json" in shell


def test_upstox_current_day_uses_documented_read_only_endpoint(monkeypatch):
    from raking.upstox import Upstox
    api = Upstox("fixture")
    seen = []
    def payload(path):
        seen.append(path)
        return {"data": {"candles": [["2026-12-24T00:00:00+05:30", 100, 105, 95, 101, 500, 10]]}}
    monkeypatch.setattr(api, "_get", payload)
    frame = api.daily_today("NSE_FO|1")
    assert seen == ["/v3/historical-candle/intraday/NSE_FO%7C1/days/1"]
    assert frame.iloc[0]["oi"] == 10


def test_cli_requires_explicit_private_storage(monkeypatch, tmp_path):
    import sys
    monkeypatch.setattr(sys, "argv", ["futures_shadow", "--output-dir", str(tmp_path)])
    def forbidden():
        raise AssertionError("must not initialize data client")
    monkeypatch.setattr(fs, "Upstox", forbidden)
    assert fs.main() == 1
    assert not list(tmp_path.iterdir())


def test_source_stale_swing_is_not_a_zero_signal_result(tmp_path):
    sources(tmp_path, DAY)
    rows, status = fs.strong_signals(tmp_path, NEXT)
    assert not rows
    assert status["swing_source_not_current"] == 1


def test_stt_date_for_long_and_short_across_rate_change():
    entry_day, exit_day = date(2026, 3, 31), date(2026, 4, 1)
    b = bar(exit_day)
    for direction in ("long", "short"):
        row = pending(direction, entry="100", lot="10", entry_day=entry_day.isoformat())
        fs.close_trade(row, b, 110, "time_close")
        buy, sell, sell_day = (100, 110, exit_day) if direction == "long" else (110, 100, entry_day)
        expected = fut_charges_detail(buy*(1+fs.SLIPPAGE), sell*(1-fs.SLIPPAGE), 10, sell_day)["total"]
        assert float(row["charges"]) == pytest.approx(expected)


def test_pending_is_pinned_to_signal_contract_not_new_near():
    row = pending()
    other = bar(NEXT, instrument_key="NSE_FO|99")
    fs.advance(row, NEXT, {"NIFTY": other}, {"NSE_FO|99": other}, session)
    assert row["status"] == "unpriced" and row["exit_reason"] == "next_open_unavailable"


def test_no_stock_expiry_entry_or_assumed_physical_exit():
    b = bar(NEXT, symbol="ABC", expiry=NEXT.isoformat())
    row = fs.shadow_row(bar(DAY, symbol="ABC"), "source", "test", "long", "x", 5, None, 5)
    advance(row, b)
    assert row["exit_reason"] == "stock_expiry_entry_excluded" and not row["net"]
    row = fs.shadow_row(bar(DAY, symbol="ABC"), "source", "test", "long", "x", 5, None, 5)
    earlier = bar(NEXT, symbol="ABC", expiry="2026-12-29")
    advance(row, earlier)
    assert row["exit_reason"] == "pre_expiry_close_no_roll" and row["net"]
    # An unknown forward calendar prevents the pre-expiry model; if the
    # position survives into expiry without a verified close, do not price it.
    row = fs.shadow_row(bar(DAY, symbol="ABC"), "source", "test", "long", "x", 5, None, 5)
    later = date(2026, 12, 29)
    advance(row, earlier, cal=lambda exchange, day: None if day == later else session(exchange, day))
    assert row["status"] == "open"
    advance(row, bar(later, symbol="ABC", expiry=later.isoformat()), later)
    assert row["exit_reason"] == "physical_expiry_exit_not_verified" and not row["net"]


def test_strong_on_expiry_selects_next_actual_contract(tmp_path):
    sources(tmp_path)
    state = json.loads((tmp_path / "pullback_signals.json").read_text())
    state["pending"][1]["rsi2"] = 1.0
    (tmp_path / "pullback_signals.json").write_text(json.dumps(state))
    output = tmp_path / "out"
    capture(tmp_path, output, FakeAPI(DAY))
    rows = fs.read_rows(output / fs.DAILY, fs.DAILY_FIELDS)
    assert [(r["symbol"], r["instrument_key"]) for r in rows] == [("ABC", "NSE_FO|4"), ("XYZ", "NSE_FO|6")]
    ledger = fs.read_rows(output / fs.SHADOW, fs.SHADOW_FIELDS)
    assert {r["signal_contract"] for r in ledger} == {"NSE_FO|4", "NSE_FO|6"}


def test_open_position_collected_without_new_signal(tmp_path):
    sources(tmp_path)
    first, second = tmp_path / "first", tmp_path / "second"
    capture(tmp_path, first, FakeAPI(DAY))
    # No fresh Strong source today, but pending contract needs its observed open.
    sources(first, DAY)
    result = capture(first, second, FakeAPI(NEXT), NEXT)
    assert result["diagnostics"]["swing_source_not_current"] == 1
    rows = fs.read_rows(second / fs.DAILY, fs.DAILY_FIELDS)
    assert len(rows) == 2 and rows[-1]["role"] == "held"
    ledger = fs.read_rows(second / fs.SHADOW, fs.SHADOW_FIELDS)
    assert len(ledger) == 1 and ledger[0]["entry_day"] == NEXT.isoformat()


def test_one_actual_strong_trade_holds_ten_confirmed_sessions():
    b = bar(DAY, symbol="ABC", expiry="2027-01-28", instrument_key="NSE_FO|4")
    row = fs.shadow_row(b, fs.FAMILY, fs.VARIANT, "long", "2026-12-24|ABC", 10, None, 10, 5)
    days = [d.date() for d in pd.bdate_range(NEXT, "2027-01-15") if session("NSE", d.date())][:10]
    for i, d in enumerate(days, 1):
        observed = bar(d, symbol="ABC", expiry="2027-01-28", instrument_key="NSE_FO|4")
        advance(row, observed, d)
        assert row["days"] == str(i)
        assert row["status"] == ("open" if i < 10 else "closed")
    assert row["exit_reason"] == "time_close" and row["exit_day"] == days[-1].isoformat()
    assert row["entry_day"] == days[0].isoformat() and row["net"]
