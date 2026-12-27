import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import daily_draw as D  # noqa: E402
import line_signal as K  # noqa: E402
import live_server as L  # noqa: E402
import zone_tool_mobile as M  # noqa: E402

T0 = 1767229200                                                                  # 2026-01-01 09:00 台北


def bars(*v):
    return [M.Bar(T0 + 300 * i, *map(float, x), 1.0) for i, x in enumerate(v)]


# 線 100、105、110…：碰 105（高 106）→ 收回 → 二攻 105.5 沒過 → 收回 → 下一根 104 空
SIG = [(103, 106, 103, 104), (104, 104.5, 103, 104), (104, 105.5, 103.5, 104)]


def ev(v, now=30, n=None):
    b = bars(*v)
    return K.evaluate(b, b[:n], 103, 100, 5, now, L.net_short)


class TestLineSignal(unittest.TestCase):
    def test_states(self):
        self.assertEqual(ev([(103, 104, 102, 103)])["kind"], "wait")
        self.assertIn("互動", ev([(103, 106, 103, 105.5)])["text"])
        self.assertEqual(ev(SIG[:1])["kind"], "pend")
        s = ev(SIG)
        self.assertEqual((s["kind"], s["stop"]), ("signal", 107.5))              # 106＋3 檔（0.5）
        s = ev(SIG + [(104, 104.5, 102, 103)])
        self.assertEqual((s["kind"], s["entry"]), ("hold", 104))
        self.assertEqual(ev(SIG + [(108, 108, 107, 107)])["kind"], "skip")
        self.assertEqual(ev([(103, 104, 102, 103)], 130)["kind"], "late")

    def test_batches(self):
        s = ev(SIG + [(104, 104, 99.8, 100.5)])
        self.assertEqual(s["kind"], "hold")
        self.assertAlmostEqual(s["pnl"], L.net_short(104, (100 + 100.5) / 2))    # 第一批在 100
        s = ev(SIG + [(104, 104, 99.8, 100.5), (100.5, 101, 94, 95)])
        self.assertEqual((s["kind"], s["exit"]), ("done", 97.5))
        s = ev(SIG + [(104, 104, 99.8, 100.5), (100.5, 108, 100, 107)])
        self.assertEqual((s["kind"], s["exit"]), ("stop", (100 + 107.5) / 2))

    def test_time_exit_only_after_close(self):
        v = SIG + [(104, 104, 103, 103)] * 50                                    # 第 52 根＝13:20
        self.assertEqual(ev(v, 262, 52)["kind"], "hold")
        self.assertEqual((ev(v, 270)["kind"], ev(v, 270)["exit"]), ("done", 103))

    def test_file(self):
        new, bad = K.parse("# x\n6690 288 318 5 2026-12-23\n6690 280 318 5 2026-12-22\n壞的\n2330 9 8 1 2026-12-23\n")
        self.assertEqual(new, {"6690": {"a": 288, "b": 318, "k": 5, "day": "2026-12-23"}})
        self.assertEqual(len(bad), 2)
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "l.txt")
            self.assertEqual(K.save(p, new), 1)
            old = {"6690": {"a": 1, "b": 2, "k": 1, "day": "2026-12-01"}, "3023": {"a": 300, "b": 320.5, "k": 2, "day": "2026-12-22"}}
            self.assertEqual(K.save(p, old), 2)                                  # 舊的不會蓋掉新的
            self.assertEqual(K.load(p)["6690"]["a"], 288)
            self.assertEqual(K.load(p)["3023"]["b"], 320.5)

    def test_server_post_and_codes(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.object(L, "LINE_FILE", os.path.join(td, "l.txt")):
            b = L.Board([], True, 5)
            b.items["6690.TWO"] = {"code": "6690"}
            srv = ThreadingHTTPServer(("127.0.0.1", 0), L.make_handler(b, "tok"))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            u = f"http://127.0.0.1:{srv.server_port}/"
            try:
                r = urllib.request.urlopen(urllib.request.Request(u + "tok/api/lines", "6690 288 318 5 2026-12-23\n3023 300 320 2 2026-12-20".encode(), method="POST"))
                self.assertIn("收到 2 檔（在今天看盤上的 1 檔）", r.read().decode())
                b.items.clear()
                for path, body in (("bad/api/lines", b"6690 288 318 5 2026-12-23"), ("tok/api/lines", b"zz")):
                    with self.assertRaises(urllib.error.HTTPError):
                        urllib.request.urlopen(urllib.request.Request(u + path, body, method="POST"))
                b.load_lines()
                self.assertEqual(set(b.lines), {"6690", "3023"})
                json.loads(urllib.request.urlopen(u + "tok/api/state").read())
            finally:
                srv.shutdown()
                srv.server_close()

    def test_lined_not_auto_added(self):
        """有畫線但不在名單上的不自動加；名單上的照樣帶線；手動加的留著（使用者 12/28）。"""
        rows = [{"code": "6588.TWO", "name": "", "lim": True, "hc": False, "pin": False, "miss": []}]
        with tempfile.TemporaryDirectory() as td, mock.patch.object(L, "LINE_FILE", os.path.join(td, "l.txt")), \
                mock.patch.object(L, "load_list", lambda: (rows, {})), mock.patch.object(L.time, "sleep", lambda s: None), \
                mock.patch.object(L.Board, "prepare", lambda self, c, info=None: {"code": c.split(".")[0], "sym": c, "name": "", "manual": info is None}):
            K.save(L.LINE_FILE, {c: {"a": 70, "b": 122, "k": 8, "day": "2026-12-23"} for c in ("6588", "3023", "2330")})
            b = L.Board(["2330.TW"], True, 5)
            b.rebuild()
            self.assertEqual(b.order, ["6588.TWO", "2330.TW"])
            self.assertIn("6588", b.lines)
            self.assertIn("3023", b.lines)

    def test_extras(self):
        days = [(1, {"2395.TW": [5, 100.0]}), (2, {"2395.TW": [10, 110.0], "1111.TW": [90, 5.0]})]
        v = D.extras(days, {"2395.TW": 100, "1111.TW": 100}, ["2395", "9999"])
        self.assertEqual([s for s, _ in v], ["2395.TW"])
        self.assertAlmostEqual(v[0][1]["chg"], .1)
        self.assertEqual((v[0][1]["rank"], v[0][1]["own"]), (2, True))


if __name__ == "__main__":
    unittest.main()
