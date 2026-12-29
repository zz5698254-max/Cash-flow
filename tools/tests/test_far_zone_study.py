import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import far_zone_study as F  # noqa: E402
from intraday import DayCtx  # noqa: E402
from market_data import Bar  # noqa: E402

T0 = int(dt.datetime(2026, 12, 18, 9, tzinfo=dt.timezone(dt.timedelta(hours=8))).timestamp())
PX = [(98, 99, 97.5, 98.5), (98.5, 100.8, 98.4, 100.5), (100.5, 101, 99.2, 99.5), (99.5, 100.4, 99.4, 100.2),
      (100.2, 100.5, 99.3, 99.6), (99.6, 99.8, 98, 98.2), (98.2, 98.5, 97, 97.4)]


def ctx(pc):
    d = [Bar(T0 - 86400 * (121 - k), 90, 91, 89, 90, 1) for k in range(119)] + [Bar(T0 - 86400, pc, pc, pc, pc, 1)]
    return DayCtx(dt.date(2026, 12, 18), [Bar(T0 + 300 * i, *x, 1) for i, x in enumerate(PX)], pc, hist=d)


class TestFarZone(unittest.TestCase):
    def test_take(self):
        s = F.take(ctx(98), [(100, 102, 9, "遠期")])
        self.assertEqual((s["px"], s["ex"], s["stop"], s["par"], s["up"], s["over"]), (99.6, 97.4, False, True, True, False))
        self.assertAlmostEqual(s["r"], (99.6 - 97.4 - .000285 * 197 - .0015 * 99.6) / 99.6)
        self.assertFalse(F.take(ctx(99.7), [(100, 102, 9, "遠期")])["par"])
        self.assertIsNone(F.take(ctx(98), []))

    def test_day_needs_history_and_drops_overlap(self):
        cur = [(100, 102, 9, "20天")]
        F.REC.update(far=[(101, 103, 9), (105, 107, 9)], j=249)
        self.assertEqual(F.day(ctx(98), cur), {})                              # 不到 250 天：遠期和長期一樣，不看
        F.REC.update(far=[(101, 103, 9), (105, 107, 9)], j=250)
        r = F.day(ctx(98), cur)
        self.assertEqual((r["n"], r["far"], r["room"], r["cr"]), (1, None, True, True))   # 和現行重疊的不算遠期
        F.REC.update(far=[(100, 102, 9)], j=250)
        r = F.day(ctx(98), [])
        self.assertEqual((r["cur"], r["far"]["px"], r["cr"]), (None, 99.6, False))


if __name__ == "__main__":
    unittest.main()
