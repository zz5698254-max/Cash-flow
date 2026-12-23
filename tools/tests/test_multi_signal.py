import datetime as dt
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import intraday as I  # noqa: E402
import multi_signal_study as M  # noqa: E402
import zone_tactics as T  # noqa: E402
from market_data import Bar  # noqa: E402

T0 = 1767229200                                                                  # 2026-01-01 09:00 台北


def ctx(rows):
    return I.DayCtx(dt.date(2026, 1, 1), [Bar(T0 + 300 * i, *r, 10) for i, r in enumerate(rows)], 98.0)


ONE = [(98, 100.5, 98, 100.2), (100.2, 100.4, 99.2, 99.4), (99.4, 100.2, 99, 99.3)]      # 碰進、收破、二攻沒過


class TestMulti(unittest.TestCase):
    def test_finds_second_time(self):
        c = ctx(ONE + ONE + [(99, 99, 98, 98.5)])
        self.assertEqual([e.i_sig for e in M.signals(c, [(100, 102, 9, "20天")], "RH")], [2, 5])

    def test_first_same_as_official(self):
        rnd, zs = random.Random(3), [(100, 101.7, 9, "20天"), (102.5, 104, 9, "20天"), (97, 98.5, 9, "長期")]
        hit = 0
        for _ in range(400):
            p, rows = 99.0, []
            for _ in range(50):
                q = p + rnd.uniform(-.9, .9)
                rows.append((p, max(p, q) + rnd.random() * .5, min(p, q) - rnd.random() * .5, q))
                p = q
            c = ctx(rows)
            for m in ("RH", "RN"):
                a, b = M.signals(c, zs, m, 120), T.setup_second(c, zs, m, 120)
                self.assertEqual(a[0].i_sig if a else None, b.i_sig if b else None)
                if b:
                    hit += 1
                    self.assertEqual(a[0].stop, b.stop)
        self.assertGreater(hit, 100)

    def test_label(self):
        s = lambda i, j, px: {"i": i, "j": j, "px": px}                          # noqa: E731
        a = M.label([s(2, 5, 100), s(3, 50, 99), s(6, 50, 101), s(8, 50, 98)])
        self.assertEqual([x["st"] for x in a], ["first", "win", "lose", "win"])
        self.assertEqual([x["solo"] for x in a], [True, False, True, False])


if __name__ == "__main__":
    unittest.main()
