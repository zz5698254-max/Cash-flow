import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import idea_scan_study as I  # noqa: E402


class TestIdeaScan(unittest.TestCase):
    def test_third_wed(self):
        self.assertEqual([d for d in range(1, 31) if I.third_wed(dt.date(2026, 12, d))], [16])

    def test_market_uses_only_past(self):
        d0 = dt.date(2026, 12, 1)
        tw = [(d0 + dt.timedelta(days=i), 100, 102, 100, 100) for i in range(25)] + [(d0 + dt.timedelta(days=25), 1, 999, 1, 999)]
        sox = [(d0 + dt.timedelta(days=i), 1, 1, 1, 100 + i) for i in range(26)]
        m = I.market(tw, sox, d0 + dt.timedelta(days=25))                         # 當天的加權、當晚的費半都還不知道
        self.assertEqual((round(m["amp"], 6), m["ma"]), (.02, 0))
        self.assertAlmostEqual(m["sox"], 124 / 123 - 1)
        self.assertIsNone(I.market(tw, sox[:20], d0 + dt.timedelta(days=25))["sox"])   # 美股休市太久，比加權上一個交易日還舊

    def test_limit(self):
        bar = lambda i, o, h: (i, o, h, o - 1, o, 1)                              # noqa: E731
        d = [bar(0, 150, 151), bar(1, 150, 150), bar(2, 149, 150), bar(3, 149, 149.5), bar(4, 148, 160)]
        v = {"d": d, "e": 1, "x": 4, "px": 150}
        self.assertEqual(I.limit(v), (False, 148))                                # 只碰到掛價、沒超過 1 檔：不算成交
        d[3] = bar(3, 149, 150.5)
        self.assertEqual(I.limit(v), (True, 150))

    def test_curve(self):
        g = [{"day": dt.date(2026, m, d), "r": r} for m, d, r in ((1, 5, .02), (1, 6, -.01), (2, 3, -.03), (2, 4, .01), (3, 2, .05))]
        c = I.curve(g, lambda v: v["r"])
        self.assertEqual((c["n"], round(c["pos"], 3), c["run"], round(c["worst"], 4), round(c["dd"], 4), round(c["sum"], 4)), (3, .667, 2, -.02, .04, .04))


if __name__ == "__main__":
    unittest.main()
