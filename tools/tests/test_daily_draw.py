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

    def test_by_day(self):
        t0 = 1767229200
        bs = [Bar(t0 + 86400 * i, p, p, p, p, 1) for i, p in enumerate([50, 50, 80, 81, 82, 999])]
        v = D.by_day(bs, dt.date(2026, 1, 5))
        self.assertEqual([x[0].close for x in v], [80, 81, 82])                  # 跳價以前不要、之後的日子不要


if __name__ == "__main__":
    unittest.main()
