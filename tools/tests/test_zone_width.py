import datetime as dt
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import intraday as I  # noqa: E402
import zone_tactics as T  # noqa: E402
import zone_width_study as W  # noqa: E402
from market_data import Bar  # noqa: E402

T0 = 1767229200                                                                  # 2026-01-01 09:00 台北


def walk(rnd, n=50, p=99.0):
    out = []
    for i in range(n):
        q = p + rnd.uniform(-.9, .9)
        out.append(Bar(T0 + 300 * i, p, max(p, q) + rnd.random() * .5, min(p, q) - rnd.random() * .5, q, 10))
        p = q
    return out


class TestWidth(unittest.TestCase):
    def test_core(self):
        self.assertEqual(W.core([1, 5, 5.1, 5.2, 9], 0, 10, .6), (5, 5.2))
        self.assertEqual(W.core([1, 5, 5.1, 5.2, 9], 0, 10, 1), (1, 9))

    def test_trace_gives_official_stop(self):
        rnd, zs, hit = random.Random(4), [(100, 101.7, 9, "20天")], 0
        for _ in range(500):
            bs = walk(rnd)
            c = I.DayCtx(dt.date(2026, 1, 1), bs, 98.9)
            for m in ("RH", "RN"):
                e = T.setup_second(c, zs, m, 120)
                if e:
                    hit += 1
                    ext, att = W.trace(bs, 98.9, zs[0], e.i_sig, m[1])
                    self.assertAlmostEqual(W.up1(max(ext, 101.7)), e.stop)
                    self.assertLessEqual(att, ext)
        self.assertGreater(hit, 60)

    def test_redraw_same_and_narrow(self):
        days = [walk(random.Random(k), 18) for k in range(25)]
        z = W.Rec(days)
        W.REC.clear()
        a = z.pick(2, 25, 1.7, 0.0, 4)
        self.assertEqual([x[:3] for x in W.draw(100, 100, .017, (4, 8))], a)
        self.assertTrue(all(abs(x[1] - x[0] - .8) < 1e-9 for x in W.draw(100, 100, .008, (4, 8))))
        n = len(z.prices(2, 25, True))
        self.assertTrue(0 < n < len(z.prices(2, 25)))
        self.assertTrue(all(x[2] <= n for x in W.draw(100, 100, .01, (3, 5), True)))
        W.REC.clear()


if __name__ == "__main__":
    unittest.main()
