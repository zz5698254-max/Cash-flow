import os
import sys
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import lab_ind as I  # noqa: E402


def ctx(px, chg=.05, hi=None):
    y = [(i, 100, 101, 99, 100, 10) for i in range(53)]
    return types.SimpleNamespace(pc=100., chg=chg, y=y, pre=[100.] * 45, d=[(100, 103, 98, 100, 500)] * 20, m0=0., rank=1, turn=.1, i=2,
                                 bars=[(0, 101, hi or 102, 100.5, 101.5, 20), (1, 101.5, 102, 101, 101, 10), (2, 101, max(px, 101), min(px, 101), px, 10)])


class TestInd(unittest.TestCase):
    def test_away_from_limit_up(self):
        self.assertEqual([I.safe(ctx(p)) for p in (99.5, 100, 106, 106.5)], [False, True, True, False])
        self.assertFalse(I.safe(ctx(102, chg=.02)))
        self.assertEqual(I.short(ctx(102), 9e9)[1], 108.5)                     # 停損再遠也在漲停前
        self.assertEqual(I.short(ctx(102, hi=109.5))[1], 108.5)
        self.assertAlmostEqual(I.short(ctx(102, hi=102))[1], 102 * 1.005)      # 太貼近的停損至少 0.5%

    def test_indicators(self):
        up, flat = list(range(100, 140)), [100.] * 40
        self.assertEqual((I.rsi(up), I.rsi(flat), I.rsi(up[::-1])), (100, 50, 0))
        self.assertGreater(I.macd([float(x) for x in up])[0], 0)
        self.assertEqual(I.boll(flat), (0, 0))
        self.assertEqual((I.eff([1, 2, 3]), I.eff([1, 2, 1])), (1, 0))
        self.assertAlmostEqual(I.vwap([(0, 1, 3, 1, 2, 1), (1, 1, 6, 4, 5, 2)]), 4)
        self.assertEqual([I.tickp(p) for p in (50, 100, 500)], [.002, .005, .002])
        self.assertGreater(len(I.feats(ctx(102))), 65)

    def test_need(self):
        I.need(I.version())
        self.assertRaises(SystemExit, I.need, "old")


if __name__ == "__main__":
    unittest.main()
