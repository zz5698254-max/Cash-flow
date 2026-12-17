import glob
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import zone_tool as Z  # noqa: E402
import zone_tool_mobile as M  # noqa: E402
from market_data import load  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")


class TestMobileMatchesDesktop(unittest.TestCase):
    def test_same_zones_on_saved_data(self):
        files = sorted(glob.glob(os.path.join(ROOT, "data/raw/2026-12-17/xsec_close/*_5m_5d.json")))[:8]
        if not files:
            self.skipTest("沒有存檔資料")
        for f in files:
            bars = load(f)
            if len(bars) < 20:
                continue
            close = bars[-1].close
            want = Z.build_zones(bars, close)
            got = M.build_zones([M.Bar(b.ts, b.open, b.high, b.low, b.close, b.volume) for b in bars], close)
            self.assertEqual(want, got, f)

    def test_tick_and_round(self):
        for p in (9.99, 10, 49.95, 50, 99.9, 100, 499.5, 500, 999, 1000, 5005):
            self.assertEqual(M.tick(p), Z.I.tick(p))
        self.assertEqual(M.round_zone(706.4, 718.2), Z.round_zone(706.4, 718.2))

    def test_text_report(self):
        r = {"close": 100.0, "lo": 90.0, "hi": 110.0, "days": 20, "first": "2026-11-20", "width": 1.7,
             "zones": [{"lo": 103.0, "hi": 105.0, "n": 6, "side": "上方", "stop": 105.5, "dist": 0.03},
                       {"lo": 95.0, "hi": 97.0, "n": 9, "side": "下方", "stop": 94.9, "dist": -0.03}]}
        t = M.text_report("1234 測試", r).splitlines()
        self.assertEqual(t[2], "  上壓 103～105 ×6 +3.0% 停105.5")
        self.assertIn("收盤 100", t[3])
        self.assertTrue(t[4].startswith("  下撐 95～97"))


if __name__ == "__main__":
    unittest.main()
