import datetime as dt
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import sj_fetch as S  # noqa: E402
from market_data import load  # noqa: E402


class TestSjFetch(unittest.TestCase):
    def test_to_5m_end_labels(self):
        d = dt.datetime(2026, 12, 1)
        rows = [(d.replace(hour=9, minute=1), 10, 11, 9, 10.5, 1), (d.replace(hour=9, minute=5), 10.5, 12, 10, 11, 2),
                (d.replace(hour=9, minute=6), 11, 11.5, 10.8, 11.2, 3), (d.replace(hour=13, minute=30), 11, 11, 11, 11, 9)]
        b = S.to_5m(rows)                                  # 09:01、09:05 結束的兩根 → 09:00 那根；09:06 → 09:05；13:30 → 13:25
        t0 = int(dt.datetime(2026, 12, 1, 1, 0, tzinfo=dt.timezone.utc).timestamp())   # 09:00 台北
        self.assertEqual(b[0], (t0, 10, 12, 9, 11, 3))
        self.assertEqual(b[1][0], t0 + 300)
        self.assertEqual(b[-1][0], t0 + 265 * 60)

    def test_json_roundtrip(self):
        b = S.to_5m([(dt.datetime(2026, 12, 1, 9, 0), 10, 11, 9, 10.5, 1)])   # 開始時間標記（第一根 09:00）不位移
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "x.json")
            import json
            json.dump(S.yahoo_json("2330.TW", b), open(p, "w"))
            bars = load(p)
            self.assertEqual(bars[0].time(8).strftime("%H:%M"), "09:00")
            self.assertEqual((bars[0].high, bars[0].volume), (11, 1))

    def test_cred_file_not_executed(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "cfg.py")
            open(p, "w", encoding="utf-8").write('import sys\nsys.exit("不該被執行")\nAPI_KEY = "k123"\nSECRET_KEY = "s456"\n')
            self.assertEqual(S.creds_from_file(p, "API_KEY", "SECRET_KEY"), ("k123", "s456"))

    def test_cred_autodetect(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "t.py")
            open(p, "w", encoding="utf-8").write('import shioaji as sj\napi = sj.Shioaji()\napi.login(api_key="AAA", secret_key="BBB")\n')
            self.assertEqual(S.creds_from_file(p), ("AAA", "BBB"))
            open(p, "w", encoding="utf-8").write('MY_API_KEY = "C1"\nMY_SECRET = "D2"\napi.login(api_key=MY_API_KEY, secret_key=MY_SECRET)\n')
            self.assertEqual(S.creds_from_file(p), ("C1", "D2"))
            open(p, "w", encoding="utf-8").write('import os\napi.login(api_key=os.getenv("K"), secret_key=os.getenv("S"))\n')
            with self.assertRaises(SystemExit):
                S.creds_from_file(p)

    def test_months(self):
        m = list(S.months(dt.date(2026, 11, 15), dt.date(2026, 12, 17)))
        self.assertEqual(m, [(dt.date(2026, 11, 15), dt.date(2026, 11, 30)), (dt.date(2026, 12, 1), dt.date(2026, 12, 17))])



class TestDone(unittest.TestCase):
    def test_empty_file_not_done(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.json")
            self.assertFalse(S.done(p))
            json.dump(S.yahoo_json("X", []), open(p, "w"))
            self.assertFalse(S.done(p))
            json.dump(S.yahoo_json("X", [(1, 1, 1, 1, 1, 1)]), open(p, "w"))
            self.assertTrue(S.done(p))
            open(p, "w", encoding="utf-8").write("{")
            self.assertFalse(S.done(p))
            t0 = int(dt.datetime(2026, 11, 2, 1, 0, tzinfo=dt.timezone.utc).timestamp())
            json.dump(S.yahoo_json("X", [(t0, 1, 1, 1, 1, 1)]), open(p, "w"))
            self.assertTrue(S.done(p, dt.date(2026, 11, 10)))
            self.assertFalse(S.done(p, dt.date(2026, 12, 18)))      # 最近一個多月被切掉


class TestDays(unittest.TestCase):
    def test_spans(self):
        d = lambda n: dt.date(2026, 1, n)                                        # noqa: E731
        self.assertEqual(S.spans([d(2), d(5), d(6), d(12)]), [(d(2), d(6)), (d(12), d(12))])

    def test_to_1m(self):
        t = lambda h, m: dt.datetime(2026, 1, 2, h, m)                           # noqa: E731
        a = S.to_1m([(t(9, 1), 1, 1, 1, 1, 5), (t(13, 30), 1, 1, 1, 1, 5)])
        self.assertEqual([(x[0] + 8 * 3600) % 86400 // 60 - 540 for x in a], [0, 269])

    def test_fetch_days_resumes(self):
        import tempfile
        calls = []

        class Api:
            def kbars(self, contract, start, end):
                calls.append(start)
                k = type("K", (), {})()
                k.ts = [int((dt.datetime.fromisoformat(start) + dt.timedelta(hours=9, minutes=1) - dt.datetime(1970, 1, 1)).total_seconds() * 1e9)]
                k.Open = k.High = k.Low = k.Close = k.Volume = [1]
                return k

        old, S.wait_contract = S.wait_contract, lambda api, s: s
        try:
            with tempfile.TemporaryDirectory() as p:
                w = {"1.TW": [dt.date(2026, 1, 2), dt.date(2026, 1, 12)]}
                S.fetch_days(Api(), {"1.TW": w["1.TW"][:1]}, p, 0, str)
                S.fetch_days(Api(), w, p, 0, str)
                S.fetch_days(Api(), w, p, 0, str)
                with open(os.path.join(p, "1.TW_1m_sj.json"), encoding="utf-8") as f:
                    r = json.load(f)
        finally:
            S.wait_contract = old
        self.assertEqual(calls, ["2026-01-02", "2026-01-12"])
        self.assertEqual((r["asked"], len(r["chart"]["result"][0]["timestamp"])), (["2026-01-02", "2026-01-12"], 2))


if __name__ == "__main__":
    unittest.main()
