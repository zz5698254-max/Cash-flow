"""intraday（日內統計、做空回測、格線檢定）的單元測試。"""

import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from market_data import Bar  # noqa: E402
from intraday import (Costs, DayCtx, build_ctxs, ceil_tick, filter_days, minute_of,  # noqa: E402
                      pivot_scan, run_signal, sessions, sig_first_red, sig_grid_reject, sig_open_short,
                      sig_or_mid, sig_orb, sig_pdh_fail, simulate_short, tick, touch_stats, vwap)

TW = dt.timezone(dt.timedelta(hours=8))


def ts(d, h, mi):
    return int(dt.datetime(2026, 12, d, h, mi, tzinfo=TW).timestamp())


def day_of(prices, d=1, start=(9, 0), every=5, vol=100.0):
    """prices：[(開, 高, 低, 收), …] → 從 09:00 起每 every 分鐘一根。"""
    t0 = dt.datetime(2026, 12, d, *start, tzinfo=TW)
    return [Bar(int((t0 + dt.timedelta(minutes=every * i)).timestamp()), o, h, l, c, vol)
            for i, (o, h, l, c) in enumerate(prices)]


class TestBasics(unittest.TestCase):
    def test_tick_and_ceil(self):
        self.assertEqual(tick(499.5), 0.5)
        self.assertEqual(tick(500), 1.0)
        self.assertEqual(tick(1000), 5.0)
        self.assertEqual(ceil_tick(715.6), 716)
        self.assertEqual(ceil_tick(716), 716)
        self.assertEqual(ceil_tick(250.2), 250.5)

    def test_sessions_keep_continuous_trading_only(self):
        bars = [Bar(ts(1, 8, 55), 1, 1, 1, 1), Bar(ts(1, 9, 0), 1, 1, 1, 1), Bar(ts(1, 13, 20), 1, 1, 1, 1),
                Bar(ts(1, 13, 25), 1, 1, 1, 1)]
        s = sessions(bars)
        self.assertEqual([minute_of(b) for b in s[dt.date(2026, 12, 1)]], [0, 260])

    def test_vwap_zero_volume_falls_back_to_mean(self):
        d = day_of([(10, 12, 8, 10), (10, 13, 10, 13)], vol=0.0)
        self.assertAlmostEqual(vwap(d)[1], (10 + 12) / 2)
        d = [Bar(ts(1, 9, 0), 10, 10, 10, 10, 100), Bar(ts(1, 9, 5), 20, 20, 20, 20, 300)]
        self.assertAlmostEqual(vwap(d)[1], (10 * 100 + 20 * 300) / 400)

    def test_costs(self):
        c = Costs(discount=1.0)
        # 放空 700 回補 690：價差 10，手續費 0.1425%×1390＝1.98075，證交稅 0.15%×700＝1.05
        self.assertAlmostEqual(c.short_net(700, 690), 10 - 1.98075 - 1.05)
        self.assertAlmostEqual(Costs(discount=0.3, slip_ticks=1).short_net(700, 690),
                               10 - 1.98075 * 0.3 - 1.05 - 2)


class TestSimulate(unittest.TestCase):
    def test_stop_first_when_both_in_same_bar(self):
        d = day_of([(700, 701, 699, 700), (700, 711, 688, 690), (690, 690, 680, 685)])
        self.assertEqual(simulate_short(d, 1, stop=710, target=690), (710, 1, "stop"))

    def test_gap_through_stop_fills_at_open(self):
        d = day_of([(700, 701, 699, 700), (700, 705, 699, 704), (715, 716, 712, 713)])
        self.assertEqual(simulate_short(d, 1, stop=710, target=None), (715, 2, "stop"))

    def test_target_and_time_exit(self):
        d = day_of([(700, 701, 699, 700), (700, 702, 695, 696), (696, 697, 689, 690)])
        self.assertEqual(simulate_short(d, 1, stop=710, target=690), (690, 2, "target"))
        self.assertEqual(simulate_short(d, 1, stop=710, target=None), (690, 2, "time"))


class TestSignals(unittest.TestCase):
    def test_grid_reject(self):
        # 每格 12、位移 694：從下面漲到 704（≥706−2.4）、沒到 715.6，收回 703 以下 → 放空
        d = day_of([(698, 700, 697, 699), (699, 704, 698, 703), (703, 703, 699, 700), (700, 701, 693, 694),
                    (694, 695, 690, 691)])
        ctx = DayCtx(dt.date(2026, 12, 1), d)
        sig = sig_grid_reject(ctx, step=12, offset=694)
        self.assertEqual(sig.i_sig, 1)           # 第二根收 703 < 703.6 就確認
        self.assertEqual(sig.stop, 716)          # 706＋9.6 取到合法價位
        self.assertEqual(sig.target, 694)
        tr = run_signal([ctx], sig_grid_reject, "S2", step=12, offset=694)
        self.assertEqual((tr[0].entry, tr[0].exit, tr[0].reason), (703, 694, "target"))

    def test_grid_reject_not_after_failure(self):
        # 漲到 716（≥715.6）＝706 失效；每格 12 時 715.6 同時是 718 的「到了」（718−2.4）
        # → 之後收回 715.6 以下，算的是 718 的壓回，不是 706
        d = day_of([(700, 705, 699, 705), (705, 716, 704, 716), (716, 717, 700, 701), (701, 702, 699, 700)])
        sig = sig_grid_reject(DayCtx(dt.date(2026, 12, 1), d), step=12, offset=694)
        self.assertEqual((sig.i_sig, sig.note, sig.stop, sig.target), (2, "線718", 728, 706))
        # 只漲到 715：706 沒失效、718 也還沒到 → 收回 703.6 以下才是 706 的壓回
        d = day_of([(700, 705, 699, 705), (705, 715, 704, 714), (714, 714, 700, 701)])
        sig = sig_grid_reject(DayCtx(dt.date(2026, 12, 1), d), step=12, offset=694)
        self.assertEqual((sig.i_sig, sig.note), (2, "線706"))

    def test_orb(self):
        d = day_of([(700, 705, 698, 703), (703, 704, 699, 700), (700, 702, 699, 701), (701, 701, 696, 697),
                    (697, 698, 690, 691)])
        sig = sig_orb(DayCtx(dt.date(2026, 12, 1), d))
        self.assertEqual((sig.i_sig, sig.stop), (3, 706))

    def test_prev_high_fail(self):
        d = day_of([(700, 712, 699, 711), (711, 713, 705, 707), (707, 708, 700, 701)])
        sig = sig_pdh_fail(DayCtx(dt.date(2026, 12, 1), d, prev_high=710))
        self.assertEqual((sig.i_sig, sig.stop), (1, 714))


class TestOpeningSignals(unittest.TestCase):
    def test_first_red_and_or_mid(self):
        d = day_of([(700, 703, 695, 696), (696, 699, 694, 698), (698, 700, 696, 697), (697, 698, 690, 691)])
        ctx = DayCtx(dt.date(2026, 12, 1), d)
        self.assertEqual((sig_first_red(ctx).i_sig, sig_first_red(ctx).stop), (0, 704))
        sig = sig_or_mid(ctx)                      # 區間 694～703、中線 698.5，09:10 那根收 697 → 確認
        self.assertEqual((sig.i_sig, sig.stop), (2, 704))
        green = day_of([(700, 706, 699, 705), (705, 707, 704, 706), (706, 707, 705, 706)])
        self.assertIsNone(sig_first_red(DayCtx(dt.date(2026, 12, 1), green)))
        self.assertIsNone(sig_or_mid(DayCtx(dt.date(2026, 12, 1), green)))

    def test_open_short_has_no_stop(self):
        d = day_of([(700, 701, 699, 700), (700, 760, 690, 750), (750, 751, 740, 745)])
        tr = run_signal([DayCtx(dt.date(2026, 12, 1), d)], sig_open_short, "B0")
        self.assertEqual((tr[0].entry, tr[0].exit, tr[0].reason), (700, 745, "time"))


class TestTrendFilters(unittest.TestCase):
    def test_ma_filter_uses_only_prior_days(self):
        hist_dn = [Bar(ts(1, 13, 30) - 86400 * (30 - i), 0, 0, 0, 100 - i) for i in range(25)]   # 一路跌
        hist_up = [Bar(ts(1, 13, 30) - 86400 * (30 - i), 0, 0, 0, 100 + i) for i in range(25)]   # 一路漲
        d = day_of([(700, 701, 699, 700)] * 3)
        dn = DayCtx(dt.date(2026, 12, 1), d, hist=hist_dn)
        up = DayCtx(dt.date(2026, 12, 2), d, hist=hist_up)
        self.assertEqual([c.day.day for c in filter_days([dn, up], "F3 5日均<20日均")], [1])
        self.assertEqual([c.day.day for c in filter_days([dn, up], "F3 5日均<20日均", keep=False)], [2])
        short = DayCtx(dt.date(2026, 12, 3), d, hist=hist_dn[:10])            # 不到 20 天 → 不算、也不留
        self.assertEqual(filter_days([short], "F3 5日均<20日均"), [])


class TestGridTests(unittest.TestCase):
    def test_touch_hold_and_break(self):
        hold = day_of([(700, 705, 699, 703), (703, 704, 696, 697), (697, 698, 693, 694)])
        brk = day_of([(700, 705, 699, 704), (704, 717, 703, 716), (716, 716, 690, 691)], d=2)
        ctxs = [DayCtx(dt.date(2026, 12, 1), hold), DayCtx(dt.date(2026, 12, 2), brk)]
        r = touch_stats(ctxs, 12, 694, side="below")
        # 第一天 706 擋住；第二天 706 失效（717），同一根也碰到 718 的「到了」，之後跌到 690 → 718 擋住
        self.assertEqual((r["hold"], r["break"]), (2, 1))
        self.assertAlmostEqual(r["hold_rate"], 2 / 3)

    def test_arrival_bar_low_is_not_a_hold(self):
        # 那根從 690 漲到 704：低點 690 在「到了」之前，不能算擋住（之後沒再回到 694 → none）
        d = day_of([(690, 704, 690, 703), (703, 703, 700, 701)])
        r = touch_stats([DayCtx(dt.date(2026, 12, 1), d)], 12, 694, side="below")
        self.assertEqual(r["hold"], 0)

    def test_pivot_scan_finds_offset(self):
        # 高低點都在 …10（mod 12）上：位移 10 的平均距離是 0
        rows = [(700, 700, 690, 695), (695, 706, 694, 705), (705, 705, 700, 701), (701, 702, 682, 683),
                (683, 690, 683, 689), (689, 718, 688, 717), (717, 717, 700, 701)]
        ctx = DayCtx(dt.date(2026, 12, 1), day_of(rows))
        scan = pivot_scan([ctx], 12, k=1)
        self.assertEqual(scan[0], (0.0, 10))


class TestBuild(unittest.TestCase):
    def test_skip_locked_and_partial_days(self):
        full = day_of([(700, 701, 699, 700)] * 53, d=1)
        locked = day_of([(589, 589, 589, 589)] * 53, d=2)
        partial = day_of([(700, 702, 698, 701)] * 10, d=3)
        daily = [Bar(ts(d, 0, 0) - 8 * 3600 + 8 * 3600, 1, 2, 0.5, 1.5) for d in (1, 2, 3)]
        ctxs = build_ctxs(full + locked + partial, daily)
        self.assertEqual([c.day.day for c in ctxs], [1])


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------- 急拉事件、反轉訊號、區間檢定

from intraday import (cluster_mean_t, index_seen, pick_zones, rally_events, rally_features,  # noqa: E402
                      rally_outcome, rally_trigger, resample_day, sig_rally_climax, sig_rally_giveback,
                      sig_rally_neck, sig_rally_stall, sig_rally_touch, sig_rally_vwap, zone_hold_rate,
                      zone_visits)


def ctx_of(prices, prev_close=100.0, vol=100.0, **kw):
    return DayCtx(dt.date(2026, 12, 1), day_of(prices, vol=vol), prev_close=prev_close, prev_high=101.0, **kw)


# 昨收 100：09:00 開 101、09:10 碰到 103.5（+3%）、09:15 最高 104、之後回落
RALLY = [(101, 101.5, 100.5, 101), (101, 102, 100.8, 101.8), (101.8, 103.5, 101.5, 103), (103, 104, 102.8, 103.2),
         (103.2, 103.5, 102.5, 102.6), (102.6, 103, 102.2, 102.4), (102.4, 102.6, 101.6, 101.8),
         (101.8, 102, 101, 101.2), (101.2, 101.5, 100.5, 100.8), (100.8, 101, 100.2, 100.5)]


class TestRally(unittest.TestCase):
    def test_trigger(self):
        c = ctx_of(RALLY)
        self.assertEqual(rally_trigger(c, 0.03), 2)
        self.assertIsNone(rally_trigger(c, 0.05))
        self.assertIsNone(rally_trigger(c, 0.03, by_min=10))     # 09:10 那根不在 by_min 以前
        self.assertIsNone(rally_trigger(DayCtx(c.day, c.bars), 0.03))  # 沒有昨收

    def test_outcome_and_features(self):
        c = ctx_of(RALLY)
        o = rally_outcome(c, 2)
        self.assertEqual(o["t_high"], 15)
        self.assertAlmostEqual(o["max_up"], 0.04)
        self.assertAlmostEqual(o["giveback"], (104 - 100.5) / 4)
        self.assertTrue(o["early_high"] and o["rev"])
        self.assertAlmostEqual(o["drift"], (103 - 100.5) / 103)  # 下一根開盤 103 空、收盤 100.5
        f = rally_features(c, 2)
        self.assertAlmostEqual(f["gap"], 0.01)
        self.assertEqual(f["t_trig"], 10)
        self.assertAlmostEqual(f["run"], (103.5 - 101) / 100)
        self.assertIsNone(f["rvol"])           # 沒有同時段均量
        self.assertIsNone(f["f3"])             # 沒有日 K
        self.assertEqual(len(rally_events([c])), 1)

    def test_rvol_skips_first_bar_and_uses_profile(self):
        prof = {m: 100.0 for m in range(0, 50, 5)}
        c = ctx_of(RALLY, vol=200.0, vol_prof=prof)
        self.assertAlmostEqual(rally_features(c, 2)["rvol"], 2.0)   # 09:05、09:10 兩根各 200 ÷ 平常 100

    def test_index_seen_no_lookahead(self):
        c = ctx_of(RALLY, index_bars=day_of([(1, 1, 1, 1)] * 4, every=15))
        self.assertEqual(len(index_seen(c, 2)), 1)   # 個股 09:10 那根 09:15 收；加權 09:00～09:15 那根剛好收完
        self.assertEqual(len(index_seen(c, 1)), 0)

    def test_touch_short_and_stop(self):
        c = ctx_of(RALLY)
        s = sig_rally_touch(c)
        self.assertEqual((s.i_sig, s.stop), (2, float("inf")))
        self.assertEqual(sig_rally_touch(c, stop_pct=0.02).stop, ceil_tick(103 * 1.02))
        tr = run_signal([c], sig_rally_touch, "R0")
        self.assertEqual((tr[0].entry, tr[0].exit, tr[0].reason), (103, 100.5, "time"))

    def test_vwap_signal(self):
        s = sig_rally_vwap(ctx_of(RALLY))
        vw = vwap(ctx_of(RALLY).bars)
        self.assertEqual(s.i_sig, next(j for j in range(2, 10) if RALLY[j][3] < vw[j]))
        self.assertEqual(s.stop, ceil_tick(104 + tick(104) * 0.5))

    def test_neck_signal_waits_then_breaks(self):
        s = sig_rally_neck(ctx_of(RALLY), wait=15)
        # 最高 09:15（104）；09:30 那根滿 15 分鐘 → 頸線＝09:15～09:30 最低 101.6；09:35 收 101.2 跌破
        self.assertEqual(s.i_sig, 7)
        self.assertIn("101.6", s.note)

    def test_neck_resets_on_new_high(self):
        # 09:30 創新高 104.5 → 重新計時；09:45 滿 15 分鐘，頸線＝09:30～09:45 最低 100.5；09:55 收 100 跌破
        p = RALLY[:6] + [(102.4, 104.5, 102, 102.2)] + RALLY[6:] + [(100.5, 100.6, 99.8, 100.0)]
        s = sig_rally_neck(ctx_of(p), wait=15)
        self.assertEqual(s.i_sig, 11)
        self.assertIn("100.5", s.note)
        self.assertEqual(s.stop, ceil_tick(104.5 + tick(104.5) * 0.5))

    def test_stall_and_giveback(self):
        s = sig_rally_stall(ctx_of(RALLY), wait=30, off=0.01)
        self.assertEqual(s.i_sig, 9)              # 09:45：最高後 30 分、收 100.5 ≤ 104×0.99
        g = sig_rally_giveback(ctx_of(RALLY), frac=1 / 3)
        self.assertEqual(g.i_sig, 4)              # 104 − 4/3 = 102.67；09:20 收 102.6 第一次 ≤
        self.assertTrue(all(RALLY[j][3] > 104 - 4 / 3 for j in range(2, 4)))

    def test_climax_needs_profile_and_wick(self):
        p = [(101, 101.5, 100.5, 101), (101, 102, 100.8, 101.8), (101.8, 105, 101.5, 102)] + RALLY[4:]
        d = day_of(p)
        d[2] = Bar(d[2].ts, 101.8, 105, 101.5, 102, 1000.0)
        prof = {m: 100.0 for m in range(0, 50, 5)}
        c = DayCtx(dt.date(2026, 12, 1), d, prev_close=100.0, vol_prof=prof)
        self.assertEqual(sig_rally_climax(c).i_sig, 2)
        self.assertEqual(sig_rally_climax(c).stop, 105.5)   # 100～500 元 tick 0.5
        self.assertIsNone(sig_rally_climax(DayCtx(c.day, d, prev_close=100.0)))


class TestBuildExtras(unittest.TestCase):
    def test_vol_profile_and_index_prev_close(self):
        bars, daily, idaily = [], [], []
        for d in range(1, 9):
            day = day_of([(10, 10, 10, 10)] * 3 + [(10, 11, 9, 10)] * 51, d=d, vol=float(d))
            bars += day
            daily.append(Bar(day[0].ts, 10, 11, 9, 10, 1))
            idaily.append(Bar(day[0].ts, 1, 1, 1, 1000 + d, 1))
        cs = build_ctxs(bars, daily, None, index_daily=idaily)
        self.assertIsNone(cs[4].vol_prof)                 # 前面只有 4 天
        self.assertAlmostEqual(cs[5].vol_prof[0], st_mean([1, 2, 3, 4, 5]))
        self.assertEqual(cs[5].index_prev_close, 1005)

    def test_f6_filter(self):
        hist = [Bar(0, 1, 1, 1, 100), Bar(0, 1, 1, 1, 101)]
        c = DayCtx(dt.date(2026, 12, 1), day_of([(1, 1, 1, 1)]), hist=hist)
        self.assertEqual(len(filter_days([c], "F6 昨天漲1%以上")), 1)
        c.hist = [Bar(0, 1, 1, 1, 100), Bar(0, 1, 1, 1, 100.5)]
        self.assertEqual(len(filter_days([c], "F6 昨天漲1%以上")), 0)


def st_mean(xs):
    return sum(xs) / len(xs)


class TestZone(unittest.TestCase):
    def test_resample(self):
        d = day_of([(1, 2, 0.5, 1.5), (1.5, 3, 1, 2), (2, 2.5, 1.8, 2.2), (2.2, 2.4, 2, 2.1)])
        r = resample_day(d, 15)
        self.assertEqual(len(r), 2)
        self.assertEqual((r[0].open, r[0].high, r[0].low, r[0].close, r[0].volume), (1, 3, 0.5, 2.2, 300))
        self.assertEqual(minute_of(r[1]), 15)

    def test_visits_hold_break_and_polarity(self):
        # 區間 694～706（寬 12）：從下面碰到 699 → 跌到 682 擋住；再上來收 708 穿過；回測 704 → 漲到 718 擋住
        p = [(680, 685, 679, 684), (684, 699, 683, 690), (690, 691, 682, 683), (683, 700, 683, 700),
             (700, 709, 699, 708), (708, 710, 703, 705), (705, 712, 704, 711), (711, 719, 710, 718)]
        vs = zone_visits(day_of(p), 694, 706)
        self.assertEqual([(v["side"], v["outcome"]) for v in vs], [("壓力", "擋住"), ("壓力", "穿過"), ("支撐", "擋住")])
        self.assertEqual(zone_hold_rate(vs)[:2], (2, 3))

    def test_arrival_bar_extreme_not_counted(self):
        # 碰進區間那根的最低 680 發生在碰到之前，不能算擋住
        p = [(684, 686, 683, 685), (685, 699, 680, 697), (697, 698, 690, 691)]
        vs = zone_visits(day_of(p), 694, 706)
        self.assertEqual(vs[0]["outcome"], "none")

    def test_pick_zones(self):
        prices = [100, 100.5, 101, 101.2, 110, 120]
        z = pick_zones(prices, 2, 99, 121, lambda n: n >= 3)
        self.assertEqual(len(z), 1)
        self.assertEqual(z[0][2], 4)
        ctrl = pick_zones(prices, 2, 99, 121, lambda n: n <= 1, taken=[(a, b) for a, b, _ in z])
        self.assertTrue(all(not (a < z[0][1] and b > z[0][0]) for a, b, _ in ctrl))

    def test_cluster_t(self):
        mu, t, n, g = cluster_mean_t({1: [0.01, 0.02], 2: [0.0], 3: [0.03]})
        self.assertAlmostEqual(mu, 0.015)
        self.assertEqual((n, g), (4, 3))
        self.assertGreater(t, 0)


from intraday import daily_zones, sig_zone_mtop, sig_zone_reject  # noqa: E402


class TestZoneReject(unittest.TestCase):
    # 區間 694～706：從下面碰進來、收回 694 以下 → 空
    P = [(690, 692, 688, 691), (691, 699, 690, 697), (697, 700, 692, 693), (693, 694, 685, 686), (686, 688, 680, 682)]

    def ctx(self, p, prev=689.0):
        return DayCtx(dt.date(2026, 12, 1), day_of(p), prev_close=prev)

    def test_reject_signal_and_stops(self):
        s = sig_zone_reject(self.ctx(self.P), zones=[(694, 706)])
        self.assertEqual(s.i_sig, 2)                        # 09:10 收 693 < 694
        self.assertEqual(s.stop, 701)                       # 到了以來最高 700＋1
        self.assertEqual(sig_zone_reject(self.ctx(self.P), zones=[(694, 706)], stop_mode="zone").stop, 707)
        self.assertEqual(sig_zone_reject(self.ctx(self.P), zones=[(694, 706)], target_w=1.0).target, 682)
        # 停損再往上加半個區間寬：706＋6＝712 → 713
        self.assertEqual(sig_zone_reject(self.ctx(self.P), zones=[(694, 706)], stop_mode="zone", stop_buf=0.5).stop, 713)

    def test_breakout_is_not_reject_but_fake(self):
        p = [(690, 692, 688, 691), (691, 708, 690, 707), (707, 709, 700, 702), (702, 703, 690, 692)]
        self.assertIsNone(sig_zone_reject(self.ctx(p), zones=[(694, 706)]))
        f = sig_zone_reject(self.ctx(p), zones=[(694, 706)], mode="fake")
        self.assertEqual(f.i_sig, 3)
        self.assertEqual(f.stop, 710)

    def test_must_come_from_below(self):
        p = [(700, 701, 695, 696), (696, 697, 690, 691)]     # 開在區間裡（昨收 698 也在區間裡）
        self.assertIsNone(sig_zone_reject(self.ctx(p, prev=698.0), zones=[(694, 706)]))
        self.assertIsNotNone(sig_zone_reject(self.ctx(p, prev=690.0), zones=[(694, 706)]))  # 跳空進區間算從下面來

    def test_nth_and_inside_filters(self):
        p = self.P[:3] + [(693, 693, 685, 686), self.P[4], (682, 696, 681, 695), (695, 697, 690, 691)]
        self.assertEqual(sig_zone_reject(self.ctx(p), zones=[(694, 706)]).i_sig, 2)
        s2 = sig_zone_reject(self.ctx(p), zones=[(694, 706)], nth=2)
        self.assertEqual((s2.i_sig, s2.stop), (6, 698))          # 第二次碰進來又收回 694 以下
        self.assertIsNone(sig_zone_reject(self.ctx(self.P), zones=[(694, 706)], max_inside=0))  # 區間裡收了 1 根
        self.assertIsNone(sig_zone_reject(self.ctx(self.P), zones=[(694, 706)], min_inside=2))

    def test_mtop(self):
        p = [(690, 692, 688, 691), (691, 702, 690, 700), (700, 701, 696, 697), (697, 698, 695, 696),
             (696, 701, 696, 700), (700, 700, 693, 694)]
        s = sig_zone_mtop(self.ctx(p), zones=[(694, 706)])
        self.assertEqual((s.i_sig, s.stop), (5, 703))            # 頸線 695 跌破；停損兩衝最高 702＋1
        self.assertEqual(sig_zone_mtop(self.ctx(p), zones=[(694, 706)], stop_mode="zone").stop, 707)
        q = p[:4] + [(696, 703, 696, 700), (700, 700, 693, 694)]
        self.assertIsNone(sig_zone_mtop(self.ctx(q), zones=[(694, 706)]))            # 第二衝過了 H1：重來
        self.assertIsNotNone(sig_zone_mtop(self.ctx(q), zones=[(694, 706)], strict=False))
        r = p[:5] + [(700, 708, 699, 707), (707, 707, 690, 691)]
        self.assertIsNone(sig_zone_mtop(self.ctx(r), zones=[(694, 706)]))            # 收上上緣＝突破作廢

    def test_parse_zones(self):
        from intraday import _parse_zones
        self.assertEqual(_parse_zones("680-686,694-706"), [(680.0, 686.0), (694.0, 706.0)])

    def test_callable_zones_and_daily_zones(self):
        self.assertIsNone(sig_zone_reject(self.ctx(self.P), zones=lambda c: []))
        days = [DayCtx(dt.date(2026, 11, d), day_of([(100, 101, 99, 100), (100, 101.2, 99.5, 100.5)] * 27, d=d))
                for d in range(1, 26)]
        z = daily_zones(days, lookback=20)
        self.assertEqual(sorted(z), [c.day for c in days[20:]])
        self.assertTrue(z[days[20].day]["密集"])
