import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import margin_fetch as MF  # noqa: E402
import margin_study as G  # noqa: E402


class TestMargin(unittest.TestCase):
    def test_parse_twse(self):
        f = ["代號", "名稱", "買進", "賣出", "現金償還", "前日餘額", "今日餘額", "次一營業日限額", "買進", "賣出", "現券償還", "前日餘額", "今日餘額", "次一營業日限額", "資券互抵", "註記"]
        j = {"tables": [{"fields": ["項目", "今日餘額"], "data": []}, {"fields": f, "data": [["4540 ", "全球傳動", "1,006", "411", "3", "6,021", "6,613", "28,796", "21", "53", "0", "303", "335", "28,796", "20", "X "]]}]}
        self.assertEqual(MF.parse_twse(j), {"4540": [6021, 6613, 28796, 303, 335, 28796, "X"]})
        self.assertEqual(MF.parse_twse({"stat": "沒有資料"}), {})

    def test_parse_finmind_same_shape(self):
        r = {"date": "2026-12-24", "MarginPurchaseYesterdayBalance": 6021, "MarginPurchaseTodayBalance": 6613, "MarginPurchaseLimit": 28796, "ShortSaleYesterdayBalance": 303, "ShortSaleTodayBalance": 335, "ShortSaleLimit": 28796, "Note": "X "}
        self.assertEqual(MF.parse_finmind([r]), {"2026-12-24": [6021, 6613, 28796, 303, 335, 28796, "X"]})

    def test_feats(self):
        f = G.feats([900, 1000, 9999, 150, 200, 9999, ""], [100] * 19 + [500])
        self.assertEqual((f["a"], f["b"], round(f["c"], 6)), (.2, .1, round(200 / 120, 6)))
        for m in (None, [1, 0, 9, 1, 1, 9, ""], [1, 5, 9, 0, 0, 0, ""]):          # 沒資料、沒融資、不能融券
            self.assertIsNone(G.feats(m, [100]))

    def test_nox(self):
        v = {"f": {"b": 0}, "m": [1, 1, 1, 1, 1, 1, ""], "halt": False}
        self.assertTrue(G.nox(v))
        for ch in ({"f": None}, {"m": [1, 1, 1, 1, 1, 1, "X"]}, {"halt": True}):  # 不能融券、停券、暫停先賣後買
            self.assertFalse(G.nox({**v, **ch}))

    def test_roc(self):
        self.assertEqual(G.roc("116/01/04"), dt.date(2027, 1, 4))


if __name__ == "__main__":
    unittest.main()
