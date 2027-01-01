import contextlib
import datetime as dt
import io
import json
import os
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import lab_forward as F  # noqa: E402


class TestForward(unittest.TestCase):
    def test_locked(self):
        for n in F.HASH:
            self.assertTrue(F.idea_of(n).META["why"])
        with unittest.mock.patch.dict(F.HASH, {"t_10cheap": "x"}):
            self.assertRaises(SystemExit, F.idea_of, "t_10cheap")
        self.assertGreater(F.START, dt.date(2026, 12, 31))                     # 不能算到已經看過的
        self.assertIsNone(F.L.gate_of(F.START))

    def test_clean(self):
        t = int(dt.datetime(2027, 1, 4, 1, tzinfo=dt.timezone.utc).timestamp())
        q = {"open": [99.9999999, 101.0], "high": [102.0, 102.0], "low": [99.0, 100.0], "close": [76.69999695, 101.5], "volume": [0, 300]}
        with tempfile.TemporaryDirectory() as d:
            a, b = f"{d}/a.json", f"{d}/b.json"
            with open(a, "w") as f:
                json.dump({"chart": {"result": [{"timestamp": [t, t + 300], "indicators": {"quote": [q]}}]}}, f)
            F.clean(a, b, {dt.date(2027, 1, 4): 1000.})
            x = F.MD.load(b)
        self.assertEqual([(v.open, v.close, v.volume) for v in x], [(100.0, 76.7, 700.0), (101.0, 101.5, 300)])

    def test_cands(self):
        r = {"close": 60., "chg": .05, "rank": 3, "to": .2, "A": True}
        X = {"rows": {"1.TW": r, "2.TW": {**r, "A": False}, "3.TW": {**r, "close": 49.}, "4.TW": {**r, "chg": .0299}, "5.TW": {**r, "chg": None}}}
        self.assertEqual(list(F.cands(X)), ["1.TW"])

    def test_no_peek_before_60(self):
        d = dt.date(2027, 1, 4)
        x = [(d + dt.timedelta(days=i), .01 if i % 2 else .002, .001) for i in range(60)]
        self.assertIn("59/60", F.verdict(x[:59]))
        self.assertNotIn("%", F.verdict(x[:59]))
        self.assertIn("向使用者報告", F.verdict(x))
        self.assertIn("停止追蹤", F.verdict([(a, -b, c) for a, b, c in x]))

    def test_too_early(self):
        with contextlib.redirect_stdout(io.StringIO()) as o:
            F.update(dt.date(2027, 1, 3))
        self.assertIn("還沒到", o.getvalue())


if __name__ == "__main__":
    unittest.main()
