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



class TestGrid(unittest.TestCase):
    def test_grid_contiguous_anchor_walls(self):
        zs = [(40.0, 40.7, 9, "20天"), (42.0, 42.7, 5, "20天")]
        cells = B.grid_cells(zs, 40.0)
        for a, b in zip(cells, cells[1:]):
            self.assertEqual(a[1], b[0])                      # 首尾相接、沒有間隙
        self.assertLessEqual(cells[0][0], 36.0)
        self.assertGreaterEqual(cells[-1][1], 44.0)
        kind = {(c[0], c[1]): c[3] for c in cells}
        self.assertEqual(kind[(40.0, 40.7)], "牆")            # 錨＝轉折最多的那個區的下緣
        self.assertEqual(kind[(40.7, 41.35)], "真空")
        self.assertEqual(kind[(42.05, 42.7)], "牆")           # 和 42.0～42.7 重疊 ≥ 半格
        self.assertEqual(B.grid_cells([], 40.0), [])

    def test_cell_stats_block(self):
        import intraday as I
        px = [(10.5, 10.6, 10.4, 10.5), (10.5, 10.9, 10.5, 10.8), (10.8, 11.3, 10.8, 10.9)]
        px += [(10.9, 10.95, 10.6, 10.7)] * 9
        c = I.DayCtx(day=None, bars=day_of(px), prev_close=10.4)
        cells = [(10.0, 11.0, 0, "真空"), (11.0, 12.0, 5, "牆"), (12.0, 13.0, 0, "真空")]
        st = B.cell_stats(c, cells)
        self.assertEqual(len(st), 1)                         # 開盤所在格、沒碰到的格不算
        self.assertEqual((st[0]["k"], st[0]["kind"], st[0]["hold"]), (1, "牆", 1))

if __name__ == "__main__":
    unittest.main()
