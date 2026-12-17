import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from intraday import DayCtx  # noqa: E402
from test_intraday import day_of  # noqa: E402
from zone_tactics import baseline, setup_break, setup_false, setup_gapfail, trade  # noqa: E402

Z = [(694, 706)]


def ctx(p, prev=689.0):
    return DayCtx(dt.date(2026, 12, 1), day_of(p), prev_close=prev)


class TestBreak(unittest.TestCase):
    def test_short_breakdown(self):
        # 從上面（昨收 712）跌進區間，第 2 根收破 694 → 空，停損 706＋半 tick 進位＝707
        c = ctx([(711, 712, 704, 705), (705, 706, 690, 691), (691, 692, 685, 686), (686, 688, 684, 685)], prev=712)
        e = setup_break(c, Z, -1)
        self.assertEqual((e.i_sig, e.side, e.stop, e.setup), (1, -1, 707.0, "B"))
        t = trade(c, e)
        self.assertEqual((t["entry"], t["exit"], t["why"]), (691, 685, "time"))

    def test_bounce_cancels(self):
        c = ctx([(711, 712, 700, 708), (708, 709, 690, 691)], prev=712)
        # 第 1 根收回上緣以上 → 這次取消；第 2 根是從 708 跌進來（ref>hi）重新算，收破 → 訊號
        self.assertEqual(setup_break(c, Z, -1).i_sig, 1)
        c2 = ctx([(711, 712, 700, 708), (708, 709, 707, 708.5)], prev=712)
        self.assertIsNone(setup_break(c2, Z, -1))

    def test_long_breakout(self):
        c = ctx([(690, 698, 689, 697), (697, 709, 696, 708), (708, 712, 707, 711)], prev=689)
        e = setup_break(c, Z, 1)
        self.assertEqual((e.i_sig, e.side, e.stop, e.setup), (1, 1, 693.0, "BL"))


class TestGap(unittest.TestCase):
    def test_gap_into_zone_red(self):
        c = ctx([(700, 703, 695, 696), (696, 697, 690, 691), (691, 692, 688, 689)], prev=689)
        e = setup_gapfail(c, Z)
        self.assertEqual((e.i_sig, e.stop, e.setup), (0, 707.0, "G"))
        self.assertAlmostEqual(baseline(c, -1), trade(c, e)["ret"])   # 第二根開盤進、抱到收盤，和盲做同一筆

    def test_green_first_bar_no_signal(self):
        self.assertIsNone(setup_gapfail(ctx([(700, 705, 699, 704), (704, 705, 700, 701), (701, 702, 700, 700)]), Z))

    def test_gap_above_close_back_below_hi(self):
        e = setup_gapfail(ctx([(710, 711, 702, 703), (703, 704, 699, 700), (700, 701, 698, 699)]), Z)
        self.assertEqual(e.stop, 712.0)


class TestFalse(unittest.TestCase):
    def test_spring(self):
        # 在區間裡（昨收 700），跌破 694 到 690，下一根收回 696 → 多，停損＝最低 690 再減 1 tick
        c = ctx([(700, 701, 690, 691), (691, 697, 690.5, 696), (696, 699, 695, 698)], prev=700)
        e = setup_false(c, Z, 1)
        self.assertEqual((e.i_sig, e.side, e.setup), (1, 1, "S"))
        self.assertLess(e.stop, 690)

    def test_spring_too_deep(self):
        c = ctx([(700, 701, 680, 681), (681, 697, 680.5, 696)], prev=700)   # 跌破 14 > 寬 12 → 不算
        self.assertIsNone(setup_false(c, Z, 1))

    def test_upthrust(self):
        c = ctx([(700, 712, 699, 708), (708, 709, 701, 702), (702, 703, 698, 699)], prev=700)
        e = setup_false(c, Z, -1)
        self.assertEqual((e.i_sig, e.side, e.stop, e.setup), (1, -1, 713.0, "U"))   # 第 0 根收在上緣以上，第 1 根收回


class TestCaseBook(unittest.TestCase):
    def test_arrival_and_alt_exits(self):
        from case_book import alt_exits, arrival
        from zone_playbook import setup_zone
        c = ctx([(690, 693, 689, 692), (692, 696, 691, 695), (695, 699, 693, 693.5), (693.5, 694, 690, 690.5),
                 (690.5, 691, 686, 687), (687, 688, 683, 684)])
        e = setup_zone(c, Z, -1)
        self.assertEqual(arrival(c, e.i_sig, Z[0]), 1)       # 第 1 根從 692 碰進 694
        alt = alt_exits(c, e, Z + [(680, 685)], c.bars[e.i_sig + 1].open)
        self.assertEqual(set(alt), {"zone", "half", "be"})
        self.assertGreater(alt["zone"], 0)                    # 到下一個區間上緣 685 停利


if __name__ == "__main__":
    unittest.main()
