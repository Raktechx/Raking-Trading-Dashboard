from datetime import date

import pandas as pd
import pytest

from raking.contracts import (
    ContractDataError,
    contract_lot_size,
    crosscheck_lot_history,
    option_contract_lot_size,
    validated_option_expiry,
)
from raking import data, config, live
from raking.upstox import Upstox


class ContractLiveFake(Upstox):
    def __init__(self, with_provider=True, option_records=None):
        self.with_provider = with_provider
        self.option_records = option_records or []

    def spec(self, idx):
        return config.INDICES["SENSEX"]

    def intraday(self, key, minutes=5):
        ts = pd.Timestamp("2026-12-22 10:50", tz=config.TZ)
        return pd.DataFrame([{
            "ts": ts,
            "open": 84000.0,
            "high": 84100.0,
            "low": 83900.0,
            "close": 84050.0,
            "volume": 1000.0,
            "oi": 1000,
        }])

    def historical(self, key, start, end, minutes=5):
        return self.intraday(key, minutes)

    def near_future(self, idx, on):
        return {
            "instrument_key": "SENSEX_FUT",
            "trading_symbol": "SENSEX",
            "lot_size": 25,
        }

    def listed_option_expiries(self, idx):
        return [date(2027, 1, 7)]

    def listed_option_keys(self, idx, expiry):
        return {(84000.0, "CE"): "SENSEX_OPTION"}

class ContractLotProviderFake(ContractLiveFake):
    def listed_option_lots(self, idx, expiry):
        return self.option_records


class MissingLotProviderFake(ContractLiveFake):
    def listed_option_lots(self, idx, expiry):
        raise ContractDataError("option lot provider unavailable")


def test_contract_lot_size_uses_dated_future_record():
    record = {"instrument_key": "SENSEX_FUT", "trading_symbol": "SENSEX", "lot_size": 25}
    assert contract_lot_size("SENSEX", date(2026, 12, 22), record) == 25


@pytest.mark.parametrize("record", [
    None,
    {},
    {"instrument_key": "SENSEX_FUT", "lot_size": 0},
    {"instrument_key": "SENSEX_FUT", "lot_size": "unknown"},
])
def test_contract_lot_size_fails_closed(record):
    with pytest.raises(ContractDataError):
        contract_lot_size("SENSEX", date(2026, 12, 22), record)


@pytest.mark.parametrize("raw", [True, 25.0, 25.5, "-25", "25.0"])
def test_contract_lot_size_rejects_non_integer_values(raw):
    record = {"instrument_key": "SENSEX_FUT", "lot_size": raw}
    with pytest.raises(ContractDataError):
        contract_lot_size("SENSEX", date(2026, 12, 22), record)


def test_option_expiry_must_belong_to_index_contract_list():
    expiries = [date(2026, 12, 24), date(2026, 12, 31)]
    assert validated_option_expiry(
        "SENSEX", date(2026, 12, 22), expiries, date(2026, 12, 24)
    ) == date(2026, 12, 24)
    with pytest.raises(ContractDataError):
        validated_option_expiry(
            "SENSEX", date(2026, 12, 22), expiries, date(2026, 12, 23)
        )


def test_option_contract_lot_and_expiry_match():
    record = {
        "instrument_key": "SENSEX_OPTION",
        "expiry_date": date(2026, 12, 24),
        "lot_size": 25,
    }
    assert option_contract_lot_size(
        "SENSEX", date(2026, 12, 22), date(2026, 12, 24), record
    ) == 25


@pytest.mark.parametrize("raw", [True, 25.0, 25.5, "unknown"])
def test_option_contract_lot_rejects_invalid_types(raw):
    record = {
        "instrument_key": "SENSEX_OPTION",
        "expiry_date": date(2026, 12, 24),
        "lot_size": raw,
    }
    with pytest.raises(ContractDataError):
        option_contract_lot_size(
            "SENSEX", date(2026, 12, 22), date(2026, 12, 24), record
        )


def test_option_contract_expiry_mismatch_fails():
    record = {
        "instrument_key": "SENSEX_OPTION",
        "expiry_date": date(2026, 12, 31),
        "lot_size": 25,
    }
    with pytest.raises(ContractDataError):
        option_contract_lot_size(
            "SENSEX", date(2026, 12, 22), date(2026, 12, 24), record
        )


def test_lot_history_crosscheck_accepts_expiry_lot():
    assert crosscheck_lot_history(
        "SENSEX", date(2026, 12, 31), 20, 20
    ) == 20
    assert crosscheck_lot_history(
        "SENSEX", date(2027, 1, 7), 25, 25
    ) == 25


def test_lot_history_crosscheck_rejects_mismatch():
    with pytest.raises(ContractDataError):
        crosscheck_lot_history(
            "SENSEX", date(2027, 1, 7), 20, 25
        )


def test_lot_history_crosscheck_rejects_unknown_history():
    with pytest.raises(ContractDataError):
        crosscheck_lot_history(
            "SENSEX", date(2027, 1, 7), 20, None
        )


def test_live_day_fails_when_option_lot_provider_is_missing(monkeypatch):
    monkeypatch.setattr(
        pd.Timestamp,
        "now",
        classmethod(lambda cls, tz=None: pd.Timestamp("2026-12-22 11:00", tz=tz)),
    )
    with pytest.raises(ContractDataError):
        data.live_day(
            MissingLotProviderFake(),
            "SENSEX",
            date(2026, 12, 22),
        )


def test_live_day_fails_when_option_contract_records_are_empty(monkeypatch):
    monkeypatch.setattr(
        pd.Timestamp,
        "now",
        classmethod(lambda cls, tz=None: pd.Timestamp("2026-12-22 11:00", tz=tz)),
    )
    with pytest.raises(ContractDataError):
        data.live_day(
            ContractLotProviderFake(option_records=[]),
            "SENSEX",
            date(2026, 12, 22),
        )


def test_scan_records_fail_closed_live_day_error_without_crashing(monkeypatch):
    monkeypatch.setattr(
        pd.Timestamp,
        "now",
        classmethod(lambda cls, tz=None: pd.Timestamp("2026-12-22 11:00", tz=tz)),
    )
    status = {}
    days = {}

    live._load(
        MissingLotProviderFake(),
        "SENSEX",
        date(2026, 12, 22),
        False,
        status,
        days,
    )

    assert status["SENSEX"].startswith("Error: option lot provider unavailable")
    assert "SENSEX" not in days
