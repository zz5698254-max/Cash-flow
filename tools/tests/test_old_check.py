import calendar
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import history_ext as H  # noqa: E402
import list_age_study as A  # noqa: E402
import old_check as O  # noqa: E402
import review_batch2_study as Q  # noqa: E402
from market_data import Bar  # noqa: E402


def bar(d, hh, mm, c=100.0, hi=None):
    return Bar(calendar.timegm((d.year, d.month, d.day, hh - 8, mm, 0)), c, hi or c + 1, c - 1, c, 1)


class TestOldCheck(unittest.TestCase):
    def test_preset(self):
        self.assertEqual([(s, n) for _, _, s, n in O.TESTS], [(-1, 2.4), (1, 2.4), (-1, 2.4)])   # 12/24 寫死，不能改
        self.assertIs(O.TESTS[0][1], Q.yours)

    def test_verdict(self):
        self.assertEqual(O.verdict(-.003, -2.5, -1, 2.4), "通過")
        self.assertIn("t 不夠", O.verdict(-.003, -2.0, -1, 2.4))
        self.assertIn("相反", O.verdict(.003, 3.0, -1, 2.4))

    def test_usable(self):
        d = [dt.date(2022, 1, 3) + dt.timedelta(k) for k in range(40)]
        cal = {x: i for i, x in enumerate(d)}
        bars = [bar(x, h, m) for x in d[5:30] for h, m in ((9, 0), (13, 20))]
        self.assertEqual(A.usable(bars, {d[10], d[27], d[35]}, cal), {d[27]})       # d[10] 前面不夠 20 天、d[35] 隔天沒有分 K

    def test_close_gap(self):
        a, b, c = (dt.date(2022, 6, k) for k in (1, 2, 6))
        g = H.close_gap([bar(a, 9, 0, 90), bar(a, 13, 30, 100), bar(b, 13, 30, 101), bar(c, 11, 0, 100)], {a: 100, b: 100, c: 100})
        self.assertEqual([(x[0], round(x[3])) for x in g], [(a, 0), (b, 2)])         # 6/6 只到 11:00，不比


if __name__ == "__main__":
    unittest.main()
