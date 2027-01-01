import datetime as dt
import os
import sys
import unittest
from array import array
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import lab_group as G  # noqa: E402


def stock(o, cl, hi=None, vw=None):
    cl = list(cl) + [cl[-1]] * (G.SLOTS - len(cl))
    hi = hi or [max([o] + cl[:i + 1]) for i in range(G.SLOTS)]
    return o, array("f", cl), array("f", hi), array("f", vw or [0.] * G.SLOTS)


class TestTable(unittest.TestCase):
    def row(self, t, i):
        return dict(zip(G.F, t[i * len(G.F):(i + 1) * len(G.F)]))

    def test_rank_and_strength(self):
        me = stock(100, [101])                                                  # +1%
        P = [(100, stock(100, [110])), (100, stock(100, [104])), (100, stock(100, [99]))]
        f = self.row(G.table(me, 100, P), 0)
        self.assertEqual((f["n"], f["above"], f["below"], f["lock"], f["up3"]), (3, 2, 1, 1, 2))
        self.assertAlmostEqual(f["mean"], .13 / 3, 5)
        self.assertAlmostEqual(f["top"], .10, 5)
        self.assertAlmostEqual(f["breadth"], 2 / 3, 5)

    def test_no_future(self):
        a = [(100, stock(100, [101, 102, 103, 104])), (50, stock(50, [51, 52, 53, 54])), (20, stock(20, [20, 20, 21, 21]))]
        b = [(100, stock(100, [101, 102, 90, 80])), (50, stock(50, [51, 52, 40, 40])), (20, stock(20, [20, 20, 22, 18]))]
        x, y = G.table(stock(10, [10, 10.1, 11, 11]), 10, a), G.table(stock(10, [10, 10.1, 9, 9]), 10, b)
        n = 2 * len(G.F)
        self.assertEqual(x[:n], y[:n])
        self.assertNotEqual(x[n:2 * n], y[n:2 * n])


class TestPeers(unittest.TestCase):
    def test_near_finds_the_twin(self):
        import random
        R = random.Random(1)
        m = [0.] * 80
        a = [R.gauss(0, .02) for _ in m]
        b = [v + R.gauss(0, .002) for v in a]
        z = [R.gauss(0, .02) for _ in m]
        U = {"a": G.unit(a, m, 79), "b": G.unit(b, m, 79), "z": G.unit(z, m, 79)}
        g = G.near(U["a"], U, "a")
        self.assertEqual(g[0][1], "b")
        self.assertGreater(g[0][0], .95)
        self.assertNotIn("a", [s for _, s in g])

    def test_unit_stops_at_yesterday(self):
        r = [.01 * (i % 5) for i in range(90)]
        q = r[:80] + [.1] * 10
        self.assertEqual(G.unit(r, [0.] * 90, 79), G.unit(q, [0.] * 90, 79))

    def test_big_jump_is_not_a_return(self):
        days = [dt.date(2025, 1, d) for d in (2, 3, 6)]
        R, _ = G.returns(days, {"x": {0: (100, 1), 1: (50, 1), 2: (51, 1)}})
        self.assertEqual(R["x"][1], 0.)
        self.assertAlmostEqual(R["x"][2], .02)


class TestAt(unittest.TestCase):
    def test_only_this_bar(self):
        d = dt.date(2025, 1, 6)
        t = G.table(stock(100, [101, 102, 103]), 100, [(100, stock(100, [100 + k, 101 + k, 102 + k])) for k in range(3)])
        G._D["A"] = {"v": G.version(), "x": {(d, "s"): (t, None)}, "m": {d: [(.01 * i, .5) for i in range(G.SLOTS)]}, "y": {}}
        try:
            c = SimpleNamespace(day=d, sym="s", pc=100, i=1, bars=[(0, 100, 101, 100, 101, 1), (1, 101, 102, 101, 102, 1)])
            f = G.at(c)
            self.assertAlmostEqual(f["mean"], .02, 5)
            self.assertAlmostEqual(f["mkt"], .01)
            self.assertAlmostEqual(f["rel"], 0., 5)
            self.assertIsNone(G.at(c, "i"))
            c.sym = "none"
            self.assertIsNone(G.at(c))
        finally:
            G._D.clear()


if __name__ == "__main__":
    unittest.main()
