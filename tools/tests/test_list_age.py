import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import list_age_study as A  # noqa: E402


class TestAge(unittest.TestCase):
    def test_gap(self):
        on = [10, 11, 14, 25]
        self.assertEqual({k: v[0] for k, v in A.ages(on, 5).items()}, {10: 1, 11: 2, 14: 5, 25: 1})
        self.assertEqual({k: v[0] for k, v in A.ages(on, 0).items()}, {10: 1, 11: 2, 14: 1, 25: 1})
        self.assertEqual({k: v[0] for k, v in A.ages(on, 5, True).items()}, {10: 1, 11: 2, 14: 3, 25: 1})

    def test_start_unknown(self):
        self.assertFalse(A.ages([5], 5)[5][1])      # 前面只看得到 5 天，不夠確認
        self.assertTrue(A.ages([6], 5)[6][1])

    def test_uses_previous_close_only(self):
        d = [dt.date(2026, 1, 1) + dt.timedelta(k) for k in range(20)]
        uni = {(x, "Z") for x in d} | {(d[8], "S"), (d[9], "S"), (d[10], "S")}
        r = {"day": d[10], "sym": "S", "prev": .05, "trap": False, "r": {"blind": 0.0}}
        self.assertEqual(A.attach([r], uni)[0]["age"], [2, 2, None, 2])   # 進場當天（d[10]）上榜不算進去

    def test_enough_window(self):
        d = [dt.date(2022, 1, 1) + dt.timedelta(k) for k in range(60)]
        cal = {x: i for i, x in enumerate(d)}
        self.assertTrue(A.enough(d[15:40], cal, d[40]))                # 連續
        self.assertTrue(A.enough(d[15:30] + d[33:40], cal, d[40]))     # 少 3 天，還在 25 天內
        self.assertFalse(A.enough(d[:10] + d[28:40], cal, d[40]))      # 前面是另一段
        self.assertFalse(A.enough(d[30:40], cal, d[40]))

    def test_cost(self):
        p, x = 100, 97
        f = lambda k: (p - x - A.FULL * k * (p + x) - A.TAX * p) / p      # noqa: E731
        self.assertAlmostEqual(A.cheap(f(1)), f(.2))


if __name__ == "__main__":
    unittest.main()
