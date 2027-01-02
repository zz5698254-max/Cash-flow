import os
import sys
import unittest
from array import array

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import lab_group as G  # noqa: E402
import lab_sector as S  # noqa: E402
import lab_sector_scan as C  # noqa: E402


def stock(cl):
    cl = list(cl) + [cl[-1]] * (G.SLOTS - len(cl))
    return 100, (cl[0], array("f", cl), array("f", cl), array("f", cl))


class TestSector(unittest.TestCase):
    def test_merge_finds_two_groups(self):
        import random
        R = random.Random(3)
        A, B = ([R.gauss(0, 1) for _ in range(60)] for _ in range(2))
        mk = lambda base: G.unit([v + R.gauss(0, .3) for v in base], [0.] * 60, 59)  # noqa: E731
        U = {**{f"a{k}": mk(A) for k in range(4)}, **{f"b{k}": mk(B) for k in range(5)}, "z": G.unit([R.gauss(0, 1) for _ in range(60)], [0.] * 60, 59)}
        g = sorted((x for x in S.merge(U) if len(x) > 1), key=len)
        self.assertEqual(g, [["a0", "a1", "a2", "a3"], ["b0", "b1", "b2", "b3", "b4"]])

    def test_order_both_ends(self):
        o = S.order({"x": .01, "y": .03, "z": -.02})
        self.assertEqual(o["y"][:3], (1, 3, 3))
        self.assertEqual(o["x"][:3], (2, 2, 3))
        self.assertEqual(o["z"][:3], (3, 1, 3))

    def test_table_no_future_and_min_size(self):
        grp = {f"{g}{k}": g for g in range(6) for k in range(4)}
        a = {s: stock([100 + g, 100 + g]) for s, g in grp.items()}
        b = {s: stock([100 + g, 90 - g]) for s, g in grp.items()}
        x, y = S.table(a, grp, 4), S.table(b, grp, 4)
        self.assertEqual(x[0], y[0])                                            # 後面那根不一樣，前面的排名不變
        self.assertEqual(x[0][5][:3], (1, 6, 6))
        self.assertEqual(y[1][5][:3], (6, 1, 6))
        self.assertEqual(S.table({s: v for s, v in a.items() if s != "00"}, grp, 4)[0], {})   # 群數不夠

    def test_industry_names(self):
        self.assertEqual(S.JOIN["其他電子類"], "其他電子業")

    def test_count(self):
        self.assertEqual(C.COUNT, 24)
        self.assertEqual(len(C.weak_events()), 30)

    def test_third(self):
        old = S.rank
        try:
            n = 14
            S.rank = lambda c, k: (c, n + 1 - c, n, 0.)
            self.assertEqual([next(k for k in range(3) if C.third("i", k)(r)) for r in range(1, n + 1)], [0] * 5 + [1] * 5 + [2] * 4)
            S.rank = lambda c, k: None
            self.assertFalse(C.third("i", 2)(1))
        finally:
            S.rank = old


if __name__ == "__main__":
    unittest.main()
