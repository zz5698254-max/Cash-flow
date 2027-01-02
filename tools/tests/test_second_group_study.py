import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import second_group_study as S  # noqa: E402

D = [dt.date(2022, 1, 1) + dt.timedelta(k) for k in range(300)]


def mk(k, above, r, lock=0, chg=.05, up3=0):
    return {"day": D[k], "sym": str(k), "main": k % 2 == 0, "chg": chg, "y": {"above": above, "lock": lock, "up3": up3, "n": 8}, "r": r + .001 * (k % 3), "lock": False, "stop": False}


class TestSecondGroup(unittest.TestCase):
    def test_splits(self):
        f = dict(S.SPLITS)
        self.assertTrue(f["跟漲｜龍頭"](mk(0, 1, 0)))
        self.assertFalse(f["跟漲｜龍頭"](mk(0, 0, 0)))
        self.assertTrue(f["龍頭漲停自己沒有｜其他"](mk(0, 1, 0, lock=1)))
        self.assertFalse(f["龍頭漲停自己沒有｜其他"](mk(0, 1, 0, lock=1, chg=.099)))
        self.assertFalse(f["第二強｜其他"](mk(0, 2, 0)))
        self.assertTrue(f["族群一起漲｜其他"](mk(0, 2, 0, up3=4)))

    def test_judge(self):
        f = dict(S.SPLITS)["跟漲｜龍頭"]
        x = [mk(k, 1, .01) for k in range(150)] + [mk(k, 0, -.01) for k in range(150, 300)]
        self.assertTrue(S.judge(x, f)["過"])
        self.assertFalse(S.judge([{**v, "r": -v["r"]} for v in x], f)["過"])
        self.assertFalse(S.judge(x[:90] + x[150:], f)["過"])                     # 左邊不到 100 筆


if __name__ == "__main__":
    unittest.main()
