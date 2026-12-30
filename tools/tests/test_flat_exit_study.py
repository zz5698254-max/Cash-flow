import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import flat_exit_study as F  # noqa: E402


def day(tail):
    """09:00～11:55 都在 99.5～100.5 橫盤，12:00 起接 tail。"""
    return [[i, 100, 100.5, 99.5, 100, 1] for i in range(36)] + [[36 + i, *b, 1] for i, b in enumerate(tail)]


class TestFlatExit(unittest.TestCase):
    def test_flat(self):
        self.assertAlmostEqual(F.flat(day([]), .05), .2)
        self.assertIsNone(F.flat(day([])[:20], .05))                          # 資料不夠

    def test_dip_and_turn(self):
        d = day([(100, 100, 99.5, 99.8), (99.8, 99.8, 99, 99.1), (99.1, 99.2, 98.8, 98.9), (98.9, 99.5, 98.9, 99.4)])
        self.assertEqual(F.dip(d, 39, False), 37)                              # 剛好碰到前低不算，跌破才算
        self.assertEqual(F.turn(d, 37, 39, False), 39)
        self.assertIsNone(F.turn(d, 37, 39, True))                             # 那根停損了，來不及補
        self.assertIsNone(F.dip(d, 37, True))
        self.assertIsNone(F.dip(day([(100, 100.5, 99.5, 100)] * 12 + [(100, 100, 90, 91)]), 48, False))   # 13:00 以後不算

    def test_early(self):
        d = [[0, 100, 104, 100, 103, 1], [1, 103, 103, 100.4, 100.5, 1]] + [[i, 100, 100.5, 99.5, 100, 1] for i in range(2, 36)]
        self.assertEqual(F.early(d, 2, 100, .05), (True, 34))                  # 出高 4%，之後 34 根都在 1.25% 裡
        self.assertFalse(F.early(d, 2, 103.5, .05)[0])                         # 只比昨收高一點，不算出高
        d[20][2] = 105
        self.assertFalse(F.early(d, 2, 100, .05)[0])                           # 後來又過高
        self.assertEqual(F.early(d, 2, 100, .05)[1], 18)                       # 中間那根跳高，橫盤要重算

    def test_ret(self):
        self.assertAlmostEqual(F.ret(100, 98), .02 - .000285 * 1.98 - .0015)


if __name__ == "__main__":
    unittest.main()
