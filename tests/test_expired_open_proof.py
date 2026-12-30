"""Offline proof only; no credentials or real API."""
import unittest
from datetime import date
from raking.backtest_download_provider import Provider, ProviderError

class FakeSession:
    def get(self, *args, **kwargs): raise AssertionError("network forbidden")

class Probe(unittest.TestCase):
    def fetch(self, timestamps, *, source="upstox_expired_v2", segment="index_options",
              key="NSE_FO|123|24-12-2026", interval="day", values=None,
              start="2026-12-21", end="2026-12-24"):
        p=Provider("synthetic-only",today=date(2026,12,27),session=FakeSession())
        p._api_data=lambda path: {"candles": [[x, *(values or [5,6,4,5,10,0])] for x in timestamps]}
        return p.fetch(dict(status="ready",source=source,segment=segment,key=key,
                            start=start,end=end,interval=interval))
    def err(self, code, ts, **kw):
        with self.assertRaises(ProviderError) as raised:
            self.fetch(ts, **kw)
        self.assertEqual(raised.exception.code,code)
    def test_observed_clock_retained(self):
        rows=self.fetch(["2026-12-21T09:15:00+05:30","2026-12-22T09:15:00+05:30"])
        self.assertEqual([r["timestamp"] for r in rows],["2026-12-21T09:15:00+05:30","2026-12-22T09:15:00+05:30"])
        self.assertEqual(rows[0]["oi"],0)
    def test_equivalent_utc(self):
        rows=self.fetch(["2026-12-21T03:45:00Z","2026-12-21T09:15:00+05:30"])
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["timestamp"],"2026-12-21T09:15:00+05:30")
    def test_midnight_unchanged(self):
        self.assertEqual(len(self.fetch(["2026-12-21T00:00:00+05:30"]*2)),1)
    def test_same_day_mixed_clock_rejected(self):
        self.err("conflicting_daily_timestamp",["2026-12-21T00:00:00+05:30","2026-12-21T09:15:00+05:30"])
    def test_arbitrary_clock_rejected(self):
        for x in ("09:14:00","09:16:00","09:15:01","09:15:00.001"):
            with self.subTest(x=x): self.err("invalid_daily_timestamp",[f"2026-12-21T{x}+05:30"])
    def test_other_segment_rejected(self):
        self.assertEqual(len(self.fetch(["2026-12-21T09:15:00+05:30"],segment="stock_options")),1)
        self.err("invalid_daily_timestamp",["2026-12-21T09:15:00+05:30"],segment="futures")
    def test_bse_rejected_pending_evidence(self):
        self.err("invalid_daily_timestamp",["2026-12-21T09:15:00+05:30"],key="BSE_FO|123|24-12-2026")
    def test_v3_rejected(self):
        self.err("invalid_daily_timestamp",["2026-12-21T09:15:00+05:30"],source="upstox_listed_v3",key="NSE_FO|123")
    def test_intraday_unchanged(self):
        self.assertEqual(len(self.fetch(["2026-12-21T09:15:00+05:30"],interval="5minute")),1)
        self.err("invalid_minute_timestamp",["2026-12-21T09:16:00+05:30"],interval="5minute")
    def test_local_date_bounds(self):
        self.err("candle_outside_requested_range",["2026-12-20T09:15:00+05:30"])
        self.err("candle_outside_requested_range",["2026-12-24T22:00:00Z"])
    def test_missing_tz_rejected(self):
        self.err("invalid_candle_timestamp",["2026-12-21T09:15:00"])
    def test_invalid_ohlc_and_volume_rejected(self):
        self.err("invalid_candle_ohlc",["2026-12-21T09:15:00+05:30"],values=[5,3,4,5,10,0])
        self.err("invalid_numeric_value",["2026-12-21T09:15:00+05:30"],values=[5,6,4,5,-1,0])
if __name__=="__main__": unittest.main()
