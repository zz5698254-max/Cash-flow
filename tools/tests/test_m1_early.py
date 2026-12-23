import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import intraday as I  # noqa: E402
import m1_early_study as M  # noqa: E402
from market_data import Bar  # noqa: E402

T0 = 1767229200                                                                  # 2026-01-01 09:00 台北
SIG = [(98, 100.5, 98, 100.2), (100.2, 100.4, 99.2, 99.4), (99.4, 100.2, 99, 99.3)]      # 第 3 根二攻不過
ZS = [(100, 102, 9, "20天")]


def day(pre, step=60, n=60):
    rows = [(97, 97.2, 96.8, 97)] * pre + SIG
    rows += [(99, 99.1, 98.5, 98.8)] * (n - len(rows))
    return I.DayCtx(dt.date(2026, 1, 1), [Bar(T0 + step * i, *r, 10) for i, r in enumerate(rows)], 97.0)


class TestEarly(unittest.TestCase):
    def test_signal_must_close_by_0930(self):
        t = M.second(day(27), ZS, 1, 30)                                         # 9:29 那根，9:30 收完
        self.assertEqual((t["at"], t["px"]), (30, 99))
        self.assertIsNone(M.second(day(28), ZS, 1, 30))

    def test_five_minute(self):
        self.assertEqual(M.second(day(3, 300), ZS, 5, 30)["at"], 30)
        self.assertIsNone(M.second(day(4, 300), ZS, 5, 30))


if __name__ == "__main__":
    unittest.main()
