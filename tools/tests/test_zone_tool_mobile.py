import glob
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import zone_tool as Z  # noqa: E402
import zone_tool_mobile as M  # noqa: E402
from market_data import load  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..", "..")


class TestMobileMatchesDesktop(unittest.TestCase):
    def test_same_zones_on_saved_data(self):
        files = sorted(glob.glob(os.path.join(ROOT, "data/raw/2026-12-17/xsec_close/*_5m_5d.json")))[:8]
        if not files:
            self.skipTest("沒有存檔資料")
        for f in files:
            bars = load(f)
            if len(bars) < 20:
                continue
            close = bars[-1].close
            want = Z.build_zones(bars, close)
            got = M.build_zones([M.Bar(b.ts, b.open, b.high, b.low, b.close, b.volume) for b in bars], close)
            self.assertEqual(want, got, f)

    def test_same_far_zones_with_60m(self):
        """帶 60 分 K（長期＋遠期）時，手機版跟電腦版也要一模一樣；遠期沒有停損、不跟其他區重疊。"""
        pairs = [(f, f.replace("/pit/", "/long/").replace("_5m_60d.json", "_60m_2y.json"))
                 for f in sorted(glob.glob(os.path.join(ROOT, "data/raw/2026-12-17/pit/*_5m_60d.json")))]
        pairs = [p for p in pairs if os.path.exists(p[1])]
        pairs = [p for p in pairs if "8234" in p[0]] + [p for p in pairs if "8234" not in p[0]][:7]
        if not pairs:
            self.skipTest("沒有存檔資料")
        mb = lambda bs: [M.Bar(b.ts, b.open, b.high, b.low, b.close, b.volume) for b in bs]  # noqa: E731
        for f5, f60 in pairs:
            b5, b60 = load(f5), load(f60)
            close = b5[-1].close
            want = Z.build_zones(b5, close, bars60=b60)
            self.assertEqual(want, M.build_zones(mb(b5), close, bars60=mb(b60)), f5)
            self.assertEqual([z for z in want["zones"] if z["src"] != "遠期"],
                             Z.build_zones(b5, close, bars60=b60, far=False)["zones"], f5)
            for z in want["zones"]:
                if z["src"] == "遠期":
                    self.assertIsNone(z["stop"])
            raw = Z.merge_zones([], Z.long_zones(b60, close))
            for a, b, _ in Z.far_zones(b60, close, raw):
                self.assertFalse(any(a < y and b > x for x, y, *_ in raw))

    def test_tick_and_round(self):
        for p in (9.99, 10, 49.95, 50, 99.9, 100, 499.5, 500, 999, 1000, 5005):
            self.assertEqual(M.tick(p), Z.I.tick(p))
        self.assertEqual(M.round_zone(706.4, 718.2), Z.round_zone(706.4, 718.2))

    def test_text_report(self):
        r = {"close": 100.0, "lo": 90.0, "hi": 110.0, "days": 20, "first": "2026-11-20", "width": 1.7,
             "zones": [{"lo": 103.0, "hi": 105.0, "n": 6, "side": "上方", "stop": 105.5, "dist": 0.03},
                       {"lo": 95.0, "hi": 97.0, "n": 9, "side": "下方", "stop": 94.9, "dist": -0.03}]}
        t = M.text_report("1234 測試", r).splitlines()
        self.assertEqual(t[2], "  上壓 103～105 ×6 +3.0% 停105.5")
        self.assertIn("收盤 100", t[3])
        self.assertTrue(t[4].startswith("  下撐 95～97"))


if __name__ == "__main__":
    unittest.main()


class TestRecount(unittest.TestCase):
    def test_locked_bars_count_once(self):
        px = [(98, 99, 97, 98), (98, 100, 98, 99), (99, 110, 99, 110)] + [(110,) * 4] * 8 + [(108, 109, 105, 106), (106, 107, 104, 105)]
        b = [M.Bar(i * 900, *map(float, p), 1.0) for i, p in enumerate(px)]
        z = [(109.5, 111.0, 21, "20天")]
        self.assertGreater(sum(p == 110 for p in M.series_pivots(b)), 5)
        self.assertEqual(M.recount(z, b), [(109.5, 111.0, 1, "20天")])
        self.assertEqual(M.recount(z, b), Z.recount(z, b))


class TestMobileSignalMatchesBacktest(unittest.TestCase):
    """手機版盤中訊號要跟回測的 setup_zone＋daily_zones 一模一樣（同一天、同一根、同一個停損）。"""

    def test_same_signals(self):
        import intraday as I
        import zone_playbook as ZP
        d = os.path.join(ROOT, "data/raw/2026-12-17/xsec")
        syms = sorted(f[:-len("_5m_60d.json")] for f in os.listdir(d) if f.endswith("_5m_60d.json"))[:6] \
            if os.path.isdir(d) else []
        if not syms:
            self.skipTest("沒有存檔資料")
        n_sig = 0
        for s in syms:
            b5 = load(os.path.join(d, f"{s}_5m_60d.json"))
            d1 = load(os.path.join(d, f"{s}_1d_1y.json"))
            cs = I.build_ctxs(b5, d1)
            zm = I.daily_zones(cs)
            mb = [M.Bar(b.ts, b.open, b.high, b.low, b.close, b.volume) for b in b5]
            ses = M.sessions(mb)
            for c in cs:
                if c.day not in zm:
                    continue
                zs = M.signal_zones(mb, c.day)
                self.assertEqual([tuple(round(x, 6) for x in z) for z in zs],
                                 [tuple(round(x, 6) for x in z) for z in zm[c.day]["密集"]], (s, c.day))
                want = ZP.setup_zone(c, zm[c.day]["密集"], -1, last_min=60)
                got = M.short_signal(ses[c.day], c.prev_close, zs, 0, 60)
                if want is None:
                    self.assertIsNone(got, (s, c.day))
                else:
                    n_sig += 1
                    self.assertEqual((got[0], round(got[1], 6)), (want.i_sig, round(want.stop, 6)), (s, c.day))
        self.assertGreater(n_sig, 0)


class TestSecondParity(unittest.TestCase):
    def test_second_signal_matches_backtest(self):
        """手機版 second_signal 和回測的 setup_second（RH＋RN，哪個先到）逐日一致，到 11:00。"""
        import intraday as I
        import zone_tactics as T
        d = os.path.join(ROOT, "data/raw/2026-12-17/xsec")
        if not os.path.exists(os.path.join(d, "3105.TWO_5m_60d.json")):
            self.skipTest("沒有存檔資料")
        n_sig = n_pend = 0
        for s in ("3105.TWO", "2368.TW", "2344.TW", "4958.TW", "2376.TW", "2327.TW"):
            b5 = load(os.path.join(d, f"{s}_5m_60d.json"))
            d1 = load(os.path.join(d, f"{s}_1d_1y.json"))
            cs = I.build_ctxs(b5, d1)
            zm = I.daily_zones(cs)
            mb = [M.Bar(b.ts, b.open, b.high, b.low, b.close, b.volume) for b in b5]
            ses = M.sessions(mb)
            for c in cs:
                if c.day not in zm:
                    continue
                zs = zm[c.day]["密集"]
                es = [e for e in (T.setup_second(c, zs, "RH", 120), T.setup_second(c, zs, "RN", 120)) if e]
                want = min(es, key=lambda e: e.i_sig) if es else None
                got, pend = M.second_signal(ses[c.day], c.prev_close, zs, 120)
                if want is None:
                    self.assertIsNone(got, (s, c.day))
                    n_pend += bool(pend)
                else:
                    n_sig += 1
                    self.assertEqual((got[0], round(got[1], 6)), (want.i_sig, round(want.stop, 6)), (s, c.day))
        self.assertGreater(n_sig, 0)
        self.assertGreater(n_pend, 0)


class TestLongZonesAndFilters(unittest.TestCase):
    def test_long_and_overhead_match(self):
        d = os.path.join(ROOT, "data/raw/2026-12-17/long")
        if not os.path.exists(os.path.join(d, "3715.TW_60m_2y.json")):
            self.skipTest("沒有存檔資料")
        for s in ("3715.TW", "3026.TW", "6925.TWO"):
            h = load(os.path.join(d, f"{s}_60m_2y.json"))
            dl = load(os.path.join(d, f"{s}_1d_2y.json"))
            c = dl[-1].close
            mh = [M.Bar(b.ts, b.open, b.high, b.low, b.close, b.volume) for b in h]
            md = [M.Bar(b.ts, b.open, b.high, b.low, b.close, b.volume) for b in dl]
            self.assertEqual(Z.long_zones(h, c), M.long_zones(mh, c))
            self.assertEqual(Z.overhead(dl), M.overhead(md))
        # 使用者舉的例子：3026 套牢重、3715 合格
        ov = Z.overhead(load(os.path.join(d, "3026.TW_1d_2y.json")))
        self.assertTrue(Z.trapped(ov))
        self.assertFalse(Z.trapped(Z.overhead(load(os.path.join(d, "3715.TW_1d_2y.json")))))

    def test_merge(self):
        m = Z.merge_zones([(100, 102, 5)], [(101, 103, 9), (105, 107, 10)])
        self.assertEqual(m, [(100, 102, 5, "20天"), (105, 107, 10, "長期")])
