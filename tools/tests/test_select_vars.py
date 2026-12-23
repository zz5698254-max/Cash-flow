import datetime as dt
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import select_vars_study as S  # noqa: E402
from market_data import Bar  # noqa: E402

T0 = 1767229200                                                                  # 2026-01-01 09:00 台北
D = [dt.date(2026, 1, k) for k in (1, 2)]


class TestVars(unittest.TestCase):
    def test_blend_cap_weighted(self):
        cl = {"A": {D[0]: {53: 100}, D[1]: {0: 110, 5: 120}}, "B": {D[0]: {53: 10}, D[1]: {0: 10}}}
        m = S.blend(cl, {"A": 1, "B": 10})[D[1]]                                 # 市值各 100
        self.assertAlmostEqual(m[0], .05)
        self.assertAlmostEqual(m[4], .05)                                        # 沒成交沿用前一個價
        self.assertAlmostEqual(m[53], .10)

    def test_big_no_lookahead(self):
        bs = [Bar(T0 + 300 * i, 10, 10, 10, 11 if i == 2 else 9, v) for i, v in enumerate([10, 10, 50, 10, 999])]
        pf = {5 * i: 10 for i in range(5)}
        self.assertEqual(S.big(bs, pf, 3, 1), (5.0, True, 5.0))                  # 第 5 根的 999 還沒發生
        self.assertAlmostEqual(S.big(bs, pf, 3, 3)[0], 70 / 30)                  # 15 分 K 只算收完的
        self.assertEqual(S.big(bs, pf, 1, 3), (None, None, None))

    def test_quintile_and_score(self):
        rnd = random.Random(1)
        rows = [{"day": dt.date(2025, 1, 1) + dt.timedelta(days=k), "x": k % 10, "second": (k % 10 - 5) / 100 + rnd.gauss(0, .01)} for k in range(700)]
        z = S.q(rows, "x", "second", 5, dt.date(2026, 1, 1))
        self.assertGreater(z["d"][1], 5)
        self.assertTrue(z["g"][0][1] < z["g"][4][1])
        self.assertIn("高的好", S.score(rows, [("x", "測試", "x")], "second", dt.date(2026, 1, 1))[0])


if __name__ == "__main__":
    unittest.main()
