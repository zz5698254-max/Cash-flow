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
