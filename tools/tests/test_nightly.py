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


if __name__ == "__main__":
    unittest.main()
