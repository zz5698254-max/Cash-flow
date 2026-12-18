import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from test_intraday import day_of  # noqa: E402
import tick_exit_study as X  # noqa: E402

Z2 = (660, 670)                # 下面的區間；500～1000 元一檔＝1 元，M＝4 檔＝4 元
P = [(675, 676, 672, 673),     # 0 還在區間上面
     (671, 671, 668, 669),     # 1 從上面碰進 670
     (668, 668, 665, 666),     # 2 一次下攻低 665
     (666, 670, 666, 669),     # 3 反彈到 670（665＋4…＋5）→ L1＝665
     (669, 671, 668, 670),     # 4 反彈高 671
     (670, 670, 666, 667),     # 5 拉回到 666（671−4＝667 以下）→ 反彈結束
     (667, 668, 665, 666),     # 6 二次下攻低 665，沒破 L1
     (666, 670, 666, 669),     # 7 再反彈到 670 → 止穩確認
     (669, 670, 668, 669),     # 8 回補（開盤 669）
     (669, 671, 668, 670)]     # 9


class TestTickExit(unittest.TestCase):
    def test_support(self):
        bars = day_of(P, every=1)
        self.assertEqual(X.support_confirm(bars, 0, 4, Z2), 7)
        self.assertEqual(X.manage(bars, 0, 673, 680, 7), (669, "target"))
        self.assertEqual(X.manage(bars, 0, 673, 680, None), (670, "close"))
        self.assertEqual(X.manage(bars, 1, 669, 671, 7), (671, "stop"))      # 碰到停損 671 比止穩早

    def test_break_low(self):
        q = P[:6] + [(667, 668, 663, 664)] + P[7:]                          # 二次下攻破了 L1 665 → 新的一次下攻（L1＝663）
        self.assertEqual(X.support_confirm(day_of(q, every=1), 0, 4, Z2), 8)   # 之後 666 沒破 663、反彈到 670 才止穩

    def test_zone_reset(self):
        q = P[:6] + [(667, 668, 658, 659)] + P[7:]                          # 收在下緣 660 以下 → 這個區間作廢
        self.assertIsNone(X.support_confirm(day_of(q, every=1), 0, 4, Z2))


if __name__ == "__main__":
    unittest.main()
