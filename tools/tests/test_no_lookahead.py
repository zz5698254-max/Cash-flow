"""區間只能用「當天以前」的行情畫：把當天和之後的 K 棒全部改掉，當天的區間要一模一樣。"""
import dataclasses
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
from test_intraday import day_of  # noqa: E402
from market_data import Bar  # noqa: E402
import intraday as I  # noqa: E402
import zone_tool as ZT  # noqa: E402
import daily_zone_study as D  # noqa: E402


def wave(d, every=5, n=54, base=100.0):
    """第 d 天的假行情：上下震盪，每天位置不同，轉折點夠多。"""
    ps = []
    for i in range(n):
        x = base + 4 * math.sin((i + d * 7) / 3.0) + (d % 5)
        ps.append((x, x + 0.6, x - 0.6, x + 0.2))
    return day_of(ps, d=d, every=every)


def junk(bars):
    return [Bar(b.ts, b.open * 2.7, b.high * 2.9, b.low * 2.5, b.close * 2.7, b.volume * 9) for b in bars]


class TestNoLookahead(unittest.TestCase):
    def test_daily_zones(self):
        ctxs = [I.DayCtx(day=wave(d)[0].time(8).date(), bars=wave(d)) for d in range(1, 27)]
        zm = I.daily_zones(ctxs)
        day = ctxs[22].day
        self.assertIn(day, zm)
        fake = ctxs[:22] + [dataclasses.replace(c, bars=junk(c.bars)) for c in ctxs[22:]]
        self.assertEqual(I.daily_zones(fake)[day], zm[day])

    def test_long_and_proxy(self):
        days60 = [wave(d, every=60, n=5) for d in range(1, 27)]
        j = 22
        fake = days60[:j] + [junk(x) for x in days60[j:]]
        self.assertEqual(D.zones_before(days60, j, 100.0), D.zones_before(fake, j, 100.0))
        flat = lambda ds: [b for x in ds[:j] for b in x]
        lz = ZT.long_zones(flat(days60), 100.0, min_count=3)
        self.assertTrue(lz)
        self.assertEqual(lz, ZT.long_zones(flat(fake), 100.0, min_count=3))


if __name__ == "__main__":
    unittest.main()
