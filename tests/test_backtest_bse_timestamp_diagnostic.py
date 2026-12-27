"""Offline bounded BSE probe contract and privacy checks."""
import json
from datetime import date
import unittest
from unittest.mock import patch

from raking import backtest_bse_timestamp_diagnostic as d
from raking.backtest_download_provider import Provider, ProviderError


def row(side, i, strike=70000):
    return dict(instrument_type=side, segment="BSE_FO", expiry="2026-12-22",
                instrument_key=f"BSE_FO|{i}|22-12-2026",
                trading_symbol=f"SENSEX {strike} {side}", lot_size=20, strike_price=strike,
                underlying_key="BSE_INDEX|SENSEX", tick_size=5)


class Fake(Provider):
    calls = []
    expiries = [date(2026,12,22),date(2026,12,15)]
    catalog = [row("CE",1),row("CE",2,70100),row("PE",3,70100)]
    unavailable = False

    def __init__(self, token):
        self.today=date(2026,12,27)

    def _get_expiries(self,key):
        self.calls.append(("expiries",key))
        return self.expiries

    def _expired_contract_catalog(self,endpoint,key,expiry):
        self.calls.append(("catalog",endpoint,key,expiry))
        return self.catalog

    def _api_data(self,path):
        self.calls.append(("candles",path))
        if self.unavailable:
            raise ProviderError("instrument_unavailable",fatal=False)
        return {"candles":[["2026-12-22T09:15:00+05:30",111,222,100,150,55,12]]}


class Store:
    def __init__(self):
        self.checks=0
        self.universe={"universe":[{"symbol":"SENSEX","key":"BSE_INDEX|SENSEX",
                                   "kind":"index","universe_basis":"explicit_index_set"}]}
        self.marker=True

    def require_marker(self, *, same_run=False):
        assert same_run
        self.checks+=1
        if not self.marker:
            raise ValueError("marker missing")

    def read_json(self,path):
        assert path==d.UNIVERSE_PATH
        return self.universe


class TestBSE(unittest.TestCase):
    def setUp(self):
        Fake.calls=[]
        Fake.expiries=[date(2026,12,22),date(2026,12,15)]
        Fake.catalog=[row("CE",1),row("CE",2,70100),row("PE",3,70100)]
        Fake.unavailable=False
        self.s=Store()
        self.p=patch.object(d,"BASE_UNIVERSE",d.stable(self.s.universe["universe"]))
        self.p.start()
        self.addCleanup(self.p.stop)

    def run_fixture(self):
        return d.run_probe(self.s,Fake,"dummy")

    def test_bounded_and_redacted(self):
        r=self.run_fixture()
        self.assertEqual([a[0] for a in Fake.calls],["expiries","catalog","candles","candles"])
        self.assertEqual(Fake.calls[1][-1],date(2026,12,22))
        self.assertIn("BSE_FO%7C2%7C22-12-2026/day/2026-12-22/2026-11-25",Fake.calls[2][1])
        self.assertEqual([p["side"] for p in r["probes"]],["CE","PE"])
        self.assertEqual(r["probes"][0]["patterns"][0]["ist_clock_seconds"],33300)
        self.assertEqual(r["valid_ce"],2)
        self.assertEqual(self.s.checks,2)
        output=json.dumps(r)
        for raw in ("BSE_FO","BSE_INDEX","2026-12-22","70100","dummy","111","222"):
            self.assertNotIn(raw,output)

    def test_empty_expiries(self):
        Fake.expiries=[]
        r=self.run_fixture()
        self.assertEqual(r["probes"],[])
        self.assertEqual(len(Fake.calls),1)

    def test_same_day_not_used(self):
        Fake.expiries=[date(2026,12,27)]
        self.assertEqual(self.run_fixture()["expiry_count"],0)

    def test_no_valid_catalog(self):
        Fake.catalog=[dict(row("CE",1),segment="NSE_FO")]
        r=self.run_fixture()
        self.assertEqual((r["invalid_contract_count"],len(r["probes"])),(1,0))
        self.assertEqual(len(Fake.calls),2)

    def test_conflicting_contract_identity_fails_before_candles(self):
        Fake.catalog=[row("CE",1),row("CE",1,70100)]
        with self.assertRaises(ValueError):self.run_fixture()
        self.assertEqual(len(Fake.calls),2)

    def test_no_marker_or_pin(self):
        self.s.marker=False
        with self.assertRaises(ValueError):self.run_fixture()
        self.s.marker=True
        self.s.universe["universe"][0]["key"]="NSE_INDEX|Nifty 50"
        with self.assertRaises(ValueError):self.run_fixture()
        self.assertEqual(Fake.calls,[])

    def test_instrument_unavailable_fixed_label(self):
        Fake.unavailable=True
        r=self.run_fixture()
        self.assertEqual(r["probes"],[{"side":"CE","status":"instrument_unavailable"},
                                      {"side":"PE","status":"instrument_unavailable"}])
    def test_provider_fatal_stops(self):
        with patch.object(Fake,"_api_data",side_effect=ProviderError("rate",retryable=True)):
            with self.assertRaises(ProviderError):self.run_fixture()

    def test_discovery_unavailable_not_false_zero_coverage(self):
        with patch.object(Fake,"_get_expiries",side_effect=ProviderError("instrument_unavailable",fatal=False)):
            self.assertEqual(self.run_fixture()["discovery_status"],"expiries_unavailable")
        with patch.object(Fake,"_expired_contract_catalog",side_effect=ProviderError("instrument_unavailable",fatal=False)):
            self.assertEqual(self.run_fixture()["discovery_status"],"catalog_unavailable")

    def test_main_rejects_local(self):
        with patch.dict("os.environ",{},clear=True),patch("builtins.print"):
            self.assertEqual(d.main(),1)


if __name__=="__main__":unittest.main()
