import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import lab_sweep as W  # noqa: E402


def bars(x):
    return [(i, *q, 100) for i, q in enumerate(x)]


# 昨天：低點 100，之後往上；今天照影片走：跌破 100 → 收回 → 站上小高點 → 拉回碰最後一根黑 K → 紅 K 收過前一根高
Y = [(104, 105, 103, 104), (104, 104.5, 102, 102.5), (102.5, 103, 101, 101.5), (101.5, 102, 100, 101), (101, 103, 100.8, 102.8), (102.8, 104, 102, 103.8), (103.8, 105, 103, 104), (104, 104.6, 103.5, 104.2)]
T = [(103.4, 103.5, 102.5, 103), (103, 103.2, 102, 102.4),
     (102.4, 103.6, 102.2, 103.2), (103.2, 103.4, 101.5, 101.8), (101.8, 102, 100.9, 101.2),
     (101.2, 101.3, 99, 99.5),                                                  # 5 掃（破 100）
     (99.5, 101, 99.4, 100.8),                                                  # 6 收回 → ①
     (100.8, 101.2, 100.2, 100.5),                                              # 7 黑 K＝需求區 100.2～101.2
     (100.5, 102.8, 100.4, 102.7), (102.7, 104.3, 102.6, 104.1),                # 9 收過小高點 103.6 → ②
     (104.1, 104.2, 102.5, 102.6), (102.6, 102.7, 101, 101.3),                  # 11 碰需求區
     (101.3, 103, 101.2, 102.9)]                                                # 12 紅 K 收過前一根高 → ③


class TestSweep(unittest.TestCase):
    def seq(self, side=1, kind="y", y=Y, t=T):
        m = lambda x: bars([q if side > 0 else (-q[0], -q[2], -q[1], -q[3]) for q in x])
        B = W.flip(m(y), side) + W.flip(m(t), side)
        return W.events(B, len(y), kind)

    def test_video_example(self):
        E = self.seq()
        self.assertEqual([(n - len(Y), s) for n, s, _ in E], [(6, 1), (9, 2), (12, 3)])
        self.assertEqual({(e["ext"], e["level"]) for _, _, e in E}, {(99, 100)})

    def test_short_is_mirror(self):
        self.assertEqual(self.seq(1), self.seq(-1))

    def test_wick_is_not_break(self):
        t = [q if i != 9 else (102.7, 104.3, 102.6, 103.5) for i, q in enumerate(T)][:10]
        self.assertEqual([s for _, s, _ in self.seq(t=t)], [1])                 # 只有影線過小高點，不算 ②

    def test_too_late_reclaim(self):
        t = T[:6] + [(99.5, 99.8, 99.2, 99.5)] * 7 + [(99.5, 101, 99.4, 100.8)]
        self.assertEqual(self.seq(t=t), [])

    def test_swing_level(self):
        self.assertEqual([(n - len(Y), s) for n, s, _ in self.seq(kind="s3")], [(6, 1), (9, 2), (12, 3)])

    def test_no_peek(self):
        """任一時間點只給到當下，結果都和整天看完再切一樣。"""
        R = random.Random(7)
        for _ in range(60):
            p, B = 100., []
            for _ in range(90):
                o = p
                p += R.gauss(0, .6)
                B.append((o, max(o, p) + abs(R.gauss(0, .3)), min(o, p) - abs(R.gauss(0, .3)), p))
            for kind in ("s3", "s6", "y"):
                full = W.events(B, 45, kind)
                for n in range(46, 91, 4):
                    self.assertEqual(W.events(B[:n], 45, kind), [e for e in full if e[0] < n])

    def test_now_and_stop(self):
        class C:
            pass
        c = C()
        c.y, c.bars = bars(Y), bars(T)
        e = W.now(c, 1, "y", 3)
        self.assertEqual((e["ext"], e["level"]), (99, 100))
        self.assertAlmostEqual(e["stop"], 98.9)
        self.assertIsNone(W.now(c, 1, "y", 2))
        c.y, c.bars = (bars([(200 - a, 200 - d, 200 - b, 200 - e) for a, b, d, e in x]) for x in (Y, T))
        e = W.now(c, -1, "y", 3)
        self.assertEqual((e["ext"], e["level"]), (101, 100))
        self.assertAlmostEqual(e["stop"], 101.5)

    def test_clock_not_reset_by_new_low(self):
        t = T[:5] + [(101.2, 101.3, 99 - .1 * i, 99.5) for i in range(7)] + [(99.5, 101, 99.4, 100.8)]
        self.assertEqual(self.seq(t=t), [])


if __name__ == "__main__":
    unittest.main()
