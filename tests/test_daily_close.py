"""Daily close is a pure safe message, never a Telegram test send."""
from copy import deepcopy

import scan_once
from raking.daily_close import format_daily_close
from raking.paper_ledger import build_paper_ledger

DAY = "2026-12-23"


def record(key, **updates):
    row = {"id": key, "index": "NIFTY", "group": "INDEX", "day": DAY,
           "signal_time": "09:35", "side": "CE", "result": "TP", "exit_time": "10:00",
           "expiry": "2026-12-31", "opt_entry": 100, "opt_exit": 120, "opt_sl": 90,
           "lot_size": 65, "grade": "A", "score": 82, "r": 2.0}
    row.update(updates)
    return row


def test_actual_d1_modeled_net_separate_counterfactual_and_safe_reason():
    options = {
        "a": record("a"),
        "b": record("b", result="SL", opt_exit=90, r=-1, blocked=True,
                    block_reason="grade C <token-secret-should-not-appear>"),
    }
    before = deepcopy(options)
    ledger = build_paper_ledger({"a": options["a"]})
    net = ledger["a"]["net_pnl"]
    text = format_daily_close(options, DAY)
    assert options == before
    assert "Recorded option signals: 2 known (1 unblocked, 1 blocked, 0 unknown classification)" in text
    assert "Blocked reasons: grade filter: 1" in text
    assert "Unblocked modeled net: unavailable" in text
    assert "Blocked counterfactual modeled net: unavailable" in text  # suspect reason fails public projection
    assert "token-secret" not in text and "Raking" not in text
    safe = {"a": options["a"], "b": record("b", result="SL", opt_exit=90, blocked=True, block_reason="grade C")}
    # The strict projection intentionally rejects credential-like text; the
    # entire options net is unavailable above, not just the blocked cohort.
    message = format_daily_close(safe, DAY)
    blocked_net = build_paper_ledger(safe)["b"]["net_pnl"]
    assert f"Unblocked modeled net: ₹{net:+,.2f}" in message
    assert f"Blocked counterfactual modeled net: ₹{blocked_net:+,.2f}" in message


def test_missing_net_unavailable_not_partial_sum():
    rows = {"a": record("a"), "b": record("b", opt_exit=None)}
    text = format_daily_close(rows, DAY)
    assert "Unblocked modeled net: unavailable" in text
    assert "2 dated closures, 1 with modeled net, 1 missing net" in text


def test_unknown_group_does_not_imply_zero_of_unblocked_money():
    text = format_daily_close({"a": record("a", group=None)}, DAY)
    assert "Recorded option signals: 1" in text
    assert "Unblocked modeled net: unavailable" in text


def test_missing_source_empty_and_legacy_subset_distinct():
    assert "Option signals: unavailable" in format_daily_close(None, DAY)
    assert "Unblocked modeled net: ₹+0.00" in format_daily_close({}, DAY)
    assert "Blocked counterfactual modeled net: unavailable" in format_daily_close({}, DAY, all_options_supplied=False)
    assert "all-signal/blocked counts unavailable" in format_daily_close({}, DAY, all_options_supplied=False)


def test_undated_and_invalid_rows_retain_known_count_but_no_total():
    text = format_daily_close({"a": record("a"), "b": {"day": "invalid"}, "c": 42}, DAY)
    assert "Recorded option signals: 1 known" in text
    assert "Undated/invalid option records outside count: 2" in text
    assert "Unblocked modeled net: unavailable" in text
    assert "invalid report date" in format_daily_close({}, "invalid")


def test_swing_source_independent_and_unverified_equity_costs():
    swing = {"pending": [], "open": [], "closed": [{"sym": "XYZ", "signal": "2026-12-21",
        "entry_date": "2026-12-22", "exit_date": DAY, "entry": 100, "exit": 110, "sl": 90}]}
    text = format_daily_close({"invalid": 42}, DAY, swing=swing)
    assert "Swing equity: 0 dated unblocked records; 1 dated closures. Net unavailable" in text
    assert "Unblocked modeled net: unavailable" in text
    text = format_daily_close({"a": record("a")}, DAY, swing={"invalid": True})
    assert "Unblocked modeled net: ₹" in text
    assert "Swing equity records unavailable" in text


def test_scan_wrapper_catches_formatter_failure(monkeypatch):
    from raking import daily_close
    def fail(*args, **kwargs):
        raise RuntimeError("token=never-print-this")
    monkeypatch.setattr(daily_close, "format_daily_close", fail)
    assert scan_once.eod_text({}, DAY, {}) == "MARKET CLOSE REPORT\nRecorded summary unavailable."
