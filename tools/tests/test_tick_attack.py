import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from test_intraday import day_of  # noqa: E402
import tick_attack_study as A  # noqa: E402

LO, HI = 694, 706          # 500～1000 元一檔＝1 元；N＝4 檔＝4 元
P = [(692, 696, 693, 695),   # 0 從下面碰進
     (695, 699, 696, 698),   # 1 攻到 699
     (698, 698, 694, 695),   # 2 拉回到 694（699−4）→ 一攻高 H1＝699
     (695, 695, 692, 693),   # 3 低 692
     (693, 697, 693, 696),   # 4 反彈到 697（692＋4…＋5）→ L1＝692
     (696, 698, 695, 697),   # 5 二攻 698
     (697, 697, 693, 694),   # 6 拉回到 693（698−4＝694 以下）→ 二攻不過，H2＝698 ≤ 699
     (694, 695, 690, 691),   # 7
     (691, 692, 688, 689),   # 8
     (689, 690, 687, 688)]   # 9


class TestTickAttack(unittest.TestCase):
    def test_event(self):
        ev = A.attack_events(day_of(P), 690.0, LO, HI, 4)
        self.assertEqual(len(ev), 1)
        self.assertEqual((ev[0]["i_c"], ev[0]["H1"], ev[0]["L1"], ev[0]["H2"]), (6, 699, 692, 698))
        self.assertEqual(A.attack_events(day_of(P), 690.0, LO, HI, 8), [])   # 拉回不到 8 檔：沒有攻擊結束

    def test_n2_earlier(self):
        ev = A.attack_events(day_of(P), 690.0, LO, HI, 4, n2=2)             # 二攻只要拉回 2 檔：第 5 根低 695 ≤ 698−2
        self.assertEqual((ev[0]["i_c"], ev[0]["H2"]), (5, 698))

    def test_entries(self):
        bars = day_of(P)
        ev = A.attack_events(bars, 690.0, LO, HI, 4)[0]
        self.assertEqual(A.enter(bars, ev, LO, HI, "now"), (7, 694, 707.0))
        self.assertEqual(A.enter(bars, ev, LO, HI, "c<lo"), (8, 691, 707.0))   # 第 7 根收 691 < 694 → 第 8 根開盤
        self.assertEqual(A.enter(bars, ev, LO, HI, "m2"), (9, 689, 707.0))     # 第 7、8 根都收在下面
        self.assertEqual(A.enter(bars, ev, LO, HI, "t2"), (7, 692, 707.0))     # 跌到 694−2＝692 觸價
        self.assertEqual(A.enter(bars, ev, LO, HI, "L1"), (7, 691, 707.0))     # 破 L1 692 一檔＝691
        self.assertEqual(A.hold(bars, 7, 692, 707.0), (688, False))

    def test_cancel_over_h1(self):
        q = P[:7] + [(694, 700, 693, 699)] + P[8:]                             # 等的時候盤中過 H1 699 → 取消
        bars = day_of(q)
        ev = A.attack_events(bars, 690.0, LO, HI, 4)[0]
        self.assertIsNone(A.enter(bars, ev, LO, HI, "c<lo"))


if __name__ == "__main__":
    unittest.main()
