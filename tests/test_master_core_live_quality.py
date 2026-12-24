"""Offline integration tests of existing scanner orchestration, without broker or alerts."""
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest

from raking import config, live, store
from raking.upstox import UpstoxError

DAY = "2026-12-22"
TODAY = date.fromisoformat(DAY)
NOW = pd.Timestamp(f"{DAY} 10:00", tz=config.TZ).to_pydatetime()


def row(symbol="NIFTY", **kw):
    result = dict(id=f"{DAY}|{symbol}", day=DAY, index=symbol, signal_time="09:55", side="CE",
                  strike=26000, expiry="2026-12-31", option=f"{symbol} 26000 CE", lot_size=65,
                  entry=26000, risk_pts=10, sl=25990, tp=26040, orb_low=25985, orb_high=26000,
                  opt_entry=100, opt_sl=90, opt_tp=140, score=90, grade="A", reasons=["fixture"],
                  result="OPEN", opt_exit=None)
    result.update(kw)
    return result


def day_fixture():
    ts = pd.date_range(f"{DAY} 09:15", periods=9, freq="5min", tz=config.TZ)
    fut = pd.DataFrame(dict(ts=ts, bar_close=ts + pd.Timedelta(minutes=5), day=TODAY,
                            open=25990., close=26000., high=26005., low=25985.,
                            volume=150., vol_avg=100., vwap=25995., ema_f=25995., ema_s=25990.))
    return SimpleNamespace(fut=fut, opts={(26000, "CE"): fut})


def evidence(d):
    return {"row": d.fut.iloc[-1], **{side: dict(trend=True, atm_buildup=True, writing=True,
            breakout=True, volume=True, oi={"atm": 26000}) for side in ("CE", "PE")}}


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "STORE", tmp_path / "store.json")
    monkeypatch.setattr(store, "LOG_XLSX", tmp_path / "log.xlsx")
    monkeypatch.setattr(store, "DEMO_STORE", tmp_path / "demo.json")
    monkeypatch.setattr(store, "DEMO_XLSX", tmp_path / "demo.xlsx")
    monkeypatch.setattr(live, "now_ist", lambda: NOW)
    monkeypatch.setattr(live, "_fresh", lambda _: True)
    monkeypatch.setattr(live.holidays, "closed", lambda *_: False)
    monkeypatch.setattr(live.holidays, "calendar_sessions_map", lambda *_: {})
    transport = Mock(side_effect=AssertionError("External alert prohibited"))
    monkeypatch.setattr(live.notify, "send", transport)
    monkeypatch.setattr(live.notify, "signal_alert", transport)
    monkeypatch.setattr(live.notify, "result_alert", transport)
    monkeypatch.setattr(live, "Upstox", Mock(side_effect=AssertionError("External broker prohibited")))
    return transport


def test_load_isolates_errors_and_delayed_data(monkeypatch, isolated):
    errors = [None, UpstoxError("offline fixture"), ValueError("bad fixture"), day_fixture()]
    provider = Mock(side_effect=errors)
    monkeypatch.setattr(live.data, "live_day", provider)
    days, status = {}, {}
    for symbol in ("NIFTY", "SENSEX", "BANKNIFTY", "RELIANCE"):
        live._load(object(), symbol, TODAY, False, status, days)
    assert "No candles" in status["NIFTY"]
    assert status["SENSEX"] == "offline fixture"
    assert status["BANKNIFTY"] == "Error: bad fixture"
    assert days["RELIANCE"].fut.shape[0] == 9
    live._load(object(), "CLOSED", TODAY, False, status, days, session_windows=(), calendar_checked=True)
    assert status["CLOSED"] == live.holidays.EXCHANGE_CLOSED_STATUS
    assert provider.call_count == 4
    isolated.assert_not_called()


def test_scanner_stock_pipeline_and_fixed_result(monkeypatch, isolated):
    d = day_fixture()
    api = Mock()
    api.option_chain.return_value = None
    api.listed_option_keys.return_value = {(26000, "CE"): "fixture"}
    api.spec.return_value = {"spot_key": "fixture"}
    monkeypatch.setattr(live.data, "live_day", lambda *_a, **_kw: d)
    monkeypatch.setattr(live.data, "daily_bars", lambda *_: None)
    monkeypatch.setattr(live, "daily_atr", lambda _: 100)
    monkeypatch.setattr(live.data, "daily_closes", lambda *_: [100.0] * 50)
    monkeypatch.setattr(live.data, "stock_orbs", lambda *_: {})
    monkeypatch.setattr(live.data, "stock_candidates", lambda *_: [{"symbol": "RELIANCE", "side": "CE"},
                                                                  {"symbol": "EXCLUDED", "side": "CE"}])
    monkeypatch.setitem(config.STOCKS, "enabled", True)
    monkeypatch.setitem(config.STOCKS, "whitelist", ["RELIANCE"])
    monkeypatch.setitem(config.STOCKS, "min_rel_strength", None)
    monkeypatch.setitem(config.STOCKS, "min_risk_pct", 0)
    monkeypatch.setitem(config.STOCKS, "min_score", 0)
    monkeypatch.setitem(config.STOCKS, "need_nifty_trend", False)
    monkeypatch.setitem(config.STOCKS, "sides", ["CE"])
    monkeypatch.setitem(config.STRATEGY, "min_or_width_atr", 0.1)
    monkeypatch.setattr(live.quality, "bias", lambda _: 1)
    monkeypatch.setattr(live.quality, "vix", lambda _: 18)
    monkeypatch.setattr(live.quality, "score", lambda *_: {"score": 90, "grade": "A"})
    monkeypatch.setattr(live.quality, "passes", lambda *_: True)
    monkeypatch.setattr(live, "evaluate", lambda *_a, **_kw: evidence(d))
    monkeypatch.setattr(live, "orb_levels", lambda _: (26000, 25985))
    def trades(_date, days, *_a, **_kw):
        return ([row("RELIANCE")] if "RELIANCE" in days else [row()],
                {k: evidence(d) for k in days})
    monkeypatch.setattr(live, "day_trades", trades)
    # The fixed stored premium converts a misleading underlying TP to TIME.
    monkeypatch.setattr(live, "simulate", lambda *_: {"result": "TP", "opt_exit": 97, "r": 4,
                                                      "exit_time": "10:00", "_exit_ts": 123})
    monkeypatch.setattr(live, "simulate_option", Mock(side_effect=ValueError("shadow failure")))
    out = live.scan(api=api, send_alerts=False)
    assert out["candidates"] == ["RELIANCE"]
    assert out["top_stocks"][0]["rules"] == 3
    assert "1 fully checked" in out["status"]["STOCKS"]
    assert out["charts"]["NIFTY"].shape[0] == 9
    assert "CE" in out["checks"]["NIFTY"]
    saved = store.load()
    assert saved[row()["id"]]["result"] == "TIME"
    assert saved[row()["id"]]["r"] == -0.3
    assert saved[row()["id"]]["exit_by"] == "5-min candle"
    assert "_exit_ts" not in saved[row()["id"]]
    assert saved[row("RELIANCE")["id"]]["group"] == "STOCK"
    assert saved[row("RELIANCE")["id"]]["tier"]
    isolated.assert_not_called()


def test_fast_exits_includes_blocked_but_does_not_deliver(monkeypatch, isolated):
    rows = [row(opt_key="a"), row("RELIANCE", opt_key="b", blocked=True),
            row("SENSEX", opt_key="c"), row("BANKNIFTY")]
    store.save({r["id"]: r for r in rows})
    monkeypatch.setattr(live.holidays, "closed", lambda exchange, _: exchange == "BSE")
    api = Mock()
    api.listed_option_keys.return_value = {(26000, "CE"): "d"}
    api.quotes.return_value = {k: {"last_price": v} for k, v in {"a": 145, "b": 89, "d": 110}.items()}
    closed = live.fast_exits(api=api, send_alerts=False)
    assert {r["id"]: r["result"] for r in closed} == {rows[0]["id"]: "TP", rows[1]["id"]: "SL"}
    api.quotes.assert_called_once()
    assert set(api.quotes.call_args.args[0]) == {"a", "b", "d"}
    saved = store.load()
    assert saved[rows[2]["id"]]["result"] == "OPEN" and "ltp" not in saved[rows[2]["id"]]
    assert saved[rows[3]["id"]]["ltp"] == 110
    isolated.assert_not_called()


@pytest.mark.parametrize("field,value,reason", [
    ("prev_day_pct", 10., "yesterday"), ("vs50_pct", 50., "50-day"),
    ("rv20", 2., "volatility"), ("nifty_or", -1, "opening range")])
def test_context_blocks_are_specific(monkeypatch, field, value, reason):
    for k,v in (("max_prev_day_pct",3),("max_vs50_pct",20),("max_rv20",.5),("block_nifty_or_against",True)):
        monkeypatch.setitem(config.STOCKS,k,v)
    assert reason in live.context_block({field:value})
    assert live.context_block({}) is None


def test_carry_quotes_and_expiry_do_not_modify_base_result(isolated):
    d = day_fixture()
    d.fut.loc[:, "open"] = 26000.
    d.fut.loc[:, "low"] = 25999.
    d.fut.loc[:, "high"] = 26001.
    d.fut.loc[d.fut.index[-1], "bar_close"] = pd.Timestamp(f"{DAY} 15:15", tz=config.TZ)
    d.opts = {}  # Missing historical option price: permitted quote fallback only
    base = row("RELIANCE", day="2026-12-21", result="TIME", opt_exit=95, h2_result="OPEN",
               h2_day=1, h2_last="2026-12-21", t_result="OPEN", t_day=0, t_last="2026-12-21",
               opt_key="fixture-opt", itm_key="fixture-itm", itm_premium=110)
    expired = row("BANKNIFTY", day="2026-12-20", expiry="2026-12-21", result="TIME",
                  h2_result="OPEN", t_result="OPEN")
    missing = row("SENSEX", day="2026-12-21", result="TIME", h2_result="OPEN", t_result="OPEN")
    saved = {r["id"]: r for r in (base, expired, missing)}
    api = Mock()
    api.quotes.return_value = {"fixture-opt": {"last_price": 105}, "fixture-itm": {"last_price": 115}}
    live._hold2_carry(api, saved, DAY, TODAY, {"RELIANCE": d})
    live._tier_carry(api, saved, DAY, TODAY, {"RELIANCE": d})
    assert base["h2_result"] == "TIME" and base["h2_opt_exit"] == 105
    assert base["t_result"] == "TIME" and base["t_src"] == "quote" and base["t_opt_exit"] == 115
    assert base["result"] == "TIME" and base["opt_exit"] == 95
    assert expired["h2_result"] == expired["t_result"] == "EXPIRED"
    assert missing["t_day"] == missing["h2_day"] == 1
    live._hold2_carry(api, saved, DAY, TODAY, {})
    live._tier_carry(api, saved, DAY, TODAY, {})
    assert missing["t_day"] == missing["h2_day"] == 1
    isolated.assert_not_called()


@pytest.mark.parametrize("error", [UpstoxError("provider unavailable"), ValueError("broken data")])
def test_scan_stock_candidate_error_does_not_stop_state_save(monkeypatch, isolated, error):
    monkeypatch.setitem(config.STOCKS, "enabled", True)
    monkeypatch.setattr(live.data, "live_day", lambda *_: None)
    monkeypatch.setattr(live.data, "stock_orbs", Mock(side_effect=error))
    out = live.scan(api=Mock(), send_alerts=False)
    assert out["signals"] == {}
    assert str(error) in out["status"]["STOCKS"]
    assert store.STORE.is_file()
    isolated.assert_not_called()


def test_demo_scan_never_broker_even_with_alert_request(monkeypatch, isolated):
    monkeypatch.setattr(live.demo, "live_day", Mock(return_value=None))
    result = live.scan(send_alerts=True, demo_mode=True)
    assert result["signals"] == {}
    assert not store.STORE.exists()
    assert store.DEMO_STORE.exists()
    assert all("No candles" in status for status in result["status"].values())
    isolated.assert_not_called()


@pytest.mark.parametrize("rule,expected", [
    ("against", "against Nifty trend"), ("side", "off in settings"),
    ("relative", "weak vs Nifty"), ("context", "yesterday"),
    ("late_entry", "afternoon stock entries"), ("chasing", "chasing"),
    ("tight", "SL too tight"), ("score", "not top grade"),
    ("risk_day", "daily loss limit"), ("open_cap", "already open"),
])
def test_store_block_reasons_recorded_never_alerted(monkeypatch, isolated, rule, expected):
    d = day_fixture()
    api = Mock()
    api.option_chain.return_value = None
    api.listed_option_keys.return_value = {}
    api.spec.return_value = {"spot_key": "fixture"}
    monkeypatch.setattr(live.data, "daily_closes", lambda *_: [100.]*50)
    monkeypatch.setattr(live.quality, "score", lambda *_: {"grade": "A", "score": 90})
    for key,value in {"need_nifty_trend":False,"sides":["CE"],"min_rel_strength":None,
                      "max_prev_day_pct":None,"max_vs50_pct":None,"max_rv20":None,
                      "block_nifty_or_against":False,"last_entry":"13:30","min_risk_pct":0,
                      "max_risk_pct":1,"min_score":0}.items():
        monkeypatch.setitem(config.STOCKS,key,value)
    monkeypatch.setitem(config.STRATEGY, "max_trades_per_index", 5)
    rec = row("RELIANCE")
    ctx = {"market":{"NIFTY":1},"vix":18,"nifty_dd":d.fut}
    saved = {}
    if rule == "against":
        monkeypatch.setitem(config.STOCKS,"need_nifty_trend",True)
        ctx["market"]["NIFTY"] = -1
    elif rule == "side":
        monkeypatch.setitem(config.STOCKS,"sides",["PE"])
    elif rule == "relative":
        monkeypatch.setitem(config.STOCKS,"min_rel_strength",10)
    elif rule == "context":
        monkeypatch.setitem(config.STOCKS,"max_prev_day_pct",3)
        monkeypatch.setattr(live.data,"daily_closes",lambda *_:[100.]*49+[110.])
    elif rule == "late_entry":
        rec["signal_time"] = "14:00"
    elif rule == "chasing":
        rec["risk_pts"] = 1000
    elif rule == "tight":
        monkeypatch.setitem(config.STOCKS,"min_risk_pct",.5)
    elif rule == "score":
        monkeypatch.setitem(config.STOCKS,"min_score",99)
    elif rule == "risk_day":
        monkeypatch.setitem(config.STRATEGY,"daily_loss_limit_r",1)
        loss = row("NIFTY",result="SL",r=-1)
        saved[loss["id"]] = loss
    elif rule == "open_cap":
        monkeypatch.setitem(config.STRATEGY,"max_open_trades",1)
        op = row("NIFTY",result="OPEN")
        saved[op["id"]] = op
    live._store_new([rec],saved,DAY,"STOCK",5,api,False,True,{"RELIANCE":d},ctx)
    stored = saved[rec["id"]]
    assert stored["blocked"] is True
    assert expected in stored["block_reason"]
    assert stored["result"] == "OPEN" and stored["opt_exit"] is None
    isolated.assert_not_called()


def test_provider_data_failure_still_blocks_uncertain_quality(monkeypatch, isolated):
    api = Mock()
    api.option_chain.side_effect = UpstoxError("unavailable")
    api.listed_option_keys.side_effect = UpstoxError("unavailable")
    api.spec.side_effect = UpstoxError("unavailable")
    monkeypatch.setattr(live.quality, "vix", Mock(side_effect=UpstoxError("unavailable")))
    monkeypatch.setattr(live.quality, "passes", lambda *_: False)
    monkeypatch.setitem(config.STOCKS,"need_nifty_trend",False)
    monkeypatch.setitem(config.STOCKS,"min_rel_strength",None)
    monkeypatch.setitem(config.STOCKS,"sides",["CE"])
    rec = row("RELIANCE", score=None, grade=None)
    saved = {}
    live._store_new([rec],saved,DAY,"STOCK",5,api,False,True,{}, {})
    assert saved[rec["id"]]["blocked"]
    assert saved[rec["id"]]["rel_strength"] is None
    assert saved[rec["id"]]["prev_day_pct"] is None
    assert "opt_key" not in saved[rec["id"]]
    isolated.assert_not_called()


def test_option_chain_delta_and_itm_metadata_are_preserved(monkeypatch, isolated):
    d = day_fixture()
    api = Mock()
    api.option_chain.return_value = [{"fixture": True}]
    api.listed_option_keys.return_value = {(26000,"CE"):"atm-fixture",(25900,"CE"):"itm-fixture"}
    api.spec.return_value = {"spot_key": "fixture"}
    monkeypatch.setattr(live,"chain_delta",lambda *_:.55)
    monkeypatch.setattr(live.tier,"itm_strike",lambda *_:(25900,150))
    monkeypatch.setattr(live.quality,"score",lambda *_:{"score":90,"grade":"A"})
    monkeypatch.setattr(live.data,"daily_closes",lambda *_: [100.]*50)
    rec = row("RELIANCE")
    saved = {}
    live._store_new([rec], saved, DAY, "STOCK", 5, api,False,False,{"RELIANCE":d},
                    {"vix":18,"market":{"NIFTY":1},"nifty_dd":d.fut})
    result = saved[rec["id"]]
    assert result["delta"] == .55 and result["itm_strike"] == 25900
    assert result["opt_key"] == "atm-fixture" and result["itm_key"] == "itm-fixture"
    assert result["itm_premium"] == 150
    isolated.assert_not_called()
