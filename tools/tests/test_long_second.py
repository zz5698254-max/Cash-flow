import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import intraday as I  # noqa: E402
import long_second_study as L  # noqa: E402
import zone_tactics as T  # noqa: E402
from market_data import Bar  # noqa: E402

T0 = int(dt.datetime(2026, 12, 1, 1, 0, tzinfo=dt.timezone.utc).timestamp())


def ctx(rows, pc):
    return I.DayCtx(dt.date(2026, 12, 1), [Bar(T0 + 300 * k, *r, 1000) for k, r in enumerate(rows)], prev_close=pc)


class TestLongSecond(unittest.TestCase):
    Z = [(98.0, 100.0, 5, "20天")]

    def test_rh(self):
        c = ctx([(101, 101, 99, 99.5), (99.5, 101, 99.4, 100.5), (100.5, 100.8, 99.2, 100.4), (100.5, 103, 100.4, 103)], 102)
        e = L.setup_long(c, self.Z, "RH")
        self.assertEqual((e.i_sig, e.side), (2, 1))
        self.assertAlmostEqual(e.stop, 97.9)                  # 下緣 98 比最低 99 低 → 98 往下 1 檔
        t = T.trade(c, e)
        self.assertEqual((t["entry"], t["exit"], t["why"]), (100.5, 103, "time"))

    def test_cancel(self):
        broke = ctx([(101, 101, 99, 99.5), (99.5, 101, 99.4, 100.5), (100.5, 100.8, 98.5, 100.4), (100, 101, 100, 101)], 102)
        self.assertIsNone(L.setup_long(broke, self.Z, "RH"))   # 二站破了一站的低
        down = ctx([(101, 101, 97, 97.5), (97.5, 101, 97.4, 100.5), (100.6, 101, 100.5, 101)], 102)
        self.assertIsNone(L.setup_long(down, self.Z, "RH"))    # 收破下緣

    def test_tick_restored(self):
        L.setup_long(ctx([(101, 101, 99, 99.5)], 102), self.Z, "RN")
        self.assertIs(T.ceil_tick, I.ceil_tick)


if __name__ == "__main__":
    unittest.main()
