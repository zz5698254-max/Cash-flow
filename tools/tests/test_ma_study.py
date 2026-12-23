import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import intraday as I  # noqa: E402
import ma_study as M  # noqa: E402
from market_data import Bar  # noqa: E402

T0 = 1767229200                                                                  # 2026-01-01 09:00 台北


def bars(cl):
    return [Bar(T0 + 300 * i, c, c + .2, c - .2, c, 10) for i, c in enumerate(cl)]


class TestMa(unittest.TestCase):
    def test_mas_cross_day(self):
        m = M.mas([10.0] * 45, [20.0, 30.0])
        self.assertAlmostEqual(m[10][0], 11)                                     # 9 根昨天的＋第一根
        self.assertAlmostEqual(m[40][1], (38 * 10 + 50) / 40)
        self.assertIsNone(M.mas([], [1.0] * 5)[10][4])

    def test_no_lookahead(self):
        a, b = M.mas([10.0] * 45, [20.0, 30.0, 40.0]), M.mas([10.0] * 45, [20.0, 30.0, 99.0])
        self.assertEqual(a[20][:2], b[20][:2])

    def test_align_and_armed(self):
        m = M.mas([100.0 - i for i in range(45)], [50.0, 49.0])
        self.assertTrue(M.bear(m, 1) and M.below_all(m, 49.0, 1) and not M.bull(m, 1))
        bs = bars([10, 12, 8, 9, 12])
        self.assertEqual(M.armed([10.5] * 5, bs, 1), [None, None, None, 10.5, 10.5])   # 先收在下面一次，下一根起才算

    def test_day_ma_only(self):
        M._PRE[dt.date(2026, 1, 1)] = [100.0] * 45
        c = I.DayCtx(dt.date(2026, 1, 1), bars([101] * 6 + [98 - .1 * k for k in range(30)]), 100.0)
        old, M.B.second_entry = M.B.second_entry, lambda c, zs: None
        try:
            r = M.day(c, [])
        finally:
            M.B.second_entry = old
        self.assertIn("a40", r)
        self.assertNotIn("second", r)
        self.assertGreater(r["a40"], 0)


if __name__ == "__main__":
    unittest.main()
