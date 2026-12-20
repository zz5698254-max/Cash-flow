import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import nightly as N  # noqa: E402


class TestNightly(unittest.TestCase):
    def test_next_weekday(self):
        self.assertEqual(N.next_weekday(dt.date(2026, 12, 17)), dt.date(2026, 12, 18))  # 四 → 五
        self.assertEqual(N.next_weekday(dt.date(2026, 12, 18)), dt.date(2026, 12, 21))  # 五 → 一

    def test_pool_file(self):
        root = os.path.join(os.path.dirname(__file__), "..", "..")
        pool = N.load_pool(os.path.join(root, "validation/page/pool.txt"))
        self.assertIn("2395.TW", pool)
        self.assertTrue(all("." in s for s in pool))

    def test_thresholds(self):
        # 12/19 使用者同意：昨漲門檻 1% → 3%，漲停（≥9.5%）另外標出來（§7.20 兩年回測）
        self.assertEqual(N.MIN_UP, 0.03)
        self.assertEqual(N.LIMIT_UP, 0.095)

    def test_close_high_sort(self):
        """12/20 使用者同意：加「收最高」標籤（昨收在當天高低的前 5%），和漲停一起排最前面，組內照漲幅（§7.27）。"""
        self.assertEqual(N.CLOSE_HIGH, 0.95)
        rows = [{"sym": "A", "chg": 0.08, "lim": False, "hc": False},
                {"sym": "B", "chg": 0.04, "lim": False, "hc": True},
                {"sym": "C", "chg": 0.099, "lim": True, "hc": True},
                {"sym": "D", "chg": 0.05, "lim": False},                 # 舊資料沒有 hc
                {"sym": "E", "chg": 0.06, "lim": False, "hc": True}]
        self.assertEqual([r["sym"] for r in sorted(rows, key=N.watch_key)], ["C", "E", "B", "A", "D"])

    def test_far_zones_not_used_for_columns(self):
        """遠期（兩年）區間只放在 tz 裡參考：區間／停損欄、收盤所在都不看它（§7.25）。"""
        from unittest import mock
        fake = {"width": 1.7, "zones": [
            {"lo": 101.0, "hi": 102.7, "n": 12, "side": "上方", "stop": None, "dist": 0.01, "src": "遠期"},
            {"lo": 104.0, "hi": 105.7, "n": 6, "side": "上方", "stop": 105.8, "dist": 0.04, "src": "20天"},
            {"lo": 99.0, "hi": 100.7, "n": 9, "side": "收盤所在", "stop": None, "dist": 0.0, "src": "遠期"}]}
        with mock.patch.object(N.ZT, "build_zones", return_value=fake):
            r = {"close": 100.0}
            self.assertTrue(N.attach_zones(r, [], []))
        self.assertEqual((r["zone"], r["stop"], r["zsrc"], r["inside"]), ([104.0, 105.7], 105.8, "20天", None))
        self.assertEqual(len(r["tz"]), 3)
        fake["zones"] = fake["zones"][:1]
        with mock.patch.object(N.ZT, "build_zones", return_value=fake):
            self.assertFalse(N.attach_zones({"close": 100.0}, [], []))


if __name__ == "__main__":
    unittest.main()
