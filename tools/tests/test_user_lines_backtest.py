import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import user_lines_backtest as U  # noqa: E402
from market_data import Bar  # noqa: E402

T0 = 1767229200                                                                  # 2026-01-01 09:00 台北


def bars(*v):
    return [Bar(T0 + 300 * i, *x, 1) for i, x in enumerate(v)]


class TestUserLines(unittest.TestCase):
    def test_near(self):
        self.assertEqual([U.near(100, 5, p, s) for p, s in ((103, -1), (105, -1), (103, 1), (105, 1))], [105, 110, 100, 100])

    def test_limit_short(self):
        b = bars((103, 104, 102, 103), (103, 105.5, 103, 104), (104, 104, 99, 99.5))
        e = U.find(b, 103, 100, 5, -1, "掛單")
        self.assertEqual(e, (105, 105, 2, 1))
        r, why = U.out(b, e, 5, -1, .5, 1)
        self.assertEqual(why, "target")
        self.assertAlmostEqual(r, U.Z.net_ret(105, 100, -1))
        self.assertEqual(U.out(bars((103, 104, 102, 103), (103, 108, 103, 104), (104, 104, 99, 99)), e, 5, -1, .5, 1)[1], "stop")

    def test_gap_over_line_uses_next(self):
        self.assertEqual(U.find(bars((106, 107, 105.5, 106), (106, 111, 106, 109)), 103, 100, 5, -1, "掛單")[0], 110)

    def test_confirm_long_is_mirror(self):
        b = bars((103, 103, 99.5, 99.8), (99.8, 101, 99, 100.6), (100.7, 102, 100, 101))
        self.assertEqual(U.find(b, 103, 100, 5, 1, "確認"), (100, 100.7, 2, None))

    def test_hold(self):
        self.assertEqual(U.hold(bars((103, 105.1, 103, 104.5), (104, 104, 103.5, 104)), 103, 100, 5, -1), 1)
        self.assertEqual(U.hold(bars((103, 106.5, 103, 104.5),), 103, 100, 5, -1), 0)

    def test_stat(self):
        m, t = U.stat([(1, 1.0), (1, 1.0), (2, 3.0), (2, 3.0)])
        self.assertEqual(m, 2)
        self.assertAlmostEqual(t, 2 / .5 ** .5)
        self.assertAlmostEqual(U.diff([(1, 2.0), (2, 4.0)], [(1, 1.0), (2, 3.0)])[0], 1)


if __name__ == "__main__":
    unittest.main()
