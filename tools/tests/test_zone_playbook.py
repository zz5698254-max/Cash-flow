import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from intraday import DayCtx, sig_zone_reject  # noqa: E402
from market_data import Bar  # noqa: E402
from test_intraday import day_of  # noqa: E402
from zone_playbook import (Entry, ma_bull, ma_table, net_ret, run_exit, run_setup, setup_breakout,  # noqa: E402
                           setup_magnet, setup_reclaim, setup_zone, universe_ok)

Z = [(694, 706)]


def ctx(p, prev=689.0, **kw):
    return DayCtx(dt.date(2026, 12, 1), day_of(p), prev_close=prev, **kw)


class TestCosts(unittest.TestCase):
    def test_net_ret_sides(self):
        # 空 100→99：毛 1，手續費 0.1425%×199，證交稅 0.15%×100（賣在進場）
        self.assertAlmostEqual(net_ret(100, 99, -1), (1 - 0.001425 * 199 - 0.15) / 100)
        # 多 100→101：證交稅收在出場 101
        self.assertAlmostEqual(net_ret(100, 101, 1), (1 - 0.001425 * 201 - 0.0015 * 101) / 100)


class TestExit(unittest.TestCase):
    P = [(100, 101, 99, 100), (100, 100.5, 98, 98.5), (98.5, 99, 97, 97.5), (97.5, 98, 96, 97)]

    def test_hold_close_stop_target(self):
        b = day_of(self.P)
        self.assertEqual(run_exit(b, 1, -1, 102, None, "hold"), (97, 3, "time"))
        self.assertEqual(run_exit(b, 1, -1, 102, None, "close", official_close=95.5), (95.5, 3, "time"))
        self.assertEqual(run_exit(b, 1, -1, 102, 97.5, "hold"), (97.5, 2, "target"))
        self.assertEqual(run_exit(b, 1, 1, 98.5, None, "hold"), (98.5, 1, "stop"))   # 多單停損

    def test_half_and_be(self):
        b = day_of([(100, 100.5, 99, 100), (100, 100.2, 98.5, 99), (99, 100.5, 98.8, 100.4), (100.4, 100.6, 100, 100.5)])
        # 空在 100、寬度 1：第 1 根跌到 98.5 先出一半在 99，剩下停損移到 100，第 2 根被打到
        self.assertEqual(run_exit(b, 1, -1, 102, None, "half", width=1.0), ((99 + 100) / 2, 2, "stop"))
        self.assertEqual(run_exit(b, 1, -1, 102, None, "be", width=1.0), (100, 2, "stop"))

    def test_level_and_time(self):
        b = day_of(self.P)
        # 空在 100、失效線 97：第 1 根收 98.5 > 97 → 第 2 根開盤 98.5 出；失效線 99 就抱到最後
        self.assertEqual(run_exit(b, 1, -1, 102, None, "level", level=97.0), (98.5, 2, "level"))
        self.assertEqual(run_exit(b, 1, -1, 102, None, "level", level=99.0), (97, 3, "time"))
        self.assertEqual(run_exit(b, 1, -1, 102, None, "time:10"), (98.5, 2, "time"))   # 09:10 那根開盤

    def test_trail(self):
        b = day_of(self.P)
        ma10 = [None, 99.0, 97.0, None]           # 第 2 根收 97.5 > 10 均 97 → 第 3 根開盤出
        self.assertEqual(run_exit(b, 1, -1, 102, None, "trail", ma10), (97.5, 3, "trail"))


class TestSetups(unittest.TestCase):
    def test_zone_short_matches_intraday(self):
        p = [(690, 692, 688, 691), (691, 699, 690, 697), (697, 700, 692, 693), (693, 694, 685, 686)]
        e = setup_zone(ctx(p), Z, -1)
        s = sig_zone_reject(ctx(p), zones=Z, stop_mode="zone")
        self.assertEqual((e.i_sig, e.stop, e.side), (s.i_sig, s.stop, -1))

    def test_zone_long(self):
        p = [(710, 712, 708, 709), (709, 709, 701, 703), (703, 708, 702, 707.5), (707, 712, 706, 711)]
        e = setup_zone(ctx(p, prev=711.0), Z, 1)
        self.assertEqual((e.i_sig, e.side, e.stop), (2, 1, 693))     # 停損＝min(最低 701, 下緣 694)−1 tick

    def test_breakout(self):
        # 前 6 根（30 分鐘）最高 102；第 7 根收 103 放量、均線多頭 → 多
        p = [(100, 101, 99.5, 100.5)] * 3 + [(100.5, 102, 100, 101)] * 3 + [(101, 103.5, 100.8, 103)]
        bars = day_of(p)
        bars[6] = Bar(bars[6].ts, 101, 103.5, 100.8, 103, 500.0)
        c = DayCtx(dt.date(2026, 12, 1), bars, prev_close=100.0, vol_prof={30: 100.0})
        bull = [{10: 102.0, 20: 101.0, 30: 100.5, 40: 100.0}] * 7
        e = setup_breakout(c, bull)
        self.assertEqual((e.i_sig, e.side, e.stop), (6, 1, 100.3))       # 100.8−0.5（100～500 元一檔 0.5）
        self.assertIsNone(setup_breakout(c, [{10: 100.0, 20: 101.0, 30: 100.5, 40: 100.0}] * 7))  # 均線不是多頭
        c2 = DayCtx(dt.date(2026, 12, 1), bars, prev_close=100.0, vol_prof={30: 400.0})
        self.assertIsNone(setup_breakout(c2, bull))                    # 量不到 2 倍

    def test_magnet(self):
        p = [(700, 701, 699, 700)] * 42 + [(700, 713, 700, 712)]      # 第 43 根＝12:30，收 712，中心 700
        e = setup_magnet(ctx(p, prev=700.0), Z)
        self.assertEqual((e.i_sig, e.side), (42, -1))
        p2 = [(700, 701, 699, 700)] * 42 + [(700, 703, 700, 702)]     # 只離中心 2 檔
        self.assertIsNone(setup_magnet(ctx(p2, prev=700.0), Z))

    def test_reclaim(self):
        # 昨收 680；早盤衝到 715（+5%）路過 694～706；回落收 690；10:30 以後收回 707，還沒過 715 → 多
        p = [(682, 700, 681, 698), (698, 715, 697, 710)] + [(709, 710, 700, 702)] * 2 + [(702, 703, 688, 690)] \
            + [(690, 693, 689, 691)] * 14 + [(691, 708, 690, 707)]
        e = setup_reclaim(ctx(p, prev=680.0), Z)
        self.assertEqual((e.i_sig, e.side, e.stop, e.target), (19, 1, 687, 715))
        self.assertIsNone(setup_reclaim(ctx(p, prev=705.0), Z))        # 715／705＝+1.4%，早盤沒衝到 +2%

    def test_ma_and_universe(self):
        cs = [DayCtx(dt.date(2026, 12, 1), day_of([(1, 1, 1, float(i)) for i in range(1, 41)]))]
        m = ma_table(cs)[dt.date(2026, 12, 1)]
        self.assertEqual(m[-1][10], st_mean(range(31, 41)))
        self.assertTrue(ma_bull(m[-1], 40.0))
        h = [Bar(0, 1, 1, 1, 100.0, 6_000_000)] * 5
        self.assertTrue(universe_ok(DayCtx(dt.date(2026, 12, 1), [], hist=h)))
        self.assertFalse(universe_ok(DayCtx(dt.date(2026, 12, 1), [], hist=h[:-1] + [Bar(0, 1, 1, 1, 70.0, 6e6)])))
        self.assertFalse(universe_ok(DayCtx(dt.date(2026, 12, 1), [], hist=h[:-1] + [Bar(0, 1, 1, 1, 100.0, 4e6)])))

    def test_run_setup_skips_bad_entry(self):
        p = [(690, 692, 688, 691), (691, 699, 690, 697), (697, 700, 692, 693), (708, 709, 685, 686)]
        r = run_setup("X", [ctx(p)], lambda c: setup_zone(c, Z, -1), ("hold",))
        self.assertEqual(r["hold"], [])                                # 開盤 708 已經在停損 707 之上

    def test_entry_dataclass(self):
        self.assertEqual(Entry(1, -1, 2.0, None, "Z").width, 0.0)


def st_mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs)


class TestScanNextDay(unittest.TestCase):
    def test_clv(self):
        """名單附上收盤在當天高低的位置（clv，1＝收最高），和 daily_zone_study 同一個算法；一字（高＝低）算 1。"""
        from market_data import load
        from zone_playbook import TZ, scan_next_day
        root = os.path.join(os.path.dirname(__file__), "..", "..", "data/raw/2026-12-17")
        b5 = load(os.path.join(root, "2395.TW_5m_60d.json"))
        d1 = load(os.path.join(root, "2395.TW_1d_1y.json"))
        r = scan_next_day("2395.TW", b5, d1, min_up=-1.0)
        d = {b.time(TZ).date(): b for b in d1}[r["day"]]
        self.assertAlmostEqual(r["clv"], (d.close - d.low) / (d.high - d.low))
        self.assertTrue(0 <= r["clv"] <= 1)
        flat = [b if b.time(TZ).date() != r["day"] else Bar(b.ts, d.close, d.close, d.close, d.close, b.volume)
                for b in d1]
        self.assertEqual(scan_next_day("2395.TW", b5, flat, min_up=-1.0)["clv"], 1.0)


if __name__ == "__main__":
    unittest.main()
