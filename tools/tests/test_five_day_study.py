import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import five_day_study as V  # noqa: E402

FLAT = [(100, 100.5, 99.5, 100)] * 21


def case(last: list, p: float = 100, adr: float = .04) -> dict:
    return {"k": (FLAT + last)[-26:], "p": p, "f": {"adr": adr}}


class TestFiveDay(unittest.TestCase):
    PEAK = [(101, 110, 100, 103), (103, 104, 100, 101), (101, 102, 97, 98), (98, 100, 96, 97), (97, 102, 97, 101)]   # 4 天前出高留影線，昨天反彈沒過

    def test_shadow(self):
        self.assertTrue(V.shadow((101, 110, 100, 103)))
        self.assertFalse(V.shadow((101, 104, 100, 103)))                          # 影線不到 1/3
        self.assertFalse(V.shadow((100, 100.9, 99.9, 100)))                       # 不到股價 1%

    def test_below(self):
        v = case(self.PEAK, 101)
        self.assertEqual(V.peaks(v["k"]), [(5, 103, 110)])
        self.assertEqual(V.below(v), (True, True, True))
        self.assertEqual(V.below(case(self.PEAK, 105)), (True, False, True))      # 今天在影線裡，昨天收在下面
        y = [(100, 100.5, 99.5, 100)] * 4 + [(101, 110, 100, 104)]                    # 昨天才出高：只看得出 B
        self.assertEqual([V.below(case(y, p)) for p in (103, 105)], [(False, True, True), (False, False, True)])
        self.assertEqual(V.below(case([(100, 100.5, 99.5, 100)] * 5)), (False, False, False))

    def test_early_and_shapes(self):
        v = case(self.PEAK)
        self.assertEqual((V.early(v), V.topped(v), V.shape(v)["age"]), (True, True, 5))
        n = dict(V.SHAPES)
        hit = {k for k, fn in V.SHAPES if fn(V.shape(v))}
        self.assertTrue({"5 天最高在 4～5 天前", "昨收離 5 天最高 1 個日振幅以上", "前 4 天高點一天比一天低，昨天也沒過"} <= hit)
        self.assertFalse({"5 天最高在昨天", "昨天跳空（最低高過前天最高）", "連漲 3 天以上"} & hit)
        up = case([(100 + i, 102 + i, 100 + i, 102 + i) for i in range(5)])
        self.assertFalse(V.early(up))
        self.assertTrue(n["5 天最高在昨天"](V.shape(up)) and n["低點一天比一天高（連 4 天）"](V.shape(up)) and n["連漲 3 天以上"](V.shape(up)))
        self.assertEqual(len(n), 14)


if __name__ == "__main__":
    unittest.main()
