"""validate_grid 的單元測試（只測 v0.3.1 新增的部分）。"""

import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from market_data import Bar  # noqa: E402
from validate_grid import (NQ_TEMPLATE, dist_to_set, fix_bad, merge_bars,  # noqa: E402
                           resample, template_pivot_test)

TW = dt.timezone(dt.timedelta(hours=8))


def ts(y, mo, d, h, mi):
    return int(dt.datetime(y, mo, d, h, mi, tzinfo=TW).timestamp())


class TestDistToSet(unittest.TestCase):
    def test_exact_and_between(self):
        offs = [0.0] + NQ_TEMPLATE
        self.assertEqual(dist_to_set(26770, offs), 0)        # 中心（模 300 餘 70）
        self.assertEqual(dist_to_set(26640, offs), 0)        # 26470 的 c+170
        self.assertEqual(dist_to_set(26630, offs), 10)       # 交界帶 26620～26640 中間
        self.assertEqual(dist_to_set(26795, offs), 25)       # 26770 和 26820 中間
        self.assertEqual(dist_to_set(26770, offs, shift=5), 5)


class TestTemplatePivotTest(unittest.TestCase):
    def test_pivots_on_levels_beat_every_shift(self):
        piv = [26770 + o for o in [0] + NQ_TEMPLATE] * 3
        r = template_pivot_test(piv)
        self.assertEqual(r["mean_dist"], 0)
        self.assertEqual(r["better_shifts"], 0)
        self.assertEqual(r["of"], 299)
        self.assertAlmostEqual(r["p_value_approx"], 1 / 300, places=3)

    def test_uniform_pivots_look_random(self):
        piv = [26000 + i * 0.5 for i in range(600)]          # 均勻鋪滿 300 點
        r = template_pivot_test(piv)
        self.assertAlmostEqual(r["mean_dist"], 9.5, delta=0.1)  # 隨機期望 = Σ間距² ÷ (4 × 300)
        self.assertAlmostEqual(r["shift_mean"], 9.5, delta=0.1)

    def test_pivots_between_levels_lose(self):
        piv = [26795, 26495, 27095]                         # 都在 c 和 c+50 正中間
        r = template_pivot_test(piv)
        self.assertGreater(r["better_shifts"], 250)


class TestBarsHelpers(unittest.TestCase):
    def test_merge_later_file_wins(self):
        a = [Bar(ts(2026, 12, 9, 7, 30), 1, 2, 0, 1)]
        b = [Bar(ts(2026, 12, 9, 7, 30), 1, 3, 0, 2), Bar(ts(2026, 12, 9, 7, 35), 2, 2, 2, 2)]
        m = merge_bars(a, b)
        self.assertEqual(len(m), 2)
        self.assertEqual(m[0].high, 3)

    def test_fix_bad_low_only_that_bar(self):
        bars = [Bar(ts(2026, 12, 10, 5, 35), 26871, 26924, 26851.25, 26873),
                Bar(ts(2026, 12, 10, 5, 40), 26873.75, 27049.5, 26310, 27018.25)]
        f = fix_bad(bars, bad_low=["2026-12-10 05:40"])
        self.assertEqual(f[0].low, 26851.25)
        self.assertEqual(f[1].low, 26873.75)
        self.assertEqual(f[1].high, 27049.5)

    def test_resample_hourly(self):
        bars = [Bar(ts(2026, 12, 9, 22, m), 10 + m, 20 + m, 5 + m, 11 + m) for m in range(0, 60, 5)]
        bars.append(Bar(ts(2026, 12, 9, 23, 0), 100, 101, 99, 100))
        h = resample(bars, 60)
        self.assertEqual(len(h), 2)
        self.assertEqual((h[0].open, h[0].high, h[0].low, h[0].close), (10, 75, 5, 66))
        self.assertEqual(h[1].open, 100)


if __name__ == "__main__":
    unittest.main()
