import datetime as dt
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import lab_mkt as K  # noqa: E402


class TestState(unittest.TestCase):
    def day(self, mv):
        return {f"{1000 + i}.TW": [1e6, 100 * (1 + m)] for i, m in enumerate(mv)}

    def test_counts(self):
        mv = [.10] * 5 + [.01] * 45 + [-.01] * 60 + [0.] * 10 + [.5] * 3       # 最後 3 檔是減資那種，不算
        s = K.state(self.day([0.] * len(mv)), self.day(mv))
        self.assertAlmostEqual(s["up"], 50 / 120)
        self.assertEqual(s["lim"], 5)

    def test_small_turnover_is_ignored(self):
        a, b = self.day([0.] * 150), self.day([.01] * 150)
        for k in list(b)[:50]:
            b[k][0] = 10
        b[list(b)[0]][1] = 90
        self.assertEqual(K.state(a, b)["up"], 1.)
        self.assertIsNone(K.state(a, dict(list(b.items())[:60])))

    def test_yday_is_keyed_by_the_next_session(self):
        K._D.update({"v": K.version(), "x": {"2025-01-06": {"up": .4, "lim": 3, "mean": 0.}}})
        try:
            self.assertEqual(K.yday(SimpleNamespace(day=dt.date(2025, 1, 6)))["up"], .4)
            self.assertIsNone(K.yday(SimpleNamespace(day=dt.date(2025, 1, 3))))
        finally:
            K._D.clear()


if __name__ == "__main__":
    unittest.main()
