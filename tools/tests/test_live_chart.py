"""看盤工具（tools/live_chart）的單元測試：只測純運算和解析，不連網路。"""

import datetime as dt
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from live_chart import bars as B  # noqa: E402
from live_chart import feeds as F  # noqa: E402


def bar(t, o, h, l, c, v=1):
    return {"t": t, "o": o, "h": h, "l": l, "c": c, "v": v}


class TimeTest(unittest.TestCase):
    def test_et_dst(self):
        self.assertEqual(B.et_offset_hours(B.tpe_ts(2026, 12, 15, 12)), -5)
        self.assertEqual(B.et_offset_hours(B.tpe_ts(2026, 7, 1, 12)), -4)
        # 2026-03-08 02:00 EST 起夏令
        self.assertEqual(B.et_offset_hours(B.et_ts(2026, 3, 8, 1, 59)), -5)
        self.assertEqual(B.et_offset_hours(B.et_ts(2026, 3, 8, 3, 0)), -4)

    def test_fomc_time_in_taipei(self):
        # 2026-12-09 14:00 美東 = 台北 12/10 03:00（market_context.md 已查證）
        self.assertEqual(B.et_ts(2026, 12, 9, 14), B.tpe_ts(2026, 12, 10, 3))

    def test_cme_trade_date(self):
        self.assertEqual(B.cme_trade_date(B.tpe_ts(2026, 12, 15, 11, 50)), dt.date(2026, 12, 15))  # 美東 12/14 22:50
        self.assertEqual(B.cme_trade_date(B.tpe_ts(2026, 12, 15, 5, 0)), dt.date(2026, 12, 14))    # 美東 12/14 16:00
        self.assertEqual(B.cme_trade_date(B.tpe_ts(2026, 12, 12, 8, 0)), dt.date(2026, 12, 14))    # 週五 19:00 → 週一

    def test_tx_session_and_trade_date(self):
        self.assertEqual(B.tx_session(B.tpe_ts(2026, 12, 15, 8, 45))[0], "day")
        self.assertIsNone(B.tx_session(B.tpe_ts(2026, 12, 15, 13, 45)))
        self.assertEqual(B.tx_session(B.tpe_ts(2026, 12, 15, 4, 59)),
                         ("night", B.tpe_ts(2026, 12, 14, 15, 0)))
        # 週五夜盤屬於下週一
        self.assertEqual(B.tx_trade_date(B.tpe_ts(2026, 12, 12, 1, 0)), (dt.date(2026, 12, 14), "night"))
        self.assertEqual(B.tx_trade_date(B.tpe_ts(2026, 12, 14, 9, 0)), (dt.date(2026, 12, 14), "day"))


class AggregateTest(unittest.TestCase):
    def test_merge(self):
        out = B.merge([bar(60, 2, 3, 1, 2), bar(0, 1, 2, 0.5, 1.5), bar(60, 2, 4, 2, 3)])
        self.assertEqual([b["t"] for b in out], [0, 60])
        self.assertEqual(out[1], {"t": 60, "o": 2, "h": 4, "l": 1, "c": 3, "v": 2})

    def test_tx_hour_anchored_at_open(self):
        key = B.tx_bucket(60)
        self.assertEqual(key(bar(B.tpe_ts(2026, 12, 15, 9, 44), 0, 0, 0, 0)), B.tpe_ts(2026, 12, 15, 8, 45))
        self.assertEqual(key(bar(B.tpe_ts(2026, 12, 15, 9, 45), 0, 0, 0, 0)), B.tpe_ts(2026, 12, 15, 9, 45))
        k4 = B.tx_bucket(240)
        self.assertEqual(k4(bar(B.tpe_ts(2026, 12, 15, 13, 0), 0, 0, 0, 0)), B.tpe_ts(2026, 12, 15, 12, 45))
        self.assertEqual(k4(bar(B.tpe_ts(2026, 12, 16, 0, 30), 0, 0, 0, 0)), B.tpe_ts(2026, 12, 15, 23, 0))

    def test_cme_4h_anchored_at_18et(self):
        key = B.cme_bucket(240)
        # 冬令：美東 18:00 = 台北 07:00 → 四小時 K 從 07:00、11:00、15:00…
        self.assertEqual(key(bar(B.tpe_ts(2026, 12, 15, 12, 0), 0, 0, 0, 0)), B.tpe_ts(2026, 12, 15, 11, 0))
        self.assertEqual(key(bar(B.tpe_ts(2026, 12, 15, 6, 30), 0, 0, 0, 0)), B.tpe_ts(2026, 12, 15, 3, 0))

    def test_week_key(self):
        d = B.date_ts(dt.date(2026, 12, 17))
        self.assertEqual(B.week_key(bar(d, 0, 0, 0, 0)), B.date_ts(dt.date(2026, 12, 14)))

    def test_sma(self):
        self.assertEqual(B.sma([1, 2, 3, 4], 2), [None, 1.5, 2.5, 3.5])


class ZigzagTest(unittest.TestCase):
    def test_swings(self):
        seq = [(100, 100), (105, 101), (110, 104), (108, 102), (103, 98), (101, 95), (104, 99), (107, 103), (106, 104)]
        bars = [bar(i * 60, l, h, l, h) for i, (h, l) in enumerate(seq)]
        zz = B.zigzag(bars, 10)
        self.assertEqual([(p["kind"], p["p"]) for p in zz], [("L", 100), ("H", 110), ("L", 95), ("H", 107)])
        self.assertEqual([p["t"] for p in zz], sorted(p["t"] for p in zz))

    def test_small_moves_no_swing(self):
        bars = [bar(i * 60, 100, 102, 99, 101) for i in range(10)]
        self.assertEqual(B.zigzag(bars, 10), [])


class RealtimeOverlayTest(unittest.TestCase):
    def test_ticks_to_1m(self):
        st = {}
        B.ticks_to_1m(st, [{"t": 120.5, "p": 10, "v": 1}, {"t": 150, "p": 12, "v": 2}, {"t": 179.9, "p": 9, "v": 1},
                           {"t": 181, "p": 11}])
        self.assertEqual(st[120], {"t": 120, "o": 10, "h": 12, "l": 9, "c": 9, "v": 4})
        self.assertEqual(st[180]["c"], 11)

    def test_overlay_15m(self):
        key = lambda b: b["t"] - b["t"] % 900  # noqa: E731
        base = [bar(0, 100, 101, 99, 100, 10), bar(900, 100, 102, 99, 101, 10)]   # Yahoo 15 分（延遲，第二根不完整）
        m1 = [bar(900, 100, 101, 99, 100, 1), bar(960, 100, 102, 100, 101, 1)]   # Yahoo 1 分到 16 分
        rt = [bar(1020, 101, 105, 101, 104, 3), bar(1080, 104, 106, 103, 105, 2)]  # 即時 17、18 分
        out = B.overlay_realtime(base, m1, rt, key)
        self.assertEqual(out[0], base[0])
        self.assertEqual(out[1], {"t": 900, "o": 100, "h": 106, "l": 99, "c": 105, "v": 7})
        self.assertEqual(len(out), 2)

    def test_overlay_rt_overrides_same_minute(self):
        out = B.overlay_realtime([bar(0, 1, 1, 1, 1)], [bar(0, 1, 1, 1, 1), bar(60, 2, 2, 2, 2)],
                                 [bar(60, 3, 3, 3, 3)], lambda b: b["t"])
        self.assertEqual([b["c"] for b in out], [1, 3])

    def test_basis(self):
        m1 = [bar(0, 1, 1, 1, 100), bar(60, 1, 1, 1, 101)]
        rt = [bar(0, 1, 1, 1, 400), bar(60, 1, 1, 1, 402), bar(120, 1, 1, 1, 403)]
        self.assertEqual(B.basis_check(m1, rt), 301)
        self.assertIsNone(B.basis_check(m1, [bar(600, 1, 1, 1, 1)]))


class ParseTest(unittest.TestCase):
    def test_mis_night(self):
        rt = {"SymbolID": "TXFL6-M", "Quote": {"CDate": "20261214"}, "Field": ["T", "O", "H", "L", "C", "V"],
              "Ticks": [["150100", "37300", "37300", "37204", "37230", "234"],
                        ["046000", "36636", "36693", "36630", "36630", "55"],
                        ["050000", "36652", "36693", "36630", "36630", "67"]]}
        out = F.parse_mis_1m(rt)
        self.assertEqual(out[0]["t"], B.tpe_ts(2026, 12, 14, 15, 0))    # T 是分鐘結束時間
        self.assertEqual(out[-1]["t"], B.tpe_ts(2026, 12, 15, 4, 59))   # 046000、050000 都併到 04:59
        self.assertEqual(out[-1]["v"], 122)
        self.assertEqual(len(out), 2)

    def test_daily_ticks_front_month(self):
        csv = ("成交日期,商品代號,到期月份(週別),成交時間,成交價格,成交數量(B+S),近月價格,遠月價格,開盤集合競價 \n"
               "20261211,TX     ,202612     ,150000,37000,4,-,-,*\n"
               "20261211,TX     ,202701     ,150001,37200,2,-,-, \n"
               "20261211,TX     ,202612/202701,150002,150,2,-,-, \n"
               "20261212,TX     ,202612     ,045959,37100,2,-,-, \n"
               "20261214,TX     ,202612     ,084500,37600,354,-,-,*\n"
               "20261214,TX     ,202612     ,134500,37066,10,-,-, \n"
               "20261214,MTX    ,202612     ,084500,37600,9,-,-, \n").encode("big5")
        out = F.parse_daily_ticks(csv, dt.date(2026, 12, 14))
        by_t = {b["t"]: b for b in out}
        self.assertEqual(by_t[B.tpe_ts(2026, 12, 11, 15, 0)]["v"], 2)        # 只有 202612，B+S 除以 2
        self.assertIn(B.tpe_ts(2026, 12, 12, 4, 59), by_t)
        self.assertEqual(by_t[B.tpe_ts(2026, 12, 14, 8, 45)]["o"], 37600)
        self.assertIn(B.tpe_ts(2026, 12, 14, 13, 44), by_t)                  # 13:45 收盤併到 13:44
        self.assertEqual(len(out), 4)

    def test_fut_daily(self):
        text = ("交易日期,契約,到期月份(週別),開盤價,最高價,最低價,收盤價,漲跌價,漲跌%,成交量,結算價,未沖銷契約數,"
                "最後最佳買價,最後最佳賣價,歷史最高價,歷史最低價,是否因訊息面暫停交易,交易時段,價差對單式委託成交量\n"
                "2026/12/14,TX,202612  ,37600,37829,36987,37066,544,1.49%,116120,37104,57024,37066,37071,50560,27382,,一般,,\n"
                "2026/12/14,TX,202612  ,36659,37499,36180,37301,779,2.13%,45089,-,-,37300,37329,50560,27382,,盤後,,\n"
                "2026/12/14,TX,202701  ,37700,37900,37100,37200,10,0.1%,500,-,-,1,1,1,1,,一般,,\n"
                "2026/12/14,TX,202612/202701    ,148,168,130,159,-,-,50678,-,-,159,164,207,60,,一般,7186,\n")
        out = F.parse_fut_daily(text)
        self.assertEqual(out[("2026-12-14", "day")]["c"], 37066)
        self.assertEqual(out[("2026-12-14", "night")]["o"], 36659)
        self.assertEqual(len(out), 2)

    def test_fomc(self):
        html = ('<h4><a id="1">2027 FOMC Meetings</a></h4>'
                '<div class="fomc-meeting__month col"><strong>January</strong></div>'
                '<div class="fomc-meeting__date col">26-27</div>'
                '<div class="fomc-meeting__month col"><strong>Apr/May</strong></div>'
                '<div class="fomc-meeting__date col">30-1*</div>'
                '<h4><a id="2">2026 FOMC Meetings</a></h4>'
                '<div class="fomc-meeting__month col"><strong>December</strong></div>'
                '<div class="fomc-meeting__date col">8-9*</div>')
        ev = F.parse_fomc(html)
        self.assertEqual([e["ts"] for e in ev],
                         [B.tpe_ts(2026, 12, 10, 3), B.tpe_ts(2027, 1, 28, 3), B.et_ts(2027, 5, 1, 14)])
        self.assertIn("點陣圖", ev[0]["title"])

    def test_cbc(self):
        html = ('<li><span class="num">4</span><time>2026-09-17</time><a href="/tw/cp-357-1.html" '
                'title="中央銀行理監事聯席會議決議新聞稿">x</a></li>'
                '<li><time>2026-09-17</time><a href="/tw/cp-357-2.html" title="記者會參考資料">y</a></li>')
        ev = F.parse_cbc(html)
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["ts"], B.tpe_ts(2026, 9, 17, 16))


if __name__ == "__main__":
    unittest.main()


class KGIMonthTest(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "live_chart"))
        import kgi_nq  # 只測月份推算，不需要 pythonnet
        self.k = kgi_nq

    def test_yahoo_name(self):
        self.assertEqual(self.k.month_from_yahoo_name("Nasdaq 100 Dec 26"), "202612")
        self.assertEqual(self.k.month_from_yahoo_name("Nasdaq 100 Mar 27"), "202703")
        self.assertIsNone(self.k.month_from_yahoo_name("NQ=F"))

    def test_front_quarter(self):
        self.assertEqual(self.k.third_friday(2026, 12), dt.date(2026, 12, 18))
        self.assertEqual(self.k.front_quarter(dt.date(2026, 12, 1)), "202612")
        self.assertEqual(self.k.front_quarter(dt.date(2026, 12, 15)), "202703")   # 到期前 8 天內換月
        self.assertEqual(self.k.front_quarter(dt.date(2027, 2, 1)), "202703")
