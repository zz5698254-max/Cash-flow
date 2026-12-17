import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import tick_entry as T  # noqa: E402
from market_data import Bar  # noqa: E402

T0 = int(dt.datetime(2026, 12, 1, 9, 30, tzinfo=dt.timezone(dt.timedelta(hours=8))).timestamp())


def bars(ohlc):
    return [Bar(T0 + 60 * i, o, h, l, c) for i, (o, h, l, c) in enumerate(ohlc)]


class TestEntries(unittest.TestCase):
    # 區間下緣 100、停損 103；訊號 5 分 K 收 98
    def test_second_push_fails_then_short(self):
        m1 = bars([(98, 98.5, 97.5, 98),      # 0 直接空在 98
                   (98, 99.5, 97.9, 99.2),    # 1 反彈，高 99.5 ≥ retest 99
                   (99.2, 99.4, 98.6, 98.7),  # 2 收 98.7 沒破反彈 K 低 97.9
                   (98.7, 98.8, 97.6, 97.7),  # 3 收 97.7 破 97.9 → 下一根開盤空
                   (97.6, 97.8, 96.0, 96.2),  # 4 進場 97.6
                   (96.2, 96.5, 95.0, 95.5)])
        f = T.entries(m1, 0, 100.0, 98.0, 103.0, wait=10, frac=0.5)
        self.assertEqual(f["B0"].entry, 98)
        self.assertEqual(f["T"].entry, 97.6)
        self.assertEqual(f["T"].i, 4)
        self.assertIsNone(f["L"].entry)          # 沒反彈到 99.9（掛 99.9、要高 ≥ 100）
        self.assertEqual(f["L"].why, "miss")

    def test_limit_fill_and_void(self):
        m1 = bars([(98, 98.5, 97.5, 98), (98, 100.2, 97.9, 99.8), (99.8, 99.9, 98, 98.2)])
        f = T.entries(m1, 0, 100.0, 98.0, 103.0, wait=10)
        self.assertEqual(f["L"].entry, 99.9)
        m2 = bars([(98, 98.5, 97.5, 98), (98, 103.5, 97.9, 103)])   # 先碰停損
        f2 = T.entries(m2, 0, 100.0, 98.0, 103.0, wait=10)
        self.assertEqual((f2["L"].why, f2["T"].why, f2["Tc"].why), ("void", "void", "void"))

    def test_chase_when_no_push(self):
        m1 = bars([(98, 98.2, 97.5, 97.6)] + [(97.5 - i * 0.2, 97.6 - i * 0.2, 97.2 - i * 0.2, 97.3 - i * 0.2) for i in range(6)])
        f = T.entries(m1, 0, 100.0, 98.0, 103.0, wait=3)
        self.assertEqual(f["T"].why, "miss")
        self.assertEqual(f["Tc"].i, 3)
        self.assertEqual(f["Tc"].entry, m1[3].open)

    def test_exit(self):
        m1 = bars([(98, 98.5, 97, 97.5), (97.5, 103.2, 97, 103)])
        self.assertEqual(T.exit_1m(m1, 0, 98, 103, True), (103, "stop"))
        m2 = bars([(98, 98.5, 97, 97.5), (97.5, 97.6, 96, 96.5)])
        self.assertEqual(T.exit_1m(m2, 0, 98, 103, True), (96.5, "close"))


if __name__ == "__main__":
    unittest.main()



class TestSecondPush(unittest.TestCase):
    # 區間 100～102，一攻高 101.5，停損 102.5；訊號後第 0 根開始看
    def test_fail_below_cap(self):
        m = bars([(99, 99.2, 98.5, 98.8), (98.8, 100.4, 99.8, 100.2), (100.2, 100.3, 99.5, 99.6), (99.6, 99.7, 99, 99.1)])
        f = T.second_push(m, 0, 100, 101.5, 102.5)
        self.assertEqual((f.entry, f.i), (99.6, 3))      # 第 1 根反彈回區間（二攻），第 2 根收破它的低點 99.8 → 第 3 根開盤空

    def test_over_miss_void(self):
        over = bars([(99, 99.2, 98.5, 98.8), (98.8, 101.6, 99.8, 101), (101, 101.1, 99, 99.2), (99.2, 99.3, 99, 99)])
        self.assertEqual(T.second_push(over, 0, 100, 101.5, 102.5).why, "over")   # 二攻過了一攻高 101.5
        self.assertEqual(T.second_push(over, 0, 100, 102, 102.5).i, 3)                   # cap 換成上緣 102 → 沒過，會進場
        miss = bars([(99, 99.2, 98.5, 98.8), (98.8, 99.5, 98, 98.2), (98.2, 98.3, 97, 97.1)])
        self.assertEqual(T.second_push(miss, 0, 100, 101.5, 102.5).why, "miss")   # 直接跌，沒有二攻
        void = bars([(99, 102.6, 98.5, 102)])
        self.assertEqual(T.second_push(void, 0, 100, 103, 102.5).why, "void")
