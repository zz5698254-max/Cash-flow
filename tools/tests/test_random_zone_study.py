import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import random_zone_study as Z  # noqa: E402
from test_far_zone_study import ctx  # noqa: E402


class TestRandomZone(unittest.TestCase):
    def test_hit(self):
        self.assertTrue(Z.hit((1.00, 1.02), (1.01, 1.03)))
        self.assertFalse(Z.hit((1.00, 1.02), (1.02, 1.04)))                    # 只是相鄰不算重疊

    def test_play(self):
        r = {"c": ctx(98), "pre": [98.0] * 45, "adr": .03}
        z = (100 / 98, 102 / 98)
        v = Z.play(r, [z, (1.09, 1.10)])                                       # 11:00 前沒碰到的區不影響
        self.assertEqual(v, Z.play(r, [z]))
        self.assertAlmostEqual(v["r"], (99.6 - 97.4 - .000285 * 197 - .0015 * 99.6) / 99.6 - .1 / 99.6)
        self.assertTrue(v["par"] and v["best"] and not v["stop"])
        self.assertIsNone(Z.play(r, [(1.09, 1.10)]))
        self.assertIsNone(Z.play(r, []))

    def test_random_uses_other_stocks_only(self):
        a, b = ({"sym": s, "c": ctx(98), "pre": [98.0] * 45, "adr": .03, "cur": z, "far": []} for s, z in (("A", [(100 / 98, 102 / 98)]), ("B", [(1.09, 1.10)])))
        Z.R[:] = [a, b]
        try:
            got = Z.rep(("cur", 1))["全部"]                                    # A 拿到 B 的圖（碰不到），B 拿到 A 的圖（有訊號）
            self.assertEqual(got[0], 1)
            self.assertEqual(Z.rep(("gap", 1))["全部"][0], 1)
        finally:
            Z.R.clear()


if __name__ == "__main__":
    unittest.main()
