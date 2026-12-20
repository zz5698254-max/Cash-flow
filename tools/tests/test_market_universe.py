import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import market_universe as M  # noqa: E402


class TestMarketUniverse(unittest.TestCase):
    def test_parse(self):
        tw = {"tables": [{"fields": ["指數"], "data": [["x"]]},
                         {"fields": ["證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額", "開盤價", "最高價", "最低價", "收盤價"],
                          "data": [["2330", "台積電", "30,000,000", "1", "1", "1", "1", "1", "1,000.00"],
                                   ["0050", "元大台灣50", "9,000,000", "1", "1", "1", "1", "1", "200"],
                                   ["2603", "長榮", "0", "0", "0", "--", "--", "--", "--"]]}]}
        self.assertEqual(M.parse_twse(tw), {"2330.TW": [30000000.0, 1000.0], "2603.TW": [0.0, None]})
        self.assertEqual(M.parse_twse({"stat": "很抱歉，沒有符合條件的資料!"}), {})
        tp = {"tables": [{"fields": ["代號", "名稱", "收盤", "漲跌", "開盤", "最高", "最低", "均價", "成交股數", "成交金額(元)",
                                     "成交筆數", "最後買價", "最後買量(千股)", "最後賣價", "最後賣量(千股)", "發行股數"],
                          "data": [["4979", "華星光", "205.50", "", "", "", "", "", "64,010,000", "", "", "", "", "", "", "140,000,000"],
                                   ["00679B", "x", "28", "", "", "", "", "", "1", "", "", "", "", "", "", "1"]]}]}
        self.assertEqual(M.parse_tpex(tp), {"4979.TWO": [64010000.0, 205.5, 140000000.0]})

    def test_build_lists(self):
        d1, d2 = dt.date(2025, 1, 2), dt.date(2025, 1, 3)
        # A：週轉 10%、量 6,000 張；B：週轉 5%、量 4,000 張（不夠 5,000 張）；C：上櫃用當天股數
        day1 = {"1111.TW": [6e6, 100.0], "2222.TW": [4e6, 50.0], "3333.TWO": [1e7, 20.0, 1e9]}
        day2 = {"1111.TW": [6e6, 110.0], "2222.TW": [4e6, 50.0], "3333.TWO": [1e7, 20.0, 1e9]}
        sh = {"1111.TW": 6e7, "2222.TW": 8e7}
        L = M.build_lists([(d1, day1), (d2, day2)], sh, top=2)
        r = L[1]["rows"]
        self.assertEqual(set(r), {"1111.TW", "3333.TWO"})
        self.assertAlmostEqual(r["1111.TW"]["to"], 0.1)
        self.assertEqual(r["1111.TW"]["rank"], 1)
        self.assertAlmostEqual(r["1111.TW"]["chg"], 0.1)
        self.assertTrue(r["1111.TW"]["A"] and r["1111.TW"]["B"])
        self.assertFalse(r["3333.TWO"]["A"])           # 週轉 1% 排第 3 名（全市場 top=2 之外）
        self.assertTrue(r["3333.TWO"]["B"])            # 量夠的裡面排第 2
        self.assertIsNone(L[0]["rows"]["1111.TW"]["chg"])

    def test_load_universe(self):
        import tempfile
        import sj_backtest as B
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "u.csv")
            open(p, "w", encoding="utf-8").write("day,sym,turnover,rank,lots,close,chg,A,B\n"
                                                 "2025-01-03,1111.TW,0.1,1,6000,110,0.1,1,1\n"
                                                 "2025-01-03,3333.TWO,0.01,3,10000,20,0,0,1\n")
            self.assertEqual(B.load_universe(p, "A"), {(dt.date(2025, 1, 3), "1111.TW")})
            self.assertEqual(len(B.load_universe(p, "B")), 2)


if __name__ == "__main__":
    unittest.main()
