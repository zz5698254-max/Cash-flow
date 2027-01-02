import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import second_lock_study as S  # noqa: E402


class TestLock(unittest.TestCase):
    def test_reach_only_before_entry(self):
        b = [(0, 0, 0, 0, 103, 1), (1, 0, 0, 0, 105, 1), (2, 0, 0, 0, 107, 1)]
        self.assertEqual(S.reach(b, 3, 100, .05), 1)
        self.assertIsNone(S.reach(b, 2, 100, .07))                               # 進場那根不能看

    def test_judge(self):
        D = [dt.date(2024, 1, 1) + dt.timedelta(k) for k in range(60)]
        mk = lambda k, risk, r, lock: {"day": D[k], "risk": risk, "r": r + .001 * (k % 3), "lock": lock}  # noqa: E731
        x = [mk(k, True, -.02, k % 2 == 0) for k in range(30)] + [mk(30 + k, False, .01, False) for k in range(30)]
        self.assertTrue(S.judge(x, x)["值得往下驗"])
        y = [{**v, "r": -v["r"]} for v in x]
        self.assertFalse(S.judge(y, y)["值得往下驗"])


if __name__ == "__main__":
    unittest.main()
