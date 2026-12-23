import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import neck_draw as N  # noqa: E402
from market_data import Bar  # noqa: E402

T0 = 1767229200                                                                  # 2026-01-01 09:00 台北


def raw(n, jump=None):
    return [Bar(T0 + 86400 * d + 300 * i, p, p + 1, p - 1, p, 7) for d in range(n) for p in [100 if jump is None or d < jump else 60] for i in range(54)]


class TestDraw(unittest.TestCase):
    def test_no_lookahead(self):
        bs = raw(220)
        day = dt.date(2026, 1, 1) + dt.timedelta(days=210)
        for b in [i for i, b in enumerate(bs) if b.time(8).date() >= day]:
            bs[b] = Bar(bs[b].ts, 999, 999, 999, 999, 7)
        p = N.pack(bs, day)
        self.assertEqual(p["pc"], 100)
        self.assertTrue(all(r[2] < 999 for k in ("m15", "m60", "dk") for r in p[k]))
        self.assertEqual((len(p["dk"]), p["dk"][-1][0], p["m15"][0][0], p["dk"][0][5]), (210, 0, 59, 54 * 7))

    def test_rejects_short_or_jump(self):
        self.assertIsNone(N.pack(raw(100), dt.date(2027, 1, 1)))
        self.assertIsNone(N.pack(raw(220, 150), dt.date(2027, 1, 1)))


if __name__ == "__main__":
    unittest.main()
