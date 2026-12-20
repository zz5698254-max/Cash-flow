import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from test_intraday import day_of  # noqa: E402
import sj_backtest as B  # noqa: E402
import sj_fetch as S  # noqa: E402


class TestSjBacktest(unittest.TestCase):
    def test_compare_same(self):
        bars = day_of([(100, 101, 99, 100.5)] * 10, every=5)
        rows = [(b.ts, b.open, b.high, b.low, b.close, b.volume) for b in bars]
        with tempfile.TemporaryDirectory() as td:
            a, y = os.path.join(td, "sj"), os.path.join(td, "y")
            os.makedirs(a)
            os.makedirs(y)
            for p in (os.path.join(a, "1234.TW_5m_sj.json"), os.path.join(y, "1234.TW_5m_60d.json")):
                with open(p, "w") as f:
                    json.dump(S.yahoo_json("1234.TW", rows), f)
            self.assertIn("完全一樣 100.0%", B.compare(a, y))



class TestGrid(unittest.TestCase):
    def test_grid_contiguous_anchor_walls(self):
        zs = [(40.0, 40.7, 9, "20天"), (42.0, 42.7, 5, "20天")]
        cells = B.grid_cells(zs, 40.0)
        for a, b in zip(cells, cells[1:]):
            self.assertEqual(a[1], b[0])                      # 首尾相接、沒有間隙
        self.assertLessEqual(cells[0][0], 36.0)
        self.assertGreaterEqual(cells[-1][1], 44.0)
        kind = {(c[0], c[1]): c[3] for c in cells}
        self.assertEqual(kind[(40.0, 40.7)], "牆")            # 錨＝轉折最多的那個區的下緣
        self.assertEqual(kind[(40.7, 41.35)], "真空")
        self.assertEqual(kind[(42.05, 42.7)], "牆")           # 和 42.0～42.7 重疊 ≥ 半格
        self.assertEqual(B.grid_cells([], 40.0), [])

    def test_cell_stats_block(self):
        import intraday as I
        px = [(10.5, 10.6, 10.4, 10.5), (10.5, 10.9, 10.5, 10.8), (10.8, 11.3, 10.8, 10.9)]
        px += [(10.9, 10.95, 10.6, 10.7)] * 9
        c = I.DayCtx(day=None, bars=day_of(px), prev_close=10.4)
        cells = [(10.0, 11.0, 0, "真空"), (11.0, 12.0, 5, "牆"), (12.0, 13.0, 0, "真空")]
        st = B.cell_stats(c, cells)
        self.assertEqual(len(st), 1)                         # 開盤所在格、沒碰到的格不算
        self.assertEqual((st[0]["k"], st[0]["kind"], st[0]["hold"]), (1, "牆", 1))


class TestExits(unittest.TestCase):
    def test_exit_times(self):
        import intraday as I
        import zone_playbook as Z
        px = [(100 + i, 100.5 + i, 99.5 + i, 100 + i) for i in range(53)]   # 09:00～13:20，一路往上
        c = I.DayCtx(day=None, bars=day_of(px), prev_close=99)
        e = Z.Entry(i_sig=0, side=-1, stop=1000.0, target=None, setup="t")
        x = B.exit_variants(c, e, 155.0)
        self.assertAlmostEqual(x["1230"], Z.net_ret(101, 142, -1))   # 12:30 那根（第 42 根）開盤
        self.assertAlmostEqual(x["1300"], Z.net_ret(101, 148, -1))
        self.assertAlmostEqual(x["1325"], Z.net_ret(101, 152, -1))   # 13:20 那根收盤
        self.assertAlmostEqual(x["close"], Z.net_ret(101, 155, -1))  # 收盤競價
        e2 = Z.Entry(i_sig=0, side=-1, stop=110.0, target=None, setup="t")
        x2 = B.exit_variants(c, e2, 155.0)
        self.assertEqual(len(set(x2.values())), 1)                    # 先被停損：每種出場都一樣
        b = B.blind_exits(c, 155.0)
        self.assertAlmostEqual(b["1230"], Z.net_ret(101, 142, -1))


class TestBlindStops(unittest.TestCase):
    def test_blind_stops(self):
        import intraday as I
        import zone_playbook as Z
        px = [(100, 100.2, 99.8, 100), (100, 100.5, 99.5, 100), (100, 104, 100, 103)] + [(98, 98.5, 95, 95)] * 8
        c = I.DayCtx(day=None, bars=day_of(px), prev_close=99)
        r = B.blind_stops(c, [(102.0, 103.0, 5, "20天"), (130.0, 132.0, 5, "20天")])
        self.assertAlmostEqual(r["blindZ"][0], Z.net_ret(100, 103.5, -1))   # 上方最近的區 102～103 → 停損 103.5
        self.assertTrue(r["blindZ"][1])
        self.assertAlmostEqual(r["blind3"][0], Z.net_ret(100, 103.0, -1))   # 固定 3%
        r2 = B.blind_stops(c, [])                                           # 上方沒有區：不設停損，抱到最後
        self.assertAlmostEqual(r2["blindZ"][0], Z.net_ret(100, 95, -1))
        self.assertFalse(r2["blindZ"][1])


class TestTakeProfit(unittest.TestCase):
    def test_stand_confirm(self):
        z = (95.0, 96.0)
        rh = day_of([(100, 100.5, 99, 99.5), (99.5, 99.6, 95.5, 96.5), (96.5, 97, 95.8, 96.2)])
        self.assertEqual(B.stand_confirm(rh, 0, z, "RH"), 2)            # 碰進來收回上緣（一站）→ 再碰、沒破前低又收回
        broke = day_of([(100, 100.5, 99, 99.5), (99.5, 99.6, 95.5, 96.5), (96.5, 97, 95.2, 96.2)])
        self.assertIsNone(B.stand_confirm(broke, 0, z, "RH"))           # 二站破了一站的低 → 取消
        rn = day_of([(97.5, 98, 97, 97.2), (97, 97.2, 95.5, 96.4), (96.4, 96.8, 96.3, 96.6), (96.6, 97.5, 96.6, 97.4)])
        self.assertEqual(B.stand_confirm(rn, 0, z, "RN"), 3)            # 回檔沒碰上緣、再收過一站高
        self.assertIsNone(B.stand_confirm(rn, 0, z, "RH"))
        down = day_of([(97.5, 98, 97, 97.2), (97, 97.2, 95.5, 96.4), (96.4, 96.5, 94, 94.5), (94.5, 96.5, 94.5, 96.4)])
        self.assertIsNone(B.stand_confirm(down, 0, z, "RH"))            # 收破下緣＝跌破支撐

    def test_tp_exit(self):
        d = day_of([(100.5, 101, 100, 100.2), (100, 101, 99.7, 99.8), (99.5, 100, 97.9, 98.5), (98.5, 99, 97, 97.5), (97.5, 98, 96, 96.5)])
        self.assertEqual(B.tp_exit(d, 1, 103.0, 98.0), (98.0, "target"))
        self.assertEqual(B.tp_exit(d, 1, 103.0, 98.0, through=0.5), (98.0, "target"))   # 第 3 根才穿過
        self.assertEqual(B.tp_exit(d, 1, 103.0, 99.6), (99.5, "target"))                # 開盤就在下面＝開盤價
        self.assertEqual(B.tp_exit(d, 1, 103.0, None), (96.5, "time"))
        self.assertEqual(B.tp_exit(d, 1, 103.0, None, x_at=3), (98.5, "target"))
        s = day_of([(100.5, 101, 100, 100.2), (100, 103.5, 97, 98)])
        self.assertEqual(B.tp_exit(s, 1, 103.0, 98.0), (103.0, "stop"))                 # 同一根：停損先到

    def test_tp_variants(self):
        import intraday as I
        import zone_playbook as Z
        px = [(100.5, 101, 100, 100.2), (100, 100.5, 99, 99.2), (99.2, 99.5, 97.6, 97.8), (97.8, 98, 96.5, 96.8),
              (96.8, 97, 94.5, 95.2), (95.2, 95.5, 94.8, 95.3), (95.4, 95.6, 95, 95.5)] + [(95.5, 95.8, 93, 93.5)] * 3
        c = I.DayCtx(day=None, bars=day_of(px), prev_close=99)
        e = Z.Entry(i_sig=0, side=-1, stop=103.0, target=None, setup="t")
        zs = [(101.0, 102.0, 5, "20天"), (97.0, 98.0, 5, "20天"), (94.0, 95.0, 5, "長期")]
        x = B.tp_variants(c, e, zs)
        for k, ex in (("t1325", 93.5), ("s1hi", 98.0), ("s1mid", 97.5), ("s1lo", 97.0), ("s2hi", 95.0), ("stand", 95.4),
                      ("s2stand", 95.4), ("s2mid", 94.5), ("s2lo", 94.0)):
            self.assertAlmostEqual(x[k][0], Z.net_ret(100, ex, -1), msg=k)
        self.assertEqual(x["t1325"][1], "time")
        self.assertEqual(x["s1hi"][1], "target")
        self.assertEqual(x["_"][:2], (True, True))
        self.assertAlmostEqual(x["_"][2], 0.02)
        self.assertAlmostEqual(x["_"][5], 0.06)
        self.assertEqual({k for k, _ in B.TP}, {k for k in x if k != "_"})
        y = B.tp_variants(c, e, [(101.0, 102.0, 5, "20天")])              # 下面沒有支撐區：全部照 13:20 出場
        self.assertEqual(len({v[0] for k, v in y.items() if k != "_"}), 1)


class TestZoneVariants(unittest.TestCase):
    ROOT = os.path.join(os.path.dirname(__file__), "..", "..")

    def test_collapse_flat(self):
        import intraday as I
        d = day_of([(99, 99.5, 98.5, 99), (99, 100, 98.8, 100), (100, 101, 99.5, 100.5), (100.5, 110, 100.5, 110), (110, 110, 110, 110), (110, 110, 110, 110),
                    (110, 110, 110, 110), (109, 109.5, 107, 108), (108, 108.5, 106, 106.5), (106.5, 107, 105, 105.5)])
        c = B.collapse_flat(d)
        self.assertEqual(len(c), 7)                                        # 三根一字（鎖 110）都併進第一根碰到 110 的
        self.assertEqual(sum(p == 110 for _, p, _ in I.series_pivots(d, 2)), 4)
        self.assertEqual(sum(p == 110 for _, p, _ in I.series_pivots(c, 2)), 1)
        self.assertEqual(B.collapse_flat(d[:4]), d[:4])                    # 沒有一字就不動

    def test_same_as_current_when_off(self):
        import glob
        import intraday as I
        import zone_tool as ZT
        from market_data import load
        files = sorted(glob.glob(os.path.join(self.ROOT, "data/raw/2026-12-17/long/*_60m_2y.json")))
        files = [f for f in files if "8234" in f] + [f for f in files if "8234" not in f][:4]
        if not files:
            self.skipTest("沒有存檔資料")
        for f in files:
            b60 = load(f)
            close = b60[-1].close
            self.assertEqual(B.long_zones_v(b60, close), ZT.long_zones(b60, close), f)
            self.assertEqual(B.long_zones_v(b60, close, ZT.FAR_DAYS), ZT.long_zones(b60, close, ZT.FAR_DAYS), f)
        b60 = load(files[0])
        if "8234" in files[0]:                                             # 8234 12/17、12/18 鎖漲停：只算一次之後轉折變少
            lim = [b for b in b60 if b.time(8).date().isoformat() >= "2026-12-17"]
            self.assertLess(len(I.series_pivots(B.collapse_flat(lim), 2)), len(I.series_pivots(lim, 2)))
        d = os.path.join(self.ROOT, "data/raw/2026-12-17/xsec")
        syms = sorted(x[:-len("_5m_60d.json")] for x in os.listdir(d) if x.endswith("_5m_60d.json"))[:4]
        n = 0
        for s in syms:
            cs = I.build_ctxs(load(os.path.join(d, f"{s}_5m_60d.json")), load(os.path.join(d, f"{s}_1d_1y.json")))
            want = {k: v["密集"] for k, v in I.daily_zones(cs).items()}
            self.assertEqual(B.daily_zones_v(cs), want, s)
            days60 = [I.resample_day(x, 60) for x in ZT.by_day([b for c in cs for b in c.bars])]
            for c in cs:
                if c.day not in want:
                    continue
                j = sum(1 for x in days60 if x[0].time(8).date() < c.day)
                zs = ZT.merge_zones(want[c.day], ZT.long_zones([b for x in days60[max(0, j - ZT.LONG_DAYS):j] for b in x],
                                                               c.prev_close))
                sets = B.zone_sets(zs, want[c.day], days60, j, c.prev_close)
                self.assertEqual(sets["cur"], zs)
                self.assertEqual(sets["y2"], zs)                           # 不到 250 天：兩年跟 250 天一樣
                self.assertEqual(sets["far"], zs)
                zv = B.zone_variants(c, sets)
                self.assertFalse(any(zv["_"][k] for k in ("cur", "y2", "far")))
                self.assertEqual(zv["cur"], B.day_result(c, zs, False).get("second"))
                n += zv["cur"] is not None
        self.assertGreater(n, 0)


class TestFixDaily(unittest.TestCase):
    def test_fix_adjusted_daily(self):
        from market_data import Bar
        import datetime as dt
        t0 = int(dt.datetime(2025, 3, 3, 1, 0, tzinfo=dt.timezone.utc).timestamp())
        day = 86400
        # Yahoo：三天都還原過（×0.9）
        y = [Bar(t0, 90, 91, 89, 90, 9000), Bar(t0 + day, 90, 91, 89, 90, 9000), Bar(t0 + 2 * day, 90, 91, 89, 90, 9000)]
        raw = {dt.date(2025, 3, 4): (Bar(t0 + day, 100, 101, 99, 100, 1000), True),
               dt.date(2025, 3, 5): (Bar(t0 + 2 * day, 100, 101, 99, 99.5, 1000), False)}
        out, dev = B.fix_daily(y, raw)
        self.assertAlmostEqual(out[0].close, 100.0)          # 永豐沒有的那天：乘上第一天的比例
        self.assertAlmostEqual(out[0].volume, 8100.0)
        self.assertEqual(out[1].close, 100)                  # 永豐有收盤撮合的那天：直接用原始價
        self.assertAlmostEqual(out[2].close, 100.0)          # 沒有收盤撮合：收盤用 Yahoo×比例（不是 13:25 前最後一筆 99.5）
        self.assertAlmostEqual(dev, 100 / 90 - 1)
        self.assertEqual(B.fix_daily(y, {})[0], y)

    def test_raw_daily_close_is_last_bucket(self):
        px = [(100, 101, 99, 100)] * 53 + [(100, 100, 100, 102)]            # 最後一根＝13:25（收盤撮合）
        raw = B.raw_daily(day_of(px))
        r, auc = list(raw.values())[0]
        self.assertEqual((r.close, r.high, r.volume, auc), (102, 101, 54 * 100.0 * 1000, True))

if __name__ == "__main__":
    unittest.main()
