import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import line_touch_study as W  # noqa: E402
from market_data import Bar  # noqa: E402


def bars(*v):
    return [Bar(1767229200 + 300 * i, *x, 1) for i, x in enumerate(v)]


class TestLineTouch(unittest.TestCase):
    def test_once_keeps_high_of_whole_interaction(self):
        b = bars((103, 105.5, 103, 105.2), (105.2, 107, 105, 106), (106, 106, 104, 104.5))     # 站上又收回＝同一次互動
        self.assertEqual(W.touch(b, 103, 100, 5, -1, False), (105, 2, 107))

    def test_second(self):
        b = bars((103, 106, 103, 104), (104, 104.5, 103, 104), (104, 105.5, 103.5, 104))
        self.assertEqual(W.touch(b, 103, 100, 5, -1, True), (105, 2, 106))
        b = bars((103, 106, 103, 104), (104, 107, 103, 104), (104, 105.5, 103.5, 104))         # 過前高不算，等下一次
        self.assertEqual(W.touch(b, 103, 100, 5, -1, True), (105, 2, 107))

    def test_next_line_takes_over(self):
        b = bars((103, 105.5, 103, 105.2), (105.2, 110.5, 105, 109))
        self.assertEqual(W.touch(b, 103, 100, 5, -1, False), (110, 1, 110.5))

    def test_long_is_mirror(self):
        b = bars((97, 97, 94.5, 94.8), (94.8, 95, 93, 94), (94, 96, 94, 95.5))
        self.assertEqual(W.touch(b, 97, 100, 5, 1, False), (95, 2, 93))

    def test_scaled(self):
        b = bars((104, 104.5, 99.5, 100), (100, 101, 96, 97), (97, 98, 94.5, 95), (95, 96, 94, 96))
        self.assertEqual(W.scaled(b, 0, -1, 106, [100, 95]), (97.5, "target"))
        self.assertEqual(W.scaled(b, 0, -1, 106, [100, None]), (98, "time"))
        self.assertEqual(W.scaled(bars((104, 104.5, 99.5, 100), (100, 107, 99, 106)), 0, -1, 106, [100, 95]), (103, "stop"))
        self.assertEqual(W.scaled(bars((104, 106, 99, 100)), 0, -1, 106, [100, 95]), (106, "stop"))

    def test_edge(self):
        self.assertAlmostEqual(W.edge(99.9, -1, 2), 100.5)
        self.assertAlmostEqual(W.edge(100, 1, 1), 99.9)


if __name__ == "__main__":
    unittest.main()
