import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import copper_study as C  # noqa: E402


def bars(jump):
    """每天一根，平常上下 1%，第 jump 根漲 10%。"""
    c, out = 100., []
    for i in range(130):
        c *= 1.1 if i == jump else (1.01 if i % 2 else 1 / 1.01)
        out.append((dt.date(2025, 1, 1) + dt.timedelta(days=i), c))
    return out


class TestCopper(unittest.TestCase):
    def test_events(self):
        i = (dt.date(2025, 4, 15) - dt.date(2025, 1, 1)).days
        self.assertEqual(C.events(bars(i), .05), [i])
        self.assertEqual(C.events(bars(i), None, 4), [i])
        j = (dt.date(2025, 4, 30) - dt.date(2025, 1, 1)).days
        self.assertEqual(C.events(bars(j), .05), [])                           # 月底可能是換約，不算

    def test_fwd_stat(self):
        B = bars(100)
        self.assertAlmostEqual(C.fwd(B, 99, 1), .1)
        self.assertIsNone(C.fwd(B, 129, 1))
        d = dt.date(2025, 1, 1)
        n, m, _ = C.stat([(d, .1), (d, .3), (d + dt.timedelta(1), 0.), (d + dt.timedelta(2), .1)])
        self.assertEqual((n, round(m, 3)), (4, .125))


if __name__ == "__main__":
    unittest.main()
