import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import chg_bucket_study as C  # noqa: E402


class TestChgBucket(unittest.TestCase):
    def test_buckets_cover_once(self):
        rows = [{"prev": x / 1000} for x in range(-100, 101)]
        for e in (C.EDGES, C.WIDE):
            self.assertEqual(sum(len(C.bucket(rows, a, b)) for a, b in zip(e, e[1:])), len(rows))
        self.assertEqual(C.label(0, .01), "0%～+1%")
        self.assertEqual(C.label(.095, 1), "漲停（≥ +9.5%）")

    def test_halves(self):
        mk = lambda d, x: [{"day": d, "r": {"second": x}}] * 10                   # noqa: E731
        self.assertEqual(C.halves(mk(dt.date(2025, 3, 1), .01) + mk(dt.date(2025, 9, 1), -.01) + mk(dt.date(2026, 3, 1), .01)[:5]), "1/2")


if __name__ == "__main__":
    unittest.main()
