import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import line_scale_study as S  # noqa: E402
from market_data import Bar  # noqa: E402

T0 = 1798074000                                                                  # 2026-12-24 09:00


def day(px, step=5):
    return [Bar(T0 + i * step * 60, *map(float, p), 1000.0) for i, p in enumerate(px)]


# 線 100、110（每格 10）。第 1 次碰 100、退到 97、再碰一次站上
V = day([(98, 99, 97.5, 98.5), (98.5, 100.5, 98.4, 99.5), (99.5, 99.6, 97, 97.2), (97.2, 100.6, 97, 100.4), (100.4, 103, 100, 102.8)])


class TestScale(unittest.TestCase):
    def test_touch_and_turn(self):
        t = S.touches(V, 98, 100, 10)
        self.assertEqual([(i, x, c) for i, x, c in t], [(1, 100, 1), (3, 100, 2)])
        self.assertEqual([S.turn(V, i, x, 2.5) for i, x, _ in t], [1, 0])

    def test_near_touch_not_counted_twice(self):
        v = day([(98, 100.2, 98, 99), (99, 100.3, 98.5, 99.9), (99.9, 100.1, 99, 99.2)])   # 沒離開 1/4 格
        self.assertEqual(len(S.touches(v, 98, 100, 10)), 1)

    def test_limit_short(self):
        r = S.trades(V, V, 5, 98, 100, 10, S.HOWS[0], 1, "抱到 13:20")
        self.assertEqual(len(r), 1)                                              # 第 1 次碰；停損 100.5＋1 檔＝101，第 5 根碰到
        self.assertEqual(r[0][2], "stop")
        self.assertAlmostEqual(r[0][0], -.01)
        r = S.trades(V, V, 5, 98, 100, 10, S.HOWS[1], 1, "抱到 13:20")            # 第 2 次碰：停損 100.6 進位 101 再＋1 檔
        self.assertEqual([x[2] for x in r], ["stop"])

    def test_shift_on_tick(self):
        self.assertEqual([S.shift(153, 7, q, 200) for q in S.SH], [153, 155, 157, 158])
        self.assertAlmostEqual(S.shift(77, 4.225, .25, 102), 78)                 # 1.056 → 對齊 0.5 檔

    def test_target_first_line(self):
        v = V[:2] + day([(0, 0, 0, 0)] * 2 + [(99, 99, 89, 90)])[2:]
        r = S.trades(v, v, 5, 98, 100, 10, S.HOWS[0], 3, S.MAIN[1])
        self.assertEqual((r[0][2], round(r[0][0], 6)), ("target", .1))


if __name__ == "__main__":
    unittest.main()
