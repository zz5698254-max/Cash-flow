import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from test_intraday import day_of  # noqa: E402
import daily_zone_study as D  # noqa: E402
from intraday import Costs  # noqa: E402
from zone_playbook import net_ret  # noqa: E402

ZS = [(100, 102, 5, "20天")]   # 100～500 元一檔＝0.5


class TestDailyZone(unittest.TestCase):
    def test_limit_and_stop(self):
        self.assertEqual(D.limit_up(95), 104.5)
        self.assertEqual(D.stop_of(102), 102.5)

    def test_trades(self):
        t = D.trades(99, 101, 98, 95, ZS, Costs())
        self.assertAlmostEqual(t["open"][0], net_ret(99, 98, -1))          # 沒碰到停損 102.5 → 收盤出
        self.assertAlmostEqual(t["touch"][0], net_ret(100, 98, -1))        # 碰到下緣 100 → 掛單成交
        t = D.trades(99, 103, 98, 95, ZS, Costs())
        self.assertTrue(t["open"][1] and t["touch"][1])
        self.assertAlmostEqual(t["open"][0], net_ret(99, 102.5, -1))
        t = D.trades(99, 99.5, 98, 95, ZS, Costs())
        self.assertNotIn("touch", t)                                       # 沒碰到下緣不做
        self.assertNotIn("open", D.trades(99, 99.5, 98, 95, [(120, 122, 5, "")], Costs()))   # 上方 10% 內沒區間

    def test_h60(self):
        bars = day_of([(99, 101, 98.5, 99.5), (99.5, 100, 97, 97.5), (97.5, 98, 96, 96.5), (96.5, 97, 95, 95.5),
                       (95.5, 96, 95, 95.2)], every=60)
        r = D.h60_trade(bars, 99.0, ZS, Costs())
        self.assertAlmostEqual(r[0], net_ret(99.5, 95.2, -1))              # 09:00 碰進又收回 → 10:00 開盤空
        self.assertFalse(r[1])
        self.assertIsNone(D.h60_trade(bars, 99.0, [(110, 112, 5, "")], Costs()))


if __name__ == "__main__":
    unittest.main()
