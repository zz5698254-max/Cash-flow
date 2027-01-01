import datetime as dt
import gzip
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import live_server as L  # noqa: E402
import zone_tool_mobile as M  # noqa: E402

T0 = dt.datetime(2026, 12, 18, 9, 0, tzinfo=M.TZ)


def bars_of(px):
    return [M.Bar(int((T0 + dt.timedelta(minutes=5 * i)).timestamp()), o, h, l, c, 1000.0) for i, (o, h, l, c) in enumerate(px)]


ZONES = [(100.0, 102.0, 5, "20天"), (95.0, 96.0, 6, "長期")]
# 碰進 100～102 → 第一次收回下緣（預備）→ 二攻沒過一攻高、再收回下緣（RH 進場，第 4 根）→ 第 5 根開盤 99.6 空
BASE = [(98, 99, 97.5, 98.5), (98.5, 100.8, 98.4, 100.5), (100.5, 101, 99.2, 99.5), (99.5, 100.4, 99.4, 100.2),
        (100.2, 100.5, 99.3, 99.6), (99.6, 99.8, 98, 98.2), (98.2, 98.5, 97, 97.4)]


def done_at(bars, k):
    return bars[k].ts + 300


class TestEvaluate(unittest.TestCase):
    def test_pend_signal_hold(self):
        b = bars_of(BASE)
        st = L.evaluate(b[:3], done_at(b, 2), 98, ZONES, 15)
        self.assertEqual(st["kind"], "pend")
        self.assertIn("預備", st["text"])
        self.assertEqual([m["label"] for m in st["marks"]], ["預備"])
        st = L.evaluate(b[:5], done_at(b, 4), 98, ZONES, 25)
        self.assertEqual(st["kind"], "signal")
        self.assertEqual(st["stop"], 102.5)                       # max(一攻高 101, 上緣 102)＋1 檔
        st = L.evaluate(b, done_at(b, 6), 98, ZONES, 35)
        self.assertEqual(st["kind"], "hold")
        self.assertEqual(st["entry"], 99.6)
        self.assertAlmostEqual(st["pnl"], L.net_short(99.6, 97.4))
        self.assertTrue(any(ln["kind"] == "support" and "95～96" in ln["label"] for ln in st["lines"]))
        live = L.evaluate(b, done_at(b, 5), 98, ZONES, 35)       # 最後一根還沒收完：一樣算持有，現價用它
        self.assertEqual(live["kind"], "hold")

    def test_page_can_box_the_zone(self):
        """看盤頁的橘框靠文字裡的「（區間 下緣～上緣）」找是哪一區：格式和取整要跟送給頁面的 zones 一樣；預備不框。"""
        pat = re.compile(r"（區間 ([\d.,]+)～([\d.,]+)）")
        with open(os.path.join(os.path.dirname(L.__file__), "live_page.html"), encoding="utf-8") as f:
            self.assertIn(r"/（區間 ([\d.,]+)～([\d.,]+)）/", f.read())
        for k in (1, 12.34):                                        # 12.34 倍：上千元、有小數的價位也要對得上
            zs = [(lo * k, hi * k, n, src) for lo, hi, n, src in ZONES]
            b = bars_of([tuple(v * k for v in r) for r in BASE])
            st = L.evaluate(b, done_at(b, 6), 98 * k, zs, 35)
            self.assertEqual(st["marks"][0]["label"], "訊號")
            self.assertEqual(pat.search(st["text"]).groups(), tuple(M.fp(v) for v in M.round_zone(*zs[0][:2])))
        b = bars_of(BASE)
        self.assertNotIn("訊號", [m["label"] for m in L.evaluate(b[:3], done_at(b, 2), 98, ZONES, 15)["marks"]])

    def test_bonus_turns(self):
        b = bars_of(BASE)
        self.assertNotIn("加分", L.evaluate(b[:5], done_at(b, 4), 98, ZONES, 25)["text"])
        z21 = [(100.0, 102.0, 21, "20天"), (95.0, 96.0, 6, "長期")]
        self.assertIn("加分：轉折 21", L.evaluate(b[:3], done_at(b, 2), 98, z21, 15)["text"])   # 預備
        self.assertIn("加分：轉折 21", L.evaluate(b[:5], done_at(b, 4), 98, z21, 25)["text"])   # 訊號

    def test_stop_skip_done_late(self):
        b = bars_of(BASE + [(97.4, 103, 97, 102)])
        st = L.evaluate(b, done_at(b, 7), 98, ZONES, 40)
        self.assertEqual((st["kind"], st["exit"]), ("stop", 102.5))
        gap = bars_of(BASE[:5] + [(103, 104, 102.8, 103.5)])
        self.assertEqual(L.evaluate(gap, done_at(gap, 5), 98, ZONES, 30)["kind"], "skip")
        full = bars_of(BASE + [(97.4, 97.6, 97, 97.2)] * 47)    # 到 13:20 那根（第 53 根）收完
        st = L.evaluate(full, done_at(full, 52), 98, ZONES, 999)
        self.assertEqual((st["kind"], st["exit"]), ("done", 97.2))
        flat = bars_of([(98, 98.5, 97.5, 98)] * 30)
        self.assertEqual(L.evaluate(flat, done_at(flat, 29), 98, ZONES, 150)["kind"], "late")
        self.assertEqual(L.evaluate(flat[:3], done_at(flat, 2), 98, ZONES, 15)["kind"], "wait")


class TestMaPlace(unittest.TestCase):
    def test_same_as_study(self):
        import review_batch3 as T3
        self.assertEqual(L.MA_CUT, T3.CUT)
        for last in (94, 97, 98.6, 99.5, 100, 100.4, 101, 104):
            closes, pre = [100, 101, last], [98 + i * .05 for i in range(45)]
            k = [[100, 103, 98 - i * .1, 100 + i * .1, 1] for i in range(20)]
            v = {"d": [[i, 1, 1, 1, c, 1] for i, c in enumerate(closes)], "i": 2, "k": k, "pre": pre}
            rng = sum((x[1] - x[2]) / x[3] for x in k) / 20
            p = L.ma_place({"pre": pre, "rng": rng}, closes, .05)
            self.assertAlmostEqual(p["d"], T3.dist(v), 3)
            self.assertEqual(p["k"], T3.place(v))

    def test_labels(self):
        ma = {"pre": [100.0] * 45, "rng": .05}
        low, near, up = (L.ma_place(ma, [c], .05) for c in (97, 100, 103))
        self.assertEqual([(x["k"], x["adv"]) for x in (low, near, up)], [(0, "建議不做"), (1, ""), (2, "")])
        self.assertIn("-0.21%", low["note"])
        self.assertIn("漲停的例外", L.ma_place(ma, [97], .1)["note"])
        for c, chg in ((97, .05), (97, .1), (100, .05), (103, .05)):              # 做在昨收下方的區間：不加建議，只標平均
            p = L.ma_place(ma, [c], chg, True)
            self.assertEqual((p["adv"], p["k"]), ("", L.ma_place(ma, [c], chg)["k"]))
            self.assertIn("下方區間", p["label"])
        self.assertIn("+0.26%", L.ma_place(ma, [97], .1, True)["note"])
        self.assertIn("16 筆", p["note"])
        self.assertEqual(L.ma_place(ma, [97], .01)["adv"], "")                    # 昨天漲不到 3%：沒驗過，不給建議
        self.assertIsNone(L.ma_place(None, [97], .05))
        self.assertIsNone(L.ma_place({"pre": [100.0] * 30, "rng": .05}, [97], .05))

    def test_base_only_past(self):
        old = [b._replace(ts=b.ts - 86400) for b in bars_of([(100, 101, 99, 100)] * 60)]    # 前一天：13:25 以後的不要
        d = [M.Bar(int(T0.timestamp()) - 86400 * k, 100, 104, 100, 100, v) for k, v in ((3, 10.0), (2, 0.0), (1, 10.0))]
        ma = L.ma_base(old + bars_of(BASE), d, T0.date())
        self.assertEqual((ma["pre"], round(ma["rng"], 6)), ([100] * 45, .04))
        self.assertEqual(len([b for b in old if M.minute_of(b) < 265]), 53)

    def test_prior_closes_for_chart(self):
        """畫昨天的四均要前天的收盤；收盤那根 Yahoo 沒有，用日 K 收盤補，有給的也不重複算。"""
        def day(k, n):
            return [b._replace(ts=b.ts - 86400 * k, close=100 * k + i) for i, b in enumerate(bars_of([(1, 1, 1, 1)] * n))]
        d = [M.Bar(int(T0.timestamp()) - 86400 * k, 1, 1, 1, 100 * k + 99, 10.0) for k in (3, 2, 1)]
        ydate = (T0 - dt.timedelta(days=1)).date()
        old = L.ma_prior(day(3, 53) + day(2, 53) + day(1, 53) + bars_of(BASE), d, ydate)
        self.assertEqual((len(old), old[-1], old[-2], old[0]), (39, 299, 252, 215))
        self.assertEqual(L.ma_prior(day(3, 53) + day(2, 54), d, ydate), old)       # 有 13:25 那根的日子一樣
        short = L.ma_prior(day(3, 53) + day(2, 10), d, ydate)                       # 鎖住沒成交、K 棒少：再往前一天補
        self.assertEqual((len(short), short[-1], short[-11], short[-12], short[-13]), (39, 299, 200, 399, 352))

    def test_signal_unchanged(self):
        b, ma = bars_of(BASE), {"pre": [104.0] * 45, "rng": .05}
        for n, w in ((3, 15), (5, 25), (7, 35)):
            p, q = L.evaluate(b[:n], done_at(b, n - 1), 98, ZONES, w), L.evaluate(b[:n], done_at(b, n - 1), 98, ZONES, w, ma, .05)
            self.assertEqual({k: v for k, v in p.items() if k != "pos"}, {k: v for k, v in q.items() if k != "pos"})
            self.assertEqual(q["pos"] is None, n == 3)                           # 還在預備就沒有標
        self.assertEqual((q["pos"]["k"], L.pos_text(q)), (0, "〔40 均下面一段，建議不做〕"))
        z = L.evaluate(b[:7], done_at(b, 6), ZONES[0][1] + 1, ZONES, 35, ma, .05)  # 昨收在區間上面：做在下方區間
        self.assertEqual(L.pos_text(z), "〔40 均下面一段・下方區間〕")
        o = L.evaluate(b[:7], done_at(b, 6), 91.5, ZONES, 35, ma, .05)            # 停損超過漲停：加註，其他都不變
        self.assertGreater(o["stop"], 91.5 * 1.1)
        self.assertEqual((o["pos"]["adv"], o["pos"]["note"]), (L.OVER_ADV, L.OVER_NOTE))
        self.assertEqual((o["kind"], o["stop"]), (q["kind"], q["stop"]))
        self.assertAlmostEqual(q["pos"]["d"], (99.6 / ((104 * 35 + 98.5 + 100.5 + 99.5 + 100.2 + 99.6) / 40) - 1) / .05, 3)   # 訊號之後的不算


class TestHelpers(unittest.TestCase):
    def test_closed_and_session(self):
        b = bars_of(BASE[:3])
        self.assertEqual(len(L.closed_bars(b, b[2].ts + 120)), 2)   # 最後一根還沒收完
        sat = dt.datetime(2026, 12, 19, 10, 0, tzinfo=M.TZ)
        self.assertEqual(L.session_day(sat, dt.date(2026, 12, 18)), dt.date(2026, 12, 18))
        mon = dt.datetime(2026, 12, 21, 8, 30, tzinfo=M.TZ)
        self.assertEqual(L.session_day(mon, None), dt.date(2026, 12, 21))
        early = dt.datetime(2026, 12, 21, 7, 0, tzinfo=M.TZ)
        self.assertEqual(L.session_day(early, None), dt.date(2026, 12, 18))

    def test_view_day_next_list(self):
        """收盤後名單已經是明天的，就直接看明天（使用者 12/29 問「看盤頁怎麼沒同步更新」）。"""
        T = lambda d, h, m=0: dt.datetime(2026, 12, d, h, m, tzinfo=M.TZ)
        d29, d30 = dt.date(2026, 12, 29), dt.date(2026, 12, 30)
        self.assertEqual(L.view_day(T(29, 18), None, d30), d30)            # 晚上拉到新名單
        self.assertEqual(L.view_day(T(29, 13, 40), None, d30), d30)        # 收盤後
        self.assertEqual(L.view_day(T(29, 11), None, d30), d29)            # 盤中不切
        self.assertEqual(L.view_day(T(29, 18), None, d29), d29)            # 名單還是今天的（沒拉）：照舊
        self.assertEqual(L.view_day(T(30, 7), d29, d30), d30)              # 隔天 08:00 前
        self.assertEqual(L.view_day(T(30, 9), None, d30), d30)
        self.assertEqual(L.view_day(T(26, 12), dt.date(2026, 12, 24), dt.date(2026, 12, 28)), dt.date(2026, 12, 28))   # 週末看週一
        self.assertEqual(L.view_day(T(29, 18), None, None), d29)
        self.assertEqual(L.clock_min(T(29, 18), d30), -1)                  # 看明天＝還沒開盤，不是「11:00 以後」
        self.assertEqual(L.clock_min(T(29, 10, 30), d29), 90)
        self.assertEqual(L.clock_min(T(30, 7), d29), 999)

    def test_git_pull_outside_repo(self):
        with tempfile.TemporaryDirectory() as td:
            ok, why = L.git_pull(td)
            self.assertFalse(ok)
            self.assertIn("git", why)

    def test_list_next(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "d.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"meta": {"next": "2026-12-30"}, "watch": []}, f)
            self.assertEqual(L.list_next(p), dt.date(2026, 12, 30))
            self.assertIsNone(L.list_next(os.path.join(td, "none.json")))

    def test_load_list_and_token(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "d.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"meta": {"next": "2026-12-21"}, "watch": [{"ysym": "3147.TWO", "name": "大綜", "lim": True, "hc": True},
                                                                   {"ysym": "2395.TW", "pin": True, "miss": ["量不到 5 千張"]}]}, f)
            rows, meta = L.load_list(p)
            self.assertEqual([r["code"] for r in rows], ["3147.TWO", "2395.TW"])
            self.assertTrue(rows[0]["lim"] and rows[1]["pin"])
            self.assertEqual([r["hc"] for r in rows], [True, False])     # 收最高（舊名單沒有這欄就是 False）
            self.assertEqual(meta["next"], "2026-12-21")
            self.assertEqual(L.load_list(os.path.join(td, "none.json")), ([], {}))
            tf = os.path.join(td, "sub", "tok.txt")
            t = L.get_token(tf)
            self.assertGreaterEqual(len(t), 10)
            self.assertEqual(L.get_token(tf), t)                    # 第二次讀同一個


class TestBatch(unittest.TestCase):
    def test_bucket_and_batch(self):
        t9 = int(T0.timestamp())
        # 奇摩的 1 分 K：時間標「那一分鐘結束」；09:00 那筆是空的；量是張
        ch = {"meta": {"symbol": "2330.TW", "regularMarketTime": t9 + 400},
              "timestamp": [t9, t9 + 60, t9 + 120, t9 + 300, t9 + 360],
              "indicators": {"quote": [{"open": [None, 10, 11, 12, 13], "high": [None, 11, 12, 12.5, 14],
                                        "low": [None, 9.5, 10.5, 11.5, 12.5], "close": [None, 11, 11.5, 12, 13.5],
                                        "volume": [None, 1, 2, 3, 4]}]}}
        bars, t_data = M._bucket_5m(ch, t9 + 1000)
        self.assertEqual(t_data, t9 + 400)                         # min(現在, 最新成交)
        self.assertEqual([b.ts for b in bars], [t9, t9 + 300])      # 09:01～09:05 → 09:00 那根；09:06 → 09:05 那根
        self.assertEqual(bars[0][1:], (10.0, 12.5, 9.5, 12.0, 6000.0))
        calls = []

        def fake_get(url, tries=3):
            calls.append(url)
            return json.dumps({"data": [{"symbol": "2330.TW", "chart": ch},
                                        {"symbol": "9999.TW", "chart": dict(ch, meta={"symbol": "9999.TW"})}]}).encode()
        old = M._get
        M._get = fake_get
        try:
            got = M.tw_live_batch(["2330.TW", "2303.TW"], t9 + 1000)
        finally:
            M._get = old
        self.assertEqual(list(got), ["2330.TW"])                    # 沒要的代號不收
        self.assertEqual(len(calls), 1)                             # 一次請求抓全部
        self.assertIn("ApacLibraCharts", calls[0])
        self.assertIn("%5B%222330.TW%22%2C%222303.TW%22%5D", calls[0])


class TestBoardState(unittest.TestCase):
    def test_far_in_state_not_in_signal_zones(self):
        b = L.Board([], False, 5)
        b.order = ["8234.TWO"]
        b.items = {"8234.TWO": {"code": "8234", "sym": "8234.TWO", "name": "", "pc": 78.4, "chg_prev": 0.1,
                                "lim": True, "hc": True, "pin": True, "manual": False, "miss": [], "yday": [], "bars": [],
                                "src": None, "status": {"kind": "wait", "text": "", "lines": [], "marks": []},
                                "zones": [(75.65, 76.98, 13, "長期")], "far": [(79.65, 80.98, 30)], "t_data": None}}
        st = b.state()["syms"][0]
        self.assertEqual(st["zones"], [[75.6, 77.0, 13, "長期"]])
        self.assertEqual(st["far"], [[79.6, 81.0, 30]])
        self.assertTrue(st["lim"] and st["hc"])
        self.assertEqual(st["ypre"], [])                            # 畫昨天四均用的前天收盤；沒有也不能壞
        b.items["8234.TWO"]["ypre"] = [80.0, 81.0]
        self.assertEqual(b.state()["syms"][0]["ypre"], [80.0, 81.0])


class TestParBan(unittest.TestCase):
    """平盤下禁空：進場價在昨收以下的訊號過濾掉，平盤上的一切照舊。"""

    def test_signal_filtered_only_below_par(self):
        b = bars_of(BASE)                                              # 訊號那根收 99.6、下一根開 99.6
        for k in (5, 7):                                               # 訊號剛成立／已經開了下一根
            for pc in (98, 99.6):                                      # 平盤以上、剛好平盤：和沒有禁空完全一樣
                self.assertEqual(L.evaluate(b[:k], done_at(b, k - 1), pc, ZONES, 35, ban=True)["entry"], L.evaluate(b[:k], done_at(b, k - 1), pc, ZONES, 35)["entry"])
                self.assertIn(L.evaluate(b[:k], done_at(b, k - 1), pc, ZONES, 35, ban=True)["kind"], ("signal", "hold"))
            st = L.evaluate(b[:k], done_at(b, k - 1), 99.7, ZONES, 35, ban=True)
            self.assertEqual((st["kind"], st["marks"], st["lines"], st["entry"], st["pnl"]), ("ban", [], [], None, None))
            self.assertIn("平盤", st["text"])
            self.assertIn(L.evaluate(b[:k], done_at(b, k - 1), 99.7, ZONES, 35)["kind"], ("signal", "hold"))   # 沒禁空：照出
        up = bars_of(BASE[:5] + [(99.8, 99.9, 98, 98.2)])              # 訊號收 99.6 在平盤下，但下一根開 99.8 回到平盤上：空得到
        self.assertEqual(L.evaluate(up, done_at(up, 5), 99.7, ZONES, 35, ban=True)["entry"], 99.8)
        dn = bars_of(BASE[:5] + [(99.5, 99.7, 98, 98.2)])              # 訊號收 99.6 在平盤上，下一根開 99.5 掉到平盤下：空不到
        self.assertEqual(L.evaluate(dn, done_at(dn, 5), 99.6, ZONES, 35, ban=True)["kind"], "ban")

    def test_pend_below_par_dropped(self):
        b = bars_of(BASE[:3])
        self.assertEqual(L.evaluate(b, done_at(b, 2), 99.9, ZONES, 15, ban=True)["kind"], "pend")
        st = L.evaluate(b, done_at(b, 2), 100.0, ZONES, 15, ban=True)   # 下緣就在平盤：要收在下緣以下才成立，一定空不到
        self.assertEqual((st["kind"], st["marks"]), ("wait", []))
        self.assertIn("平盤以上沒有區間", st["text"])

    def test_room_above_par(self):
        self.assertTrue(M.par_room(73.4, 73.3))
        self.assertFalse(M.par_room(73.3, 73.3))                       # 下緣剛好等於昨收：收在下緣以下就掉到平盤下（12/29 的 8050）
        self.assertFalse(M.par_room(72.0, 73.3))

    def test_my_lines(self):
        b = bars_of(BASE)
        sig = {"kind": "hold", "marks": [{"ts": b[4].ts, "label": "訊號"}], "lines": [1], "text": ""}
        self.assertEqual(L.par_lines(sig, b, 99.7)["kind"], "ban")
        self.assertIs(L.par_lines(sig, b, 99.6), sig)
        pend = {"kind": "pend", "marks": [{"ts": b[2].ts, "label": "預備"}], "lines": [1], "text": "", "x": 100}
        self.assertIs(L.par_lines(pend, b, 99.5), pend)
        self.assertEqual(L.par_lines(pend, b, 100)["kind"], "wait")

    def test_official_list(self):
        rows = [[str(1101 + i), "", "", " ", "*"] for i in range(200)] + [["0050", "", "", " ", " "]]
        full = M.parse_par_ban({"data": rows})
        self.assertTrue(full["all"])
        self.assertTrue(M.par_banned(full, "8050.TWO") and M.par_banned(full, "1101.TW"))
        self.assertFalse(M.par_banned(full, "0050.TW"))
        few = M.parse_par_ban({"data": [r[:4] + [" "] for r in rows[1:]] + rows[:1]})   # 平常只有前一天跌停的那幾檔
        self.assertFalse(few["all"] or M.par_banned(few, "8050.TWO") or M.par_banned(few, "1102.TW"))
        self.assertTrue(M.par_banned(few, "1101.TW"))
        self.assertIsNone(M.parse_par_ban({"stat": "很抱歉，沒有符合條件的資料!"}))
        self.assertTrue(M.par_banned(None, "2330.TW"))                 # 查不到：先當作禁空中

    def test_state_tells_the_page(self):
        b = L.Board([], False, 5)
        self.assertEqual(b.state()["ban"], "unknown")
        b.ban = {"all": True, "codes": set()}
        self.assertEqual(b.state()["ban"], "all")
        b.ban = {"all": False, "codes": {"1101"}}
        self.assertEqual(b.state()["ban"], "")

    def test_no_room_hidden(self):
        up, cross, dn = (102.0, 103.0, 9, "20天"), (99.0, 101.0, 9, "20天"), (95.0, 96.0, 9, "20天")
        self.assertFalse(L.no_room([dn, up], 100.0, True))
        self.assertTrue(L.no_room([dn, cross], 100.0, True) and L.no_room([], 100.0, True))
        self.assertFalse(L.no_room([dn], 100.0, False))                # 沒有禁空：不藏
        b = L.Board([], False, 5)
        it = {"code": "1", "sym": "1.TW", "name": "", "pc": 100.0, "chg_prev": 0.1, "lim": False, "hc": False, "pin": False, "manual": False,
              "miss": [], "yday": [], "bars": [], "src": None, "status": {"kind": "wait", "text": "", "lines": [], "marks": []},
              "zones": [dn], "far": [(105.0, 106.0, 9)], "t_data": None}
        b.order, b.items = ["1.TW"], {"1.TW": it}
        self.assertTrue(b.state()["syms"][0]["noz"])                   # 還沒查到名單先當作禁空中；遠期區不出訊號，不算有區間
        it["manual"] = True
        self.assertFalse(b.state()["syms"][0]["noz"])                  # 自己加的不藏
        it["manual"], b.ban = False, {"all": False, "codes": set()}
        self.assertFalse(b.state()["syms"][0]["noz"])                  # 解除後自動恢復


class TestHistory(unittest.TestCase):
    def test_only_before_session(self):
        day = T0.date()
        old = [b._replace(ts=b.ts - 86400) for b in bars_of(BASE)]
        d1 = [M.Bar(int((T0 - dt.timedelta(days=k)).timestamp()), 100, 101, 99, 100, v) for k, v in ((3, 0.0), (2, 5000.0), (0, 9000.0))]
        h = L.history(old + bars_of(BASE), d1, day)
        self.assertEqual([len(h["m15"]), len(h["d1"])], [3, 1])       # 7 根 5 分 → 3 根 15 分；當天和沒量的日 K 都不放
        self.assertEqual(h["m15"][0], [old[0].ts, 98, 101, 97.5, 99.5, 3])


class FakeBoard:
    def __init__(self):
        self.added = []

    big = False

    def hist(self, sym):
        return {"session": "2026-12-18", "m15": [], "d1": []} if sym == "2330.TW" else None

    def state(self):
        return {"syms": [{"code": "2330"}] * 300 if self.big else [], "events": []}

    def add(self, code):
        self.added.append(code)


class TestServer(unittest.TestCase):
    def test_token_routes(self):
        board = FakeBoard()
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
            f.write("<!DOCTYPE html><title>x</title>")
        srv = ThreadingHTTPServer(("127.0.0.1", 0), L.make_handler(board, "secret123", f.name))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        def get(path):
            try:
                with urllib.request.urlopen(base + path, timeout=5) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, b""
        try:
            self.assertEqual(get("/wrong/api/state")[0], 404)
            self.assertEqual(get("/")[0], 404)
            st, body = get("/secret123/")
            self.assertEqual(st, 200)
            self.assertIn(b"<title>", body)
            st, body = get("/secret123/api/state")
            self.assertEqual(json.loads(body), {"syms": [], "events": []})
            req = urllib.request.Request(base + "/secret123/api/state")
            with urllib.request.urlopen(req, timeout=5) as r:
                etag = r.headers["ETag"]
            req = urllib.request.Request(base + "/secret123/api/state", headers={"If-None-Match": etag})
            with self.assertRaises(urllib.error.HTTPError) as cm:      # 資料沒變：304，不重傳
                urllib.request.urlopen(req, timeout=5)
            self.assertEqual(cm.exception.code, 304)
            board.big = True                                           # 資料變大：gzip
            req = urllib.request.Request(base + "/secret123/api/state", headers={"Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=5) as r:
                self.assertEqual(r.headers["Content-Encoding"], "gzip")
                self.assertEqual(len(json.loads(gzip.decompress(r.read()))["syms"]), 300)
            self.assertEqual(json.loads(get("/secret123/api/hist?sym=2330.TW")[1])["session"], "2026-12-18")
            self.assertEqual(get("/secret123/api/hist?sym=9999.TW")[0], 400)
            self.assertEqual(get("/secret123/api/add?code=2330")[0], 200)
            self.assertEqual(get("/secret123/api/add?code=%3Cx%3E")[0], 400)
            self.assertEqual(board.added, ["2330"])
        finally:
            srv.shutdown()
            srv.server_close()
            os.unlink(f.name)


if __name__ == "__main__":
    unittest.main()


class TestShadowTags(unittest.TestCase):
    def test_tags(self):
        bar = lambda o, h, l, c: M.Bar(0, o, h, l, c, 1.0)
        self.assertEqual(M.shadow_tags(bar(100, 105, 99, 105), 0.05), (True, False))     # 收最高
        self.assertEqual(M.shadow_tags(bar(100, 106, 99, 105), 0.05), (False, False))    # 有上影線
        self.assertEqual(M.shadow_tags(bar(100, 110, 99, 110), 0.10), (False, False))    # 漲停鎖住
        self.assertEqual(M.shadow_tags(bar(100, 110, 99, 109), 0.095), (False, True))    # 漲停沒鎖
        self.assertEqual(M.shadow_tags(bar(100, 102, 99, 102), 0.02), (False, False))    # 沒漲 3%


class TestGroups(unittest.TestCase):
    def test_parse_groups(self):
        html = ('"sectorName":"櫃電子商務","x":1,"stockList":[{"categoryName":"雲端產業","categoryRankDay":"+1%","categoryLabel":"概念股"},'
                '{"categoryName":"中信","categoryLabel":"集團股"}]')
        self.assertEqual(L.parse_groups(html), {"ind": "電子商務", "con": ["雲端產業"]})

    def test_themes_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "themes.txt")
            L.save_theme("6690", "資安", p)
            L.save_theme("6214.TW", "資安", p)
            L.save_theme("3017", "散熱", p)
            self.assertEqual(L.load_themes(p), {"6690": "資安", "6214": "資安", "3017": "散熱"})
            L.save_theme("6690", "散熱", p)          # 換族群
            L.save_theme("6214", "", p)              # 拿掉
            self.assertEqual(L.load_themes(p), {"6690": "散熱", "3017": "散熱"})
            self.assertTrue(open(p, encoding="utf-8").read().startswith("#"))
