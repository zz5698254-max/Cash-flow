"""用他原文裡的真實例子測試格線工具：工具算出來的必須跟他寫的一模一樣。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from range_grid import (  # noqa: E402
    Range,
    build_ranges,
    compress,
    fine_levels,
    infer_step_candidates,
    locate,
    parse_shorthand,
    range_at,
    range_index,
)


class TestFromHisPosts(unittest.TestCase):
    def test_jinju_8358_three_ranges_verbatim(self):
        # A002 C4 原文三行
        rows = [r.render() for r in build_ranges(280, 8, count=3, labels=["防防", "防盤", "防攻"])]
        self.assertEqual(rows, [
            "280 288 296 304c 312 320 328防防",
            "328 336 344 352c 360 368 376防盤",
            "376 384 392 400c 408 416 424防攻",
        ])

    def test_jinju_center_style(self):
        # 「280 288 296 304中心 312 320 328」
        self.assertEqual(Range(280, 8).render(style="中心"), "280 288 296 304中心 312 320 328")

    def test_financial_futures_short_form(self):
        # A001「3007 12 17 3022 27 32 3037打轉」
        self.assertEqual(Range(3007, 5).render(style="short"), "3007 12 17 3022 27 32 3037")

    def test_parse_financial_short_form(self):
        self.assertEqual(parse_shorthand("3007 12 17 3022 27 32 3037"),
                         [3007, 3012, 3017, 3022, 3027, 3032, 3037])

    def test_parse_nq_fine_levels(self):
        # A001「上220 270轉290 340」「下120 090轉070 020」以 26170 為參考
        self.assertEqual(parse_shorthand("上220 270轉290 340", ref=26170), [26220, 26270, 26290, 26340])
        self.assertEqual(parse_shorthand("下120 090轉070 020", ref=26170), [26120, 26090, 26070, 26020])

    def test_nq_hypothesis_1_center_is_26170(self):
        r = range_at(0, 25270, 300)
        self.assertEqual(r.levels, [25270, 25570, 25870, 26170, 26470, 26770, 27070])
        self.assertEqual(r.center, 26170)

    def test_nq_strong_defense_24970_is_one_step_below_boundary(self):
        loc = locate(24976.5, 25270, 300)  # 11/20 實際低點
        self.assertEqual((loc.range.lower, loc.range.upper), (23470, 25270))
        self.assertEqual(loc.nearest_level, 24970)
        self.assertEqual(loc.nearest_role, "+5")
        self.assertAlmostEqual(loc.distance_to_nearest, 6.5)

    def test_infer_step_from_nq_levels(self):
        self.assertEqual(infer_step_candidates([24970, 25270, 26170, 27070])[0], 300)

    def test_infer_step_from_jinju(self):
        cands = infer_step_candidates([280, 304, 328, 352, 376, 400, 424])
        self.assertEqual(cands[0], 24)
        self.assertIn(8, cands)

    def test_fine_template_reproduces_a001(self):
        # A001（2026-11-26）：小那26170
        self.assertEqual(fine_levels(26170).render()[1:], ["上220 270轉290 340", "下120 090轉070 020"])

    def test_fine_template_reproduces_a003(self):
        # A003（2026-12-09）：26770中心 —— 同一個模板，換中心就一字不差
        self.assertEqual(fine_levels(26770).render(),
                         ["26770中心", "上820 870轉890 940", "下720 690轉670 620"])

    def test_nq_levels_all_on_300_grid(self):
        # A001＋A003 所有小那大格線價位（含小區間中心 26770）都在「模 300 餘 70」上
        self.assertEqual(infer_step_candidates([24970, 25270, 26170, 26770, 27070])[0], 300)


class TestMechanics(unittest.TestCase):
    def test_boundary_belongs_to_upper_range(self):
        self.assertEqual(range_index(328, 280, 8), 1)
        self.assertEqual(range_index(327.9, 280, 8), 0)

    def test_negative_index(self):
        self.assertEqual(range_index(300, 328, 8), -1)
        self.assertEqual(range_at(-1, 328, 8).levels, [280, 288, 296, 304, 312, 320, 328])

    def test_decimal_step(self):
        self.assertEqual(Range(100, 2.5).levels, [100, 102.5, 105, 107.5, 110, 112.5, 115])

    def test_locate_levels_around(self):
        loc = locate(26100.25, 25270, 300)  # 11/25 收盤
        self.assertEqual((loc.level_below, loc.level_above), (25870, 26170))
        self.assertAlmostEqual(loc.distance_to_center, -69.75)

    def test_compress_roundtrip(self):
        vals = [26220, 26270, 26290, 26340]
        self.assertEqual(parse_shorthand(compress(vals)), vals)

    def test_compress_like_him_relative_to_ref(self):
        # 他寫小那細部價位時，以 26170 為參考、統一寫 3 位
        self.assertEqual(compress([26220, 26270, 26290, 26340], ref=26170), "220 270 290 340")
        self.assertEqual(compress([26120, 26090, 26070, 26020], ref=26170), "120 090 070 020")
        self.assertEqual(parse_shorthand("120 090 070 020", ref=26170), [26120, 26090, 26070, 26020])


if __name__ == "__main__":
    unittest.main()
