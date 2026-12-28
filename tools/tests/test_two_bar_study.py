import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import two_bar_study as T  # noqa: E402


def k(closes: list) -> list:
    return [(c, c * 1.02, c * .98, c) for c in closes]


class TestTwoBar(unittest.TestCase):
    def test_feats(self):
        f = T.feats(k([100] * 60 + [100, 108, 116.64]))                            # 兩根各 8%
        self.assertEqual((f["n"], f["two"], T.spurt(f), T.run15(f)), (2, True, True, True))
        self.assertAlmostEqual(f["g2"], .1664, 4)
        self.assertAlmostEqual(f["offh"], .02, 6)
        self.assertAlmostEqual(f["adr"], .04, 6)
        g = T.feats(k([100] * 60 + [100, 99, 116]))                                # 前天跌、昨天大漲：不是連噴
        self.assertEqual((g["n"], T.spurt(g), T.run15(g)), (1, False, True))
        h = T.feats(k([100] * 60 + [100, 106, 112, 118]))                          # 三根各 6%：兩天不到 15%，整段超過
        self.assertEqual((h["n"], T.spurt(h), T.run15(h)), (3, False, True))
        self.assertEqual(T.feats(k([100] * 63))["run"], 0)

    def test_limit(self):
        self.assertTrue(T.at_limit(97.7, 88.9))                                    # 97.79 往下取到 0.1 元一檔
        self.assertFalse(T.at_limit(97.6, 88.9))
        self.assertTrue(T.at_limit(402, 365.5))
        self.assertFalse(T.at_limit(401.5, 365.5))

    def test_real(self):
        self.assertEqual(T.real(-.03, None), -.03)
        r = T.A.cheap(1 - 1.05 - T.A.FULL * 2.05 - T.A.TAX)                        # 空 100、收 105
        self.assertAlmostEqual(r - T.real(r, .04), .04 * 1.05, 4)                  # 隔天開高 4% 才補，多賠 4.2%


if __name__ == "__main__":
    unittest.main()
