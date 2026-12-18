import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from test_intraday import day_of  # noqa: E402
import sj_backtest as B  # noqa: E402
import sj_fetch as S  # noqa: E402


class TestSjBacktest(unittest.TestCase):
    def test_compare_same(self):
        bars = day_of([(100, 101, 99, 100.5)] * 10, every=5)
        rows = [(b.ts, b.open, b.high, b.low, b.close, b.volume) for b in bars]
        with tempfile.TemporaryDirectory() as td:
            a, y = os.path.join(td, "sj"), os.path.join(td, "y")
            os.makedirs(a)
            os.makedirs(y)
            json.dump(S.yahoo_json("1234.TW", rows), open(os.path.join(a, "1234.TW_5m_sj.json"), "w"))
            json.dump(S.yahoo_json("1234.TW", rows), open(os.path.join(y, "1234.TW_5m_60d.json"), "w"))
            self.assertIn("完全一樣 100.0%", B.compare(a, y))


if __name__ == "__main__":
    unittest.main()
