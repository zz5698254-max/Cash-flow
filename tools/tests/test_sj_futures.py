import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace as N

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import sj_futures as F  # noqa: E402


class Api:
    """假的永豐：每天只有 08:46 一根；記下每次查詢的區間。"""
    def __init__(self, left=10**9):
        self.calls, self.left = [], left
        self.contracts = N(get=lambda c: N(code=c) if c == "TXFR1" else None)
        self.Contracts = N(Futures={})

    def usage(self):
        return N(remaining_bytes=self.left)

    def kbars(self, contract, start, end):
        a, b = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
        self.calls.append((a, b))
        D = [a + dt.timedelta(k) for k in range((b - a).days + 1)]
        ts = [int((dt.datetime(d.year, d.month, d.day, 8, 46) - dt.datetime(1970, 1, 1)).total_seconds()) * 10**9 for d in D if d.weekday() < 5]
        x = [100.] * len(ts)
        return N(ts=ts, Open=x, High=x, Low=x, Close=x, Volume=[1] * len(ts))


class TestFut(unittest.TestCase):
    def test_fetch_resume_and_chunks(self):
        with tempfile.TemporaryDirectory() as td:
            a = Api()
            n = F.fetch(a, "TXFR1", dt.date(2026, 10, 1), dt.date(2026, 12, 20), td, str, 0)
            self.assertEqual(n, 3)
            self.assertTrue(all((e - s).days < 30 for s, e in a.calls))
            days = [s + dt.timedelta(k) for s, e in a.calls for k in range((e - s).days + 1)]
            self.assertEqual(days, sorted(set(days)))                           # 不漏、不重複
            self.assertEqual((days[0], days[-1]), (dt.date(2026, 10, 1), dt.date(2026, 12, 20)))
            with open(f"{td}/TXFR1/2026-10.json", encoding="utf-8") as f:
                b = json.load(f)
            self.assertEqual(dt.datetime.fromtimestamp(b[0][0], dt.timezone.utc).strftime("%Y-%m-%d %H:%M"), "2026-10-01 08:45")   # 換成開始時間
            old = dt.datetime(2026, 12, 20).timestamp()
            for m, t in (("2026-10", dt.datetime(2026, 11, 5).timestamp()), ("2026-11", dt.datetime(2026, 11, 20).timestamp()), ("2026-12", old)):
                os.utime(f"{td}/TXFR1/{m}.json", (t, t))
            b2 = Api()
            self.assertEqual(F.fetch(b2, "TXFR1", dt.date(2026, 10, 1), dt.date(2026, 12, 21), td, str, 0), 2)                     # 11 月是月中抓的，要重抓
            self.assertEqual(b2.calls[0][0], dt.date(2026, 11, 1))

    def test_stop_when_no_quota(self):
        with tempfile.TemporaryDirectory() as td, self.assertRaises(SystemExit):
            F.fetch(Api(left=5), "TXFR1", dt.date(2026, 10, 1), dt.date(2026, 10, 31), td, str, 0)

    def test_unknown_code(self):
        F.time.sleep, old = (lambda s: None), F.time.sleep
        try:
            with tempfile.TemporaryDirectory() as td, self.assertRaises(SystemExit):
                F.fetch(Api(), "XXXR1", dt.date(2026, 10, 1), dt.date(2026, 10, 31), td, str, 0)
        finally:
            F.time.sleep = old


if __name__ == "__main__":
    unittest.main()
