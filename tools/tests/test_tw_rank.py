import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import tw_rank as T  # noqa: E402


class TestTwRank(unittest.TestCase):
    def test_parse_rank(self):
        html = ('xx[{"change":"70","changePercent":"+3.47%","price":"2090","rank":"42","symbol":"2330.TW",'
                '"volume":"30676000","symbolName":"台積電","volK":30676},{"change":"1","symbol":"0050.TW",'
                '"volume":"1000","symbolName":"元大台灣50","volK":1}]yy')
        rs = T.parse_rank(html)
        self.assertEqual([r["symbol"] for r in rs], ["2330.TW", "0050.TW"])
        self.assertEqual(rs[0]["volume"], 30676000)
        self.assertEqual(rs[0]["name"], "台積電")

    def test_parse_profile(self):
        html = ('"symbolName":"研華"...<span>已發行普通股數</span></span>'
                '<div class="Py(8px)">869,046,008</div>')
        self.assertEqual(T.parse_profile(html), ("研華", 869046008))
        self.assertEqual(T.parse_profile("nothing"), (None, None))

    def test_turnover_table(self):
        vols = {"A.TW": 100, "B.TW": 300, "0050.TW": 999, "C.TWO": 50}
        prof = {"A.TW": {"name": "a", "shares": 1000}, "B.TW": {"name": "b", "shares": 1000},
                "0050.TW": {"name": "etf", "shares": 10}, "C.TWO": {"name": "c", "shares": None}}
        t = T.turnover_table(vols, prof, n=1)
        self.assertEqual([r["symbol"] for r in t], ["B.TW", "A.TW"])  # ETF、沒股數的去掉
        self.assertAlmostEqual(t[0]["turnover"], 0.3)
        self.assertEqual([r["top"] for r in t], [True, False])
        self.assertEqual([r["rank"] for r in t], [1, 2])


if __name__ == "__main__":
    unittest.main()
