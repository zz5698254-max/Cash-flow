import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import daily_draw as D  # noqa: E402
from market_data import Bar  # noqa: E402


class TestDaily(unittest.TestCase):
    def test_screen(self):
        r = lambda rank, c, chg, vol=6e6, a=True: {"A": a, "rank": rank, "close": c, "chg": chg, "vol": vol}   # noqa: E731
        rows = {"a": r(1, 100, .01), "b": r(9, 60, .05), "c": r(2, 49.9, .05), "d": r(3, 901, .05), "e": r(4, 900, -.02), "f": r(5, 80, .05, 5e6), "g": r(200, 80, .05, a=False), "h": r(6, 50, None)}
        self.assertEqual([s for s, _ in D.screen(rows)], ["b", "a", "e", "h"])

    def test_locked_day_is_not_a_split(self):
        t0 = 1767229200
        px = [68, 74.8, 82.2, 90.4]                                              # 第 2 天一字鎖漲停，分 K 缺這天
        bar = lambda i, p: Bar(t0 + 86400 * i, p, p, p, p, 1)                    # noqa: E731
        day = dt.date(2026, 1, 4)
        dk = D.cut_daily(D.by_day([bar(i, p) for i, p in enumerate(px)] + [bar(4, 999)], day))
        v = D.align(D.by_day([bar(i, p) for i, p in enumerate(px) if i != 1], day), dk)
        self.assertEqual([x[0].close for x in v], px)

    def test_fake_holiday_bar(self):
        t0 = 1767229200
        bar = lambda i, p, v: Bar(t0 + 86400 * i, p, p, p, p, v)                 # noqa: E731
        d = D.no_holiday(D.by_day([bar(0, 68, 5), bar(1, 68, 0), bar(2, 74.8, 0), bar(3, 82.2, 5)], dt.date(2026, 1, 9)))
        self.assertEqual([v[0].close for v in d.values()], [68, 74.8, 82.2])

    def test_real_jump_is_cut(self):
        t0 = 1767229200
        bar = lambda i, p: Bar(t0 + 86400 * i, p, p, p, p, 1)                    # noqa: E731
        day = dt.date(2026, 1, 9)
        self.assertEqual(len(D.cut_daily(D.by_day([bar(i, p) for i, p in enumerate([50, 50, 80, 81])], day))), 2)
        dk = D.by_day([bar(i, 80) for i in range(9)], day)                       # 日 K 已還原、分 K 前 5 天沒還原
        v = D.align(D.by_day([bar(i, 160 if i < 5 else 80) for i in range(9)], day), dk)
        self.assertTrue(v and all(x[0].close == 80 for x in v))
        v = D.align(D.by_day([bar(i, 84 if i == 6 else 80) for i in range(9)], day), dk)
        self.assertEqual(len(v), 9)                                              # 只有一天差 5%（收盤競價）不砍


if __name__ == "__main__":
    unittest.main()
