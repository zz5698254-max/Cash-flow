import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from intraday import DayCtx  # noqa: E402
from test_intraday import day_of  # noqa: E402
from zone_tactics import baseline, setup_break, setup_false, setup_gapfail, setup_second, trade  # noqa: E402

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


class TestSecond(unittest.TestCase):
    def test_rh_rz(self):
        p = [(690, 696, 689, 695), (695, 699, 693, 693), (693, 697, 692, 696), (696, 697, 690, 691)]
        e = setup_second(ctx(p), Z, "RH")
        self.assertEqual((e.i_sig, e.stop), (3, 707.0))      # 第 1 根第一次收破（不做），第 2 根二攻 697 沒過 699，第 3 根收破 → 空
        self.assertIsNone(setup_second(ctx(p[:2]), Z, "RH"))   # 只有第一次收破
        q = p[:2] + [(693, 700, 692, 696), (696, 697, 690, 691)]
        self.assertIsNone(setup_second(ctx(q), Z, "RH"))       # 二攻 700 過了一攻高 699
        self.assertEqual(setup_second(ctx(q), Z, "RZ").i_sig, 3)   # 只要沒收過上緣就算

    def test_rn(self):
        p = [(690, 696, 689, 695), (695, 699, 690, 692), (692, 693.5, 691, 693), (693, 693, 688, 689)]
        e = setup_second(ctx(p), Z, "RN")
        self.assertEqual(e.i_sig, 3)                          # 反彈到 693.5（下緣下方、半個寬內），再收破第一次那根的低點 690
        q = p[:2] + [(692, 695, 691, 693), (693, 693, 688, 689)]
        self.assertIsNone(setup_second(ctx(q), Z, "RN"))       # 反彈碰回區間了

    def test_m(self):
        p = [(690, 698, 689, 697), (697, 700, 695, 696), (696, 697, 694.5, 695), (695, 699, 694.5, 698), (698, 698.5, 690, 691)]
        e = setup_second(ctx(p), Z, "M")
        self.assertEqual(e.i_sig, 4)                          # 高點 700、699（沒過）→ 收破下緣空
        one = [(690, 698, 689, 697), (697, 700, 695, 696), (696, 697, 690, 691)]
        self.assertIsNone(setup_second(ctx(one), Z, "M"))      # 只有一個高點就收破

    def test_trace(self):
        import zone_tactics as TT
        p = [(690, 696, 689, 695), (695, 699, 693, 693), (693, 697, 692, 696), (696, 697, 690, 691)]
        tr = TT.second_trace(ctx(p), Z[0][0], Z[0][1])
        self.assertEqual((tr["i_arr"], tr["i_first"], tr["h1"], tr["end"][1], tr["end"][0]), (0, 1, 699, "RH", 3))
        q = p[:2] + [(693, 700, 692, 696), (696, 697, 690, 691)]
        tr = TT.second_trace(ctx(q), Z[0][0], Z[0][1])
        self.assertEqual(tr["end"][1], "cancel")                  # 二攻 700 過了一攻高、又碰回下緣（RN 也不算）
        r = [(690, 696, 689, 695), (695, 699, 690, 692), (692, 693.5, 691, 693), (693, 693, 688, 689)]
        self.assertEqual(TT.second_trace(ctx(r), Z[0][0], Z[0][1])["end"], (3, "RN"))
        self.assertIsNone(TT.second_trace(ctx(p[:1]), Z[0][0], Z[0][1]))   # 沒有預備

    def test_example_marks(self):
        import entry_examples as EX
        p = [(690, 696, 689, 695), (695, 699, 693, 693), (693, 697, 692, 696), (696, 697, 690, 691)]
        c = ctx(p)
        e = setup_second(c, Z, "RH")
        m = EX.marks(c, e, None, "RH")
        self.assertEqual((m["i_arr"], m["i_first"], m["i_2"], m["i_sig"], m["h1"]), (0, 1, 2, 3, 699))
        q = [(690, 696, 689, 695), (695, 699, 690, 692), (692, 693.5, 691, 693), (693, 693, 688, 689)]
        c = ctx(q)
        m = EX.marks(c, setup_second(c, Z, "RN"), None, "RN")
        self.assertEqual((m["i_first"], m["i_2"], m["low1"]), (1, 2, 690))
        r = [(690, 698, 689, 697), (697, 700, 695, 696), (696, 697, 694.5, 695), (695, 699, 694.5, 698), (698, 698.5, 690, 691)]
        c = ctx(r)
        m = EX.marks(c, setup_second(c, Z, "M"), None, "M")
        self.assertEqual((m["i_p1"], m["i_p2"], m["i_sig"]), (1, 3, 4))


class TestCaseBook(unittest.TestCase):
    def test_arrival_and_alt_exits(self):
        from case_book import alt_exits, arrival
        from zone_playbook import setup_zone
        c = ctx([(690, 693, 689, 692), (692, 696, 691, 695), (695, 699, 693, 693.5), (693.5, 694, 690, 690.5),
                 (690.5, 691, 686, 687), (687, 688, 683, 684)])
        e = setup_zone(c, Z, -1)
        self.assertEqual(arrival(c, e.i_sig, Z[0]), 1)       # 第 1 根從 692 碰進 694
        alt = alt_exits(c, e, Z + [(680, 685)], c.bars[e.i_sig + 1].open)
        self.assertTrue({"zone", "half", "be", "w1", "p3", "none"} <= set(alt))
        self.assertEqual(alt["stop_w1"], 718)                 # 碰進以來最高 699 < 上緣 706 → 706＋寬 12＝718
        self.assertGreaterEqual(alt["none"], alt["zone"])
        self.assertGreater(alt["zone"], 0)                    # 到下一個區間上緣 685 停利


    def test_tag_table(self):
        from case_book import tag_table, tagged
        from market_data import Bar
        ts = int(dt.datetime(2026, 12, 1, 9, tzinfo=dt.timezone(dt.timedelta(hours=8))).timestamp())
        d = {s: [Bar(ts, 1, 1, 1, 100, v)] for s, v in (("A", 6e6), ("B", 4e6), ("C", 9e6))}
        tab = tag_table(d, {"A": 1e8, "B": 1e7, "C": 1e9}, top=2)
        day = dt.date(2026, 12, 1)
        self.assertEqual({k: v[1] for k, v in tab[day].items()}, {"B": 1, "A": 2})   # 週轉 B 40%、A 6%、C 0.9%
        nxt = dt.date(2026, 12, 2)
        self.assertTrue(tagged(tab, "A", d["A"], nxt))
        self.assertFalse(tagged(tab, "B", d["B"], nxt))     # 週轉率第一但量不到 5,000 張
        self.assertFalse(tagged(tab, "C", d["C"], nxt))     # 量夠但週轉率不在前 2
        self.assertFalse(tagged(tab, "A", d["A"], day))     # 當天的量不能用


    def test_zone_stats_rank(self):
        from case_book import zone_stats
        from test_intraday import day_of
        # 一天的 15 分 K 在 100～110 來回；三個區：20 天兩個（n 9、5）、長期一個（n 12）
        zig = [(103, 104, 102, 103), (103, 106, 102, 105), (105, 110, 104, 106), (106, 107, 103, 104), (104, 105, 100, 101),
               (101, 104, 100.5, 103), (103, 106, 102, 105), (105, 109, 104, 106), (106, 107, 103, 104), (104, 105, 100.2, 101),
               (101, 104, 100.8, 103), (103, 104, 102, 103)]
        days15 = [day_of(zig)]
        zs = [(100, 101.7, 9, "20天"), (107, 108.7, 5, "20天"), (104, 105.7, 12, "長期"), (130, 131.7, 20, "20天")]
        zi = zone_stats(zs, days15, 1, [], 105)
        self.assertEqual(zi[(100, 101.7)]["rank"], 1)
        self.assertEqual(zi[(107, 108.7)]["rank"], 2)
        self.assertEqual(zi[(104, 105.7)]["rank"], 1)          # 長期只和長期比
        self.assertFalse(zi[(130, 131.7)]["in"])              # 超出收盤 ±10%，不參加排名
        self.assertEqual(zi[(100, 101.7)]["nz"], 3)
        self.assertIsNone(zi[(104, 105.7)]["z"])              # 沒有 60 分 K → 算不出 λ
        self.assertGreater(zi[(100, 101.7)]["z"], zi[(107, 108.7)]["z"])


if __name__ == "__main__":
    unittest.main()
