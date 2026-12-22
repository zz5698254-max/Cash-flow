import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import zone_tool as ZT  # noqa: E402
import zone_tool_mobile as M  # noqa: E402
from market_data import Bar  # noqa: E402


def bars(rows):
    return [Bar(86400 * k, c, h, lo, c, 1000) for k, (h, lo, c) in enumerate(rows)]


class TestSurged(unittest.TestCase):
    def check(self, rows, want):
        for mod in (ZT, M):                                 # 兩份要一致
            self.assertIs(mod.surged(bars(rows)), want)

    def test_cases(self):
        y4540 = [(54.5, 49.7, 50.1), (53.5, 49.05, 50.6), (53, 47, 52.2), (57.4, 54.1, 57.4), (63.1, 61, 63.1), (68.3, 63.5, 66.7)]
        self.check(y4540, True)                             # 使用者舉的例子（12/21 收盤）
        flat = [(101, 99, 100)] * 4
        self.check(flat + [(105, 102, 105), (110, 106, 110)], True)       # 2 個跳空
        self.check(flat + [(105, 100, 105), (110, 106, 110)], False)      # 1 個跳空、5 日漲 10%
        self.check([(101, 99, 100), (110, 100, 110), (118, 109, 118), (125, 117, 124), (131, 122, 128), (132, 125, 130)], True)  # 5 日 +30%、沒跳空
        self.check(flat, False)                             # 資料不夠


if __name__ == "__main__":
    unittest.main()
