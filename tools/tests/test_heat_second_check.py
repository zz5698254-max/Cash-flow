import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import heat_second_check as H  # noqa: E402

D = [dt.date(2024, 1, 1) + dt.timedelta(k) for k in range(40)]


class TestHeat(unittest.TestCase):
    def test_diff_same_day_is_one_group(self):
        a, b = [(D[k], .01 + .001 * (k % 3)) for k in range(9)], [(D[20 + k], .001 * (k % 3)) for k in range(9)]
        m, t = H.diff(a, b)
        self.assertAlmostEqual(m, .01)
        m2, t2 = H.diff([(d, v) for d, v in a for _ in range(4)], [(d, v) for d, v in b for _ in range(4)])
        self.assertAlmostEqual(m2, .01)
        self.assertAlmostEqual(t, t2)                                           # 同一天重複四次不會讓 t 變大

    def test_split_by_gate_and_heat(self):
        base = {(dt.date(2024, 1, 2), "a"): (1, 2, .01), (dt.date(2024, 1, 3), "b"): (1, 2, .02), (dt.date(2026, 1, 5), "c"): (1, 2, .03), (dt.date(2024, 1, 4), "d"): (1, 2, .04)}
        heat = {"2024-01-02": {"up": .49}, "2024-01-03": {"up": .5}, "2026-01-05": {"up": .1}}
        self.assertEqual(H.split(base, heat, "B"), ([(dt.date(2024, 1, 2), .01)], [(dt.date(2024, 1, 3), .02)]))  # 沒有冷熱資料的不算
        self.assertEqual(H.split(base, heat, "C"), ([(dt.date(2026, 1, 5), .03)], []))

    def test_verdict_needs_all(self):
        up = [(D[k], .01 + .001 * (k % 3)) for k in range(15)]
        lo = [(D[20 + k], -.01 + .001 * (k % 3)) for k in range(15)]
        self.assertTrue(H.verdict((up, lo), (up, lo))["有用"])
        self.assertTrue(H.verdict((up, lo), (up, lo))["熱的可以不做"])
        self.assertFalse(H.verdict((up, lo), (lo, up))["有用"])


if __name__ == "__main__":
    unittest.main()
