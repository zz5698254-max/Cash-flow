import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import shadow_swing_study as W  # noqa: E402
from market_data import Bar  # noqa: E402


def bar(o, h, lo, c):
    return Bar(0, o, h, lo, c, 1)


class TestShadowSwing(unittest.TestCase):
    D = [bar(100, 101, 99, 100)] * 3 + [bar(100, 107, 100, 106)] + [bar(106, 110, 105, 106)] * 3 + [bar(105, 112, 104, 107)]
    MA = {20: [100] * 8, 60: [100] * 8}

    def test_impulse(self):
        self.assertEqual(W.impulse(self.D, 7, self.MA, 3, 4), 3)
        bad = self.D[:5] + [bar(103, 103, 101, 102)] + self.D[6:]          # 收盤跌破長紅一半 103
        self.assertIsNone(W.impulse(bad, 7, self.MA, 3, 4))
        self.assertIsNone(W.impulse(self.D, 5, self.MA, 3, 4))             # 長紅才 2 天前

    def test_long_upper(self):
        self.assertTrue(W.long_upper(self.D[7]))                            # 上影 5、振幅 8、實體 2
        self.assertFalse(W.long_upper(bar(100, 107, 100, 106)))

    def test_outcome(self):
        d = [bar(100, 104, 99, 100), bar(101, 103, 100, 102), bar(103, 109, 103, 108), bar(108, 111, 107, 110)]
        r = W.outcome(d, 0)
        self.assertTrue(r["pop"] and not r["drop"] and not r["lim"])
        self.assertAlmostEqual(r["c3"], 0.10 - W.COST)
        self.assertAlmostEqual(r["o3"], 110 / 101 - 1 - W.COST)
        self.assertAlmostEqual(r["b3"], 110 / 104.5 - 1 - W.COST)           # 第 2 天過 104＋1 檔


if __name__ == "__main__":
    unittest.main()
