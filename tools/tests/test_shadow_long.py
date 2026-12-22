import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import intraday as I  # noqa: E402
import shadow_long_study as S  # noqa: E402
import zone_tactics as T  # noqa: E402
from market_data import Bar  # noqa: E402

T0 = int(dt.datetime(2026, 12, 1, 1, 0, tzinfo=dt.timezone.utc).timestamp())


def ctx(rows, pc):
    return I.DayCtx(dt.date(2026, 12, 1), [Bar(T0 + 300 * k, *r, 1000) for k, r in enumerate(rows)], prev_close=pc)


class TestShadowLong(unittest.TestCase):
    Z = [(98.0, 100.0, 5, "20天")]

    def test_shadow(self):
        self.assertTrue(S.shadow((100, 106, 99, 102)))
        self.assertFalse(S.shadow((102, 106, 99, 100)))          # 黑 K
        self.assertFalse(S.shadow((100, 104, 99, 103)))          # 影線短
        self.assertFalse(S.shadow((100, 100.8, 99.9, 100.1)))    # 影線不到 1%

    def test_break_and_hold(self):
        c = ctx([(99, 99.8, 98.5, 99.5), (99.5, 101, 99.5, 100.5), (100.5, 101.5, 100.5, 101),
                 (101, 101, 99.4, 99.8), (99.8, 101, 99.6, 100.5), (100.5, 102, 100.5, 102)], 99)
        e = S.zone_entries(c, self.Z)
        self.assertEqual(e["brk"].i_sig, 1)
        self.assertAlmostEqual(e["brk"].stop, 97.9)
        self.assertEqual(e["hold"].i_sig, 4)
        self.assertAlmostEqual(e["hold"].stop, 99.3)             # 拉回最低 99.4 往下 1 檔
        self.assertNotIn("hold3", e)                             # 第 3 根收回區間裡

    def test_hold3_and_cancel(self):
        up = ctx([(99, 101, 99, 100.5), (100.5, 101, 100.2, 100.8), (100.8, 102, 100.6, 101), (101, 102, 101, 102)], 99)
        e = S.zone_entries(up, self.Z)
        self.assertEqual((e["brk"].i_sig, e["hold3"].i_sig), (0, 2))
        self.assertNotIn("hold", e)                              # 沒拉回
        dn = ctx([(99, 101, 99, 100.5), (100.5, 100.5, 97, 97.5), (97.5, 99, 97.5, 98.5)], 99)
        self.assertEqual(set(S.zone_entries(dn, self.Z)), {"brk"})

    def test_opening_range(self):
        c = ctx([(100, 101, 99, 100), (100, 101.5, 100, 101), (101, 102, 100.8, 101.5), (102, 103, 101, 103)], 100)
        e = S.or_entry(c, 1)
        self.assertEqual(e.i_sig, 2)                             # 第 2 根只有影線過、收盤沒過
        self.assertAlmostEqual(e.stop, 98.9)
        self.assertEqual(T.trade(c, e)["entry"], 102)
        r, why = S.or_touch(c, 110)
        self.assertEqual(why, "time")
        self.assertAlmostEqual(r, S.Z.net_ret(101.5, 103, 1))    # 碰 101＋0.5 就買
        self.assertIsNone(S.or_touch(c, 101))                    # 買在漲停價以上不算

    def test_box(self):
        h = [(0, 0, 0, x) for x in (90, 100, 102, 101)]
        self.assertTrue(S.box(h))
        self.assertFalse(S.box(h, 4))
        self.assertFalse(S.box(h, 3, 0.017))
        c = ctx([(100, 101.5, 100, 101), (101, 103, 101, 102.5), (102.5, 105, 102.5, 104.5)] + [(104.5, 106, 104, 105.5)] * 8, 101)
        c.hist = [Bar(0, 100, 101, 99, 100, 1), Bar(0, 101, 104, 100, 102, 1), Bar(0, 101, 102, 100, 101, 1)]
        r = S.day_box(c, self.Z)
        self.assertAlmostEqual(r["cbrk"], S.Z.net_ret(102.5, 105.5, 1))   # 收過 3 天最高收盤 102
        self.assertAlmostEqual(r["hbrk"], S.Z.net_ret(104.5, 105.5, 1))   # 收過上影線最高 104


if __name__ == "__main__":
    unittest.main()
