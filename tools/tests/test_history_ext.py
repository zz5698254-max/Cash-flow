import calendar
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import history_ext as H  # noqa: E402
import sj_fetch as S  # noqa: E402
from market_data import Bar  # noqa: E402


class TestHist(unittest.TestCase):
    def test_to_raw(self):
        ts = calendar.timegm((2022, 6, 1, 1, 0, 0))
        b = H.to_raw([Bar(ts, 50, 55, 45, 50, 9), Bar(ts + 86400, 50, 55, 45, 50, 9)], {dt.date(2022, 6, 1): (1000, 100)})
        self.assertEqual([(x.open, x.high, x.low, x.close, x.volume) for x in b], [(100, 110, 90, 100, 1000)])

    def test_qfiis(self):
        j = {"fields": ["證券代號", "證券名稱", "發行股數"], "data": [["0050", "x", "1,000"], ["2330", "y", "2,000"]]}
        self.assertEqual(H.parse_qfiis(j), {"2330.TW": 2000.0})

    def test_current_suffix(self):
        self.assertEqual(H.current([(1, {"6000.TWO": 1}), (2, {"6000.TW": 1})]), {"6000": "6000.TW"})

    def test_five_minute_resume(self):
        class Api:
            def kbars(self, contract, start, end):
                t0 = dt.datetime.fromisoformat(start) - dt.datetime(1970, 1, 1)
                k = type("K", (), {})()
                k.ts = [int((t0 + dt.timedelta(minutes=m)).total_seconds() * 1e9) for m in (541, 542, 546)]
                k.Open = k.High = k.Low = k.Close = [1, 2, 3]
                k.Volume = [1, 1, 1]
                return k
        old, S.wait_contract = S.wait_contract, lambda api, s: s
        try:
            with tempfile.TemporaryDirectory() as p:
                a, b = dt.date(2022, 6, 1), dt.date(2022, 5, 2)
                S.fetch_days(Api(), {"1.TW": [a]}, p, 0, str, True)
                S.fetch_days(Api(), {"1.TW": [b]}, p, 0, str, True)      # 後抓更早的，要排好
                with open(os.path.join(p, "1.TW_5m_sj.json"), encoding="utf-8") as f:
                    r = json.load(f)
        finally:
            S.wait_contract = old
        q = r["chart"]["result"][0]
        self.assertEqual(q["timestamp"], sorted(q["timestamp"]))
        self.assertEqual((len(q["timestamp"]), q["indicators"]["quote"][0]["volume"], r["asked"]), (4, [2, 1, 2, 1], ["2022-05-02", "2022-06-01"]))


if __name__ == "__main__":
    unittest.main()
