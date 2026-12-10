"""validate_grid 的單元測試（只測 v0.3.1 之後新增的部分）。"""

import datetime as dt
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from market_data import Bar, load  # noqa: E402
from validate_grid import (NQ_TEMPLATE, dist_to_set, fix_bad, merge_bars,  # noqa: E402
                           resample, template_pivot_test, value_area, volume_nodes,
                           volume_profile, zone_report)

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


class TestVolume(unittest.TestCase):
    def test_load_reads_volume(self):
        d = {"chart": {"result": [{"timestamp": [1, 2, 3],
                                   "indicators": {"quote": [{"open": [1, 2, None], "high": [2, 3, 4],
                                                             "low": [0, 1, 2], "close": [1, 2, 3],
                                                             "volume": [100, None, 7]}]}}]}}
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "x.json")
            with open(p, "w") as f:
                json.dump(d, f)
            bars = load(p)
        self.assertEqual([b.volume for b in bars], [100, 0])   # 空的量當 0；開盤空的 K 略過

    def test_fix_bad_and_resample_keep_volume(self):
        bars = [Bar(ts(2026, 12, 9, 22, m), 10, 11, 9, 10, 5) for m in (0, 5)]
        self.assertEqual(fix_bad(bars, bad_low=["2026-12-09 22:00"])[0].volume, 5)
        self.assertEqual(resample(bars, 60)[0].volume, 10)

    def test_profile_spreads_evenly(self):
        p = volume_profile([Bar(0, 10, 12, 10, 11, 100)])
        self.assertEqual(p, {10: 50, 11: 50})
        p = volume_profile([Bar(0, 11, 12, 10.5, 11, 150)])   # 10.5～12：0.5 格 + 1 格
        self.assertAlmostEqual(p[10], 50)
        self.assertAlmostEqual(p[11], 100)
        self.assertEqual(volume_profile([Bar(0, 10.2, 10.2, 10.2, 10.2, 9)]), {10: 9})
        self.assertEqual(volume_profile([Bar(0, 10, 12, 10, 11, 0)]), {})

    def test_bin_size(self):
        p = volume_profile([Bar(0, 120, 130, 120, 125, 100)], bin_size=5)
        self.assertEqual(p, {24: 50, 25: 50})                 # 120～125、125～130

    def test_value_area_and_nodes(self):
        prof = {i: 1.0 for i in range(100, 160)}
        prof.update({126: 10.0, 127: 10.0})
        lo, hi = value_area(prof, 0.3)
        self.assertLessEqual(lo, 126)
        self.assertGreaterEqual(hi, 127)
        self.assertIn(126, [i for i, _ in volume_nodes(prof)])

    def test_zone_report_bump_vs_flat(self):
        flat = {i: 1.0 for i in range(100, 160)}
        r = zone_report(flat, 126, 128)
        self.assertEqual(r["ratio"], 1)
        bump = dict(flat)
        bump.update({126: 2.0, 127: 2.0})
        r = zone_report(bump, 126, 128)
        self.assertEqual(r["ratio"], 2)
        self.assertTrue(r["zone_in_value_area"])
        self.assertEqual(r["zone_bin_percentile"], [round(58 / 60, 3)] * 2)
        dip = dict(flat)
        dip.update({126: 0.5, 127: 0.5})
        self.assertEqual(zone_report(dip, 126, 128)["ratio"], 0.5)


if __name__ == "__main__":
    unittest.main()
