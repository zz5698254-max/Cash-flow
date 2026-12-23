import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import neck_grid_study as N  # noqa: E402
from market_data import Bar  # noqa: E402


def bars(hl):
    return [Bar(1767229200 + 300 * i, (h + l_) / 2, h, l_, c, 1) for i, (h, l_, c) in enumerate(hl)]


class TestNeck(unittest.TestCase):
    def setUp(self):
        r = random.Random(3)
        self.p60 = sorted([r.gauss(90, .1) for _ in range(20)] + [r.gauss(110, .1) for _ in range(20)] + [r.uniform(85, 115) for _ in range(30)])
        self.p15 = sorted([r.gauss(x, .15) for x in (95, 100, 105) for _ in range(20)] + [r.uniform(88, 112) for _ in range(20)])

    def test_finds_necks_and_step(self):
        p = N.plan(self.p60, self.p15, 101, 6)
        self.assertAlmostEqual(p["a"], 90, delta=.4)
        self.assertAlmostEqual(p["b"], 110, delta=.4)
        self.assertEqual((p["how"], p["k"]), ("夾住", 4))
        self.assertGreater(p["z"], 5)
        self.assertTrue(any(abs(x - 100) < .3 for x in p["sets"]["sup"]))
        self.assertTrue(all(abs(y - x - p["step"]) < 1e-9 for x, y in zip(p["sets"]["best"], p["sets"]["best"][1:])))

    def test_new_high_extends_up(self):
        p = N.plan([x for x in self.p60 if x < 112], self.p15, 113, 8)
        self.assertEqual(p["how"], "創高")
        self.assertGreater(max(p["sets"]["best"]), 125)

    def test_touch(self):
        t = lambda hl: N.touch(bars(hl), 95, 100, 4, .3)                         # noqa: E731
        self.assertEqual(t([(98, 96, 97), (100, 97, 99), (99.5, 98.9, 99)]), 1)
        self.assertEqual(t([(98, 96, 97), (100, 97, 99.5), (101, 98.5, 100)]), 0)
        self.assertIsNone(t([(98, 96, 97), (99, 96, 97)]))
        self.assertIsNone(t([(100, 97, 99.5)]))                                  # 碰到那根的低點可能在碰到以前，不算

    def test_limit_short(self):
        f = [(98, 96, 97), (101, 97, 100), (100, 95, 96), (97, 95, 95)]
        x, ret, stop = N.limit_short(bars(f), 95, [100, 110], 3)
        self.assertEqual((x, stop), (100, False))
        self.assertAlmostEqual(ret, N.Z.net_ret(100, 95, -1))
        self.assertTrue(N.limit_short(bars([(98, 96, 97), (104, 94, 100), (100, 95, 96)]), 95, [100], 3)[2])   # 成交那根就停損
        self.assertIsNone(N.limit_short(bars([(103, 101, 102), (104, 101, 102)]), 95, [100], 3))              # 跳空過線不做
        self.assertIsNone(N.limit_short(bars([(100, 97, 99), (99, 96, 97)]), 95, [100], 3))                   # 只碰到沒穿過


if __name__ == "__main__":
    unittest.main()
