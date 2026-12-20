import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from test_intraday import day_of  # noqa: E402
import vwap_study as V  # noqa: E402

BASE = [(100, 101, 99, 100), (100, 100, 97, 97.5), (97.5, 98, 97, 97.2), (97.2, 98.8, 97, 97.5), (97.5, 97.6, 96.8, 97),
        (97, 98.3, 96.9, 97.1), (97.1, 97.3, 96.5, 96.8), (96.8, 97.9, 96.6, 96.7), (96.7, 96.8, 96, 96.2)]


class TestVwapAttacks(unittest.TestCase):
    def test_three_attacks(self):
        # 均價約 98.5 → 98.0 → 97.7：第 3、5、7 根碰到均價又收回下面，都沒過第一次的最高 98.8
        x = V.vwap_attacks(day_of(BASE + [(96.2, 96.4, 95, 95.5)] * 4))
        self.assertEqual({k: v[0] for k, v in x.items()}, {1: 3, 2: 5, 3: 7})
        self.assertEqual(x[1][1], 98.9)                    # 停損＝最高 98.8＋1 檔

    def test_cancel_over_high(self):
        px = list(BASE)
        px[5] = (97, 99.0, 96.9, 97.1)                     # 二攻過了一攻高 98.8：取消
        x = V.vwap_attacks(day_of(px + [(96.2, 96.4, 95, 95.5)] * 4))
        self.assertEqual(set(x), {1})

    def test_cancel_close_above(self):
        px = list(BASE)
        px[3] = (97.2, 99.5, 97, 99.2)                     # 收在均價上：穿過去，不算一攻
        x = V.vwap_attacks(day_of(px + [(96.2, 96.4, 95, 95.5)] * 4))
        self.assertNotIn(3, [v[0] for v in x.values()])


if __name__ == "__main__":
    unittest.main()
