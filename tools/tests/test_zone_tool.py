import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import zone_tool as Z  # noqa: E402
from market_data import Bar  # noqa: E402

TW = dt.timezone(dt.timedelta(hours=8))


def day_bars(d, prices):
    """一天的 5 分 K：每個價格一根（開高低收都在附近）。"""
    t0 = dt.datetime(2026, 12, d, 9, 0, tzinfo=TW).timestamp()
    return [Bar(int(t0 + i * 300), p, p + 0.5, p - 0.5, p) for i, p in enumerate(prices)]


class TestZoneTool(unittest.TestCase):
    def test_round_zone(self):
        self.assertEqual(Z.round_zone(100.3, 101.7), (100.0, 102.0))   # 100 以上檔位 0.5
        self.assertEqual(Z.round_zone(706.4, 718.2), (706.0, 719.0))

    def test_build_zones_sides(self):
        # 15 分 K 在 100 和 110 之間來回（5 分 K 每個價位 3 根）：兩個密集區；收盤 105 在中間
        wave = [100] * 3 + [110] * 3
        wave = wave * 6
        bars = []
        for d in range(1, 6):
            bars += day_bars(d, wave)
        r = Z.build_zones(bars, 105.0, days=20, band=0.10, min_count=4)
        sides = [z["side"] for z in r["zones"]]
        self.assertIn("上方", sides)
        self.assertIn("下方", sides)
        up = [z for z in r["zones"] if z["side"] == "上方"]
        dn = [z for z in r["zones"] if z["side"] == "下方"]
        self.assertTrue(all(z["lo"] > 105 and z["stop"] > z["hi"] for z in up))
        self.assertTrue(all(z["hi"] < 105 and z["stop"] < z["lo"] for z in dn))
        self.assertEqual([z["lo"] for z in r["zones"]], sorted((z["lo"] for z in r["zones"]), reverse=True))

    def test_band_filter(self):
        wave = [100, 102, 100, 102, 100, 102] * 4
        bars = []
        for d in range(1, 4):
            bars += day_bars(d, wave)
        # 收盤 130：±10% 是 117～143，100 附近的區不在範圍裡
        self.assertEqual(Z.build_zones(bars, 130.0)["zones"], [])
        self.assertTrue(Z.build_zones(bars, 101.0)["zones"])


if __name__ == "__main__":
    unittest.main()
