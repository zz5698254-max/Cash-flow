import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from intraday import DayCtx  # noqa: E402
from test_intraday import day_of  # noqa: E402
import m1_rules_study as M  # noqa: E402
from zone_tactics import setup_second  # noqa: E402

Z = [(694, 706)]          # 寬 12：¼ 寬＝3


def ctx(p, prev=689.0):
    return DayCtx(dt.date(2026, 12, 1), day_of(p), prev_close=prev)


STRUCT = [(690, 696, 689, 695), (695, 700, 694, 699), (699, 699, 694, 695),   # 碰進、攻到 700、收 695 回落 4 → H1＝700
          (695, 695, 690, 691), (691, 697, 691, 696),                         # 低 690、收 696 反彈 5 → L1＝690
          (696, 698, 695, 697), (697, 697, 692, 693),                         # 二攻到 698、收 693 回落 4 → H2＝698 ≤ 700
          (693, 694, 689, 689)]                                               # 收 689 破 L1 690 → 空


class TestM1Rules(unittest.TestCase):
    def test_break_variants(self):
        p = [(690, 696, 689, 695), (695, 696, 692, 693), (693, 694, 691, 692), (692, 693, 689, 690)]
        self.assertEqual(M.setup_break(ctx(p), Z).i_sig, 1)
        self.assertEqual(M.setup_break(ctx(p), Z, need=2).i_sig, 2)
        e = M.setup_break(ctx(p), Z, margin=0.25)                 # 要收在 691 以下
        self.assertEqual((e.i_sig, e.stop), (3, 707.0))

    def test_structure(self):
        e = M.setup_structure(ctx(STRUCT), Z, 0.25)
        self.assertEqual((e.i_sig, e.stop), (7, 707.0))           # 區間停損：上緣 706＋1 檔
        self.assertEqual(M.setup_structure(ctx(STRUCT), Z, 0.25, h2_stop=True).stop, 699.0)   # H2 698＋1 檔
        hh = STRUCT[:5] + [(696, 701, 695, 700)] + STRUCT[6:]     # 二攻 701 過了 700 → 變成新的攻擊，不進場
        self.assertIsNone(M.setup_structure(ctx(hh), Z, 0.25))
        self.assertIsNone(M.setup_structure(ctx(STRUCT), Z, 0.5))  # ½ 寬＝6：回落不夠，轉折不成立

    def test_second_h2_stop(self):
        p = [(690, 696, 689, 695), (695, 699, 693, 693), (693, 697, 692, 696), (696, 697, 690, 691)]
        c = ctx(p)
        e = M.second_h2_stop(c, setup_second(c, Z, "RH"), "RH")
        self.assertEqual((e.i_sig, e.stop), (3, 698.0))           # 第一次收破之後最高 697＋1 檔


if __name__ == "__main__":
    unittest.main()
