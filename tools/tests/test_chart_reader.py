"""截圖讀值工具的測試：PNG 讀檔（五種濾波）、價格換算、K 棒間距擬合、合成 K 線圖讀值（含 TradingView、淡色台股配色）。"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from chart_reader import (  # noqa: E402
    PriceScale,
    classify,
    classify_tv,
    classify_twsoft,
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
TV_RED = (242, 54, 69)         # TradingView 跌
TV_TEAL = (8, 153, 129)        # TradingView 漲
TV_MA_RED = (240, 0, 0)        # 均線常用的純紅
TV_YELLOW = (240, 192, 0)
TV_ORANGE = (245, 124, 0)
SOFT_RED = (181, 58, 61)       # JPEG 截圖的紅 K（12/10 小台日盤那張）
SOFT_GREEN = (99, 162, 92)     # JPEG 截圖的綠 K（偏淡）
NAVY = (43, 58, 101)           # 成交量柱（疊在價格區下段）
RED_ON_NAVY = (149, 69, 82)    # 紅 K 被成交量柱半透明蓋到
GREEN_ON_NAVY = (101, 157, 118)
MA_ORANGE = (176, 144, 112)
MA_CYAN = (112, 160, 160)
MA_VIOLET = (144, 128, 160)
ORANGE_EDGE = (115, 70, 37)    # 橘色均線的暗邊
VIOLET_EDGE = (111, 62, 81)    # 紫色均線的暗邊：會被判成紅，要靠 max_gap 排除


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


class TestTradingView(unittest.TestCase):
    """TradingView 配色：藍綠＝漲、紅＝跌；實體幾乎相連；純紅均線；現價虛線（跟紅 K 同色的點）。"""

    def test_classify_tv(self):
        self.assertEqual(classify_tv(TV_RED), "R")
        self.assertEqual(classify_tv(TV_TEAL), "G")
        for c in (TV_MA_RED, TV_YELLOW, TV_ORANGE, GREY, GRID, BLACK):
            self.assertIsNone(classify_tv(c))

    def _draw(self):
        w, h = 170, 160
        px = [[BLACK] * w for _ in range(h)]
        y_of = lambda price: int(20 + (1100 - price) * 2)       # 價格 = 1100 − (y − 20) / 2
        truth = []
        for i in range(15):
            xc = 6 + 10 * i
            hi = 1090 - (i * 7) % 30
            lo = hi - 8 - (i % 3) * 4
            up = i % 2 == 0
            o, c = (lo + 2, hi - 2) if up else (hi - 2, lo + 2)
            color = TV_TEAL if up else TV_RED
            right = xc + (5 if i in (3, 8, 9) else 4)          # 3+4、8+9+10 實體相連（黏成一塊）
            for y in range(y_of(max(o, c)), y_of(min(o, c)) + 1):
                for x in range(xc - 4, right + 1):
                    px[y][x] = color
            for y in range(y_of(hi), y_of(lo) + 1):              # 影線在中間那一欄
                px[y][xc] = color
            truth.append((hi, lo, "G" if up else "R"))
        for x in range(w):                                       # 純紅均線斜穿
            px[60 + x // 10][x] = TV_MA_RED
        for x0 in range(2, w - 3, 16):                           # 現價虛線：紅點，比所有 K 棒都低
            for y in (140, 141, 142):
                for x in range(x0, x0 + 3):
                    px[y][x] = TV_RED
        rows = [[v for p in row for v in p] for row in px]
        return w, h, rows, truth

    def _read(self, **kw):
        w, h, rows, truth = self._draw()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "tv.png")
            write_png(path, w, h, rows)
            img = read_png(path)
        return read_bars(img, PriceScale([(20, 1100), (140, 1040)]), (0, w, 21, 158), palette="tv", **kw), truth

    def test_reads_tradingview_chart(self):
        res, truth = self._read(max_gap=3, split_wide=True)
        self.assertAlmostEqual(res["p"], 10.0, places=2)
        self.assertLess(res["resid"], 1.0)
        bars = res["bars"]
        self.assertEqual(len(bars), 15)
        for bar, (hi, lo, color) in zip(bars, truth):
            self.assertLessEqual(abs(bar["high"] - hi), 0.5)
            self.assertLessEqual(abs(bar["low"] - lo), 0.5)
            self.assertEqual(bar["color"], color)

    def test_without_max_gap_dots_pull_lows_down(self):
        res, truth = self._read(split_wide=True)
        wrong = [b for b, (hi, lo, _) in zip(res["bars"], truth) if abs(b["low"] - lo) > 0.5]
        self.assertTrue(wrong)                                   # 虛線的點被當成低點


class TestTwSoft(unittest.TestCase):
    """淡色台股配色（JPEG 轉 PNG）：綠 K 偏淡、成交量柱半透明疊在 K 棒下段、三色均線、
    一條較粗的均線橫穿 K 棒（留下 7 列空隙）、均線暗邊的零星點（K 棒上方 20 列）。"""

    def test_classify_twsoft(self):
        for c in (SOFT_RED, RED_ON_NAVY, RED):
            self.assertEqual(classify_twsoft(c), "R")
        for c in (SOFT_GREEN, GREEN_ON_NAVY, GREEN):
            self.assertEqual(classify_twsoft(c), "G")
        for c in (MA_ORANGE, MA_CYAN, MA_VIOLET, ORANGE_EDGE, NAVY, GRID, GREY, BLACK):
            self.assertIsNone(classify_twsoft(c))
        self.assertIsNone(classify(SOFT_GREEN))                  # 原本的台股配色抓不到淡綠
        self.assertIsNone(classify(GREEN_ON_NAVY))
        self.assertIsNone(classify(RED_ON_NAVY))

    HIS = [1095, 1090, 1088, 1080, 1078, 1072, 1070, 1066, 1075, 1082, 1086, 1092]
    SPANS = [10, 18, 30, 40, 28, 15, 33, 20, 12, 25, 38, 16]

    def _draw(self):
        w, h = 140, 170
        px = [[BLACK] * w for _ in range(h)]
        y_of = lambda price: int(20 + (1100 - price) * 2)       # 價格 = 1100 − (y − 20) / 2
        for x in range(w):                                       # 三條均線先畫，K 棒蓋在上面
            yo = 40 + x // 3
            px[yo][x], px[yo - 1][x] = MA_ORANGE, ORANGE_EDGE
            px[90 - x // 4][x] = MA_CYAN
            px[70 + (x // 5) % 9][x] = MA_VIOLET
        truth = []
        for i, (hi, span) in enumerate(zip(self.HIS, self.SPANS)):
            xc = 8 + 11 * i
            lo = hi - span
            up = i % 3 != 1
            o, c = (lo + 2, hi - 2) if up else (hi - 2, lo + 2)
            color, blend = (SOFT_RED, RED_ON_NAVY) if up else (SOFT_GREEN, GREEN_ON_NAVY)
            vtop = 118 + (i * 7) % 30                            # 成交量柱的頂端（118～147 列）
            for y in range(vtop, h):
                for x in range(xc - 3, xc + 4):
                    px[y][x] = NAVY
            cells = [(y, x) for y in range(y_of(max(o, c)), y_of(min(o, c)) + 1) for x in (xc - 1, xc, xc + 1)]
            cells += [(y, xc) for y in range(y_of(hi), y_of(lo) + 1)]
            for y, x in cells:
                px[y][x] = blend if y >= vtop else color         # 被成交量柱蓋到的那段是混色
            if i in (2, 5, 9):                                   # 紫色均線的暗邊：K 棒上方 20 列的零星點
                px[y_of(hi) - 20][xc + 2] = VIOLET_EDGE
            truth.append((hi, lo, "R" if up else "G"))
        for y in range(96, 103):                                 # 較粗的青色均線蓋在 K 棒上（價格 1062～1059）
            for x in range(w):
                px[y][x] = MA_CYAN
        rows = [[v for p in row for v in p] for row in px]
        return w, h, rows, truth

    def _read(self, palette, **kw):
        w, h, rows, truth = self._draw()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "soft.png")
            write_png(path, w, h, rows)
            img = read_png(path)
        return read_bars(img, PriceScale([(20, 1100), (140, 1040)]), (0, w, 10, h), palette=palette, **kw), truth

    def test_reads_soft_chart_through_volume_overlay(self):
        res, truth = self._read("twsoft", max_gap=15)
        self.assertAlmostEqual(res["p"], 11.0, places=2)
        bars = res["bars"]
        self.assertEqual(len(bars), 12)
        for bar, (hi, lo, color) in zip(bars, truth):
            self.assertLessEqual(abs(bar["high"] - hi), 0.5)
            self.assertLessEqual(abs(bar["low"] - lo), 0.5)
            self.assertEqual(bar["color"], color)

    def test_without_max_gap_edge_dots_pull_highs_up(self):
        res, truth = self._read("twsoft")
        wrong = [i for i, (b, (hi, _, _)) in enumerate(zip(res["bars"], truth)) if abs(b["high"] - hi) > 0.5]
        self.assertEqual(wrong, [2, 5, 9])

    def test_small_max_gap_cuts_bars_at_ma_band(self):
        res, truth = self._read("twsoft", max_gap=3)
        crossing = [i for i, (hi, lo, _) in enumerate(truth) if hi > 1062 and lo < 1059]
        wrong = [i for i, (b, (hi, lo, _)) in enumerate(zip(res["bars"], truth))
                 if abs(b["high"] - hi) > 0.5 or abs(b["low"] - lo) > 0.5]
        self.assertTrue(crossing)
        self.assertTrue(set(crossing) <= set(wrong))             # 被均線切開的 K 棒只剩一截

    def test_tw_palette_fails_on_soft_chart(self):
        res, truth = self._read("tw", max_gap=3)
        right = [i for i, (b, (hi, lo, c)) in enumerate(zip(res["bars"], truth))
                 if b["high"] is not None and abs(b["high"] - hi) <= 0.5 and abs(b["low"] - lo) <= 0.5
                 and b["color"] == c]
        self.assertFalse([i for i in right if truth[i][2] == "G"])   # 淡綠一根都讀不對（整根消失，間距也跟著擬合錯）
        self.assertLess(len(right), len(truth))


if __name__ == "__main__":
    unittest.main()
