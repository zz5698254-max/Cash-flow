"""截圖讀值工具的測試：PNG 讀檔（五種濾波）、價格換算、K 棒間距擬合、合成 K 線圖讀值。"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from chart_reader import (  # noqa: E402
    PriceScale,
    classify,
    fit_pitch,
    read_bars,
    read_png,
    session_times,
    write_png,
)

BLACK = (0, 0, 0)
RED = (0xE5, 0x00, 0x11)       # 看盤軟體的紅 K
GREEN = (0x00, 0xC8, 0x3C)
GREY = (0xB3, 0xB3, 0xB3)      # 平盤
ORANGE = (0xFA, 0x8C, 0x20)    # 均線
CYAN = (0x00, 0xBA, 0xD6)      # 均線
GRID = (0x3C, 0x45, 0x4C)      # 格線


class TestPng(unittest.TestCase):
    def test_roundtrip_all_filter_types(self):
        w, h = 7, 10
        rows = [[(x * 37 + y * 11 + c * 5) % 256 for x in range(w) for c in range(3)] for y in range(h)]
        filters = [y % 5 for y in range(h)]      # 0 None、1 Sub、2 Up、3 Average、4 Paeth 都測到
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.png")
            write_png(path, w, h, rows, filters)
            img = read_png(path)
        self.assertEqual((img.width, img.height, img.channels), (w, h, 3))
        for y in range(h):
            self.assertEqual(list(img.rows[y]), rows[y])

    def test_rejects_non_png(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.jpg")
            with open(path, "wb") as f:
                f.write(b"\xff\xd8\xff\xe0 not a png")
            with self.assertRaises(ValueError):
                read_png(path)


class TestPieces(unittest.TestCase):
    def test_classify_candles_vs_lines(self):
        self.assertEqual(classify(RED), "R")
        self.assertEqual(classify(GREEN), "G")
        self.assertEqual(classify(GREY), "N")
        for c in (ORANGE, CYAN, GRID, BLACK):
            self.assertIsNone(classify(c))

    def test_price_scale_piecewise(self):
        s = PriceScale([(785.5, 40000), (1019.5, 39500), (1722, 38000)])
        self.assertAlmostEqual(s.price(785.5), 40000)
        self.assertAlmostEqual(s.price(1019.5), 39500)
        self.assertAlmostEqual(s.price(1722), 38000)
        self.assertAlmostEqual(s.price((1019.5 + 1722) / 2), 38750)

    def test_session_times_cross_midnight(self):
        self.assertEqual(session_times(["13:35x2", "23:55x3"]), ["13:35", "13:40", "23:55", "00:00", "00:05"])

    def test_fit_pitch_survives_rough_guess_and_gaps(self):
        # 184 根、間距 6.065：初始猜 6.0（差 1%）時，一次擬合全部會把編號算錯；逐步擴大要算對
        true = [14.5 + 6.065 * i + (0.3 if i % 3 == 0 else -0.2) for i in range(184)]
        missing = {13, 23, 48, 67, 83, 116}
        centers = [c for i, c in enumerate(true) if i not in missing]
        a, p, idx, resid = fit_pitch(centers, pitch=6.0)
        self.assertAlmostEqual(p, 6.065, places=2)
        self.assertEqual(max(idx), 183)
        self.assertEqual(idx, [i for i in range(184) if i not in missing])
        self.assertLess(resid, 0.5)


class TestSyntheticChart(unittest.TestCase):
    """畫一張已知答案的 K 線圖：價格 = 1100 − (y − 20) / 2，每 8 像素一根。"""

    def _draw(self):
        w, h = 260, 200
        px = [[BLACK] * w for _ in range(h)]
        for x in range(w):                      # 格線（不能被當成 K 棒）
            px[20][x] = GRID
            px[180][x] = GRID
        truth = []
        for i in range(30):
            x = 10 + 8 * i
            hi = 1090 - (i * 7) % 40            # 價格
            lo = hi - 10 - (i % 4) * 5
            color = (RED, GREEN, GREY)[i % 3]
            y_hi, y_lo = int(20 + (1100 - hi) * 2), int(20 + (1100 - lo) * 2)
            for y in range(y_hi, y_lo + 1):
                px[y][x] = color
                px[y][x + 1] = color
            truth.append((hi, lo, "RGN"[i % 3]))
        for x in range(w):                      # 一條均線斜斜穿過 K 棒（只蓋中間，不蓋端點）
            y = 100 + x // 20
            px[y][x] = ORANGE
        rows = [[v for p in row for v in p] for row in px]
        return w, h, rows, truth

    def test_reads_highs_lows_colors(self):
        w, h, rows, truth = self._draw()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "chart.png")
            write_png(path, w, h, rows)
            img = read_png(path)
        res = read_bars(img, PriceScale([(20, 1100), (180, 1020)]), (0, w, 21, 180))
        self.assertAlmostEqual(res["p"], 8.0, places=3)
        bars = res["bars"]
        self.assertEqual(len(bars), 30)
        for bar, (hi, lo, color) in zip(bars, truth):
            self.assertLessEqual(abs(bar["high"] - hi), 0.5)
            self.assertLessEqual(abs(bar["low"] - lo), 0.5)
            self.assertEqual(bar["color"], color)

    def test_mask_hides_label_box(self):
        w, h, rows, truth = self._draw()
        # 在第 0 根上方畫一個紅色標示框的邊（假的高點）；遮罩之後要讀回原本的高點
        for x in range(6, 40):
            rows[24][x * 3:x * 3 + 3] = list(RED)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "chart.png")
            write_png(path, w, h, rows)
            img = read_png(path)
        scale = PriceScale([(20, 1100), (180, 1020)])
        res = read_bars(img, scale, (0, w, 21, 180), masks=[(0, 45, 22, 26)])
        self.assertLessEqual(abs(res["bars"][0]["high"] - truth[0][0]), 0.5)


if __name__ == "__main__":
    unittest.main()
