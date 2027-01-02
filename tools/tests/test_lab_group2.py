import datetime as dt
import os
import sys
import unittest
from array import array

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import lab as L  # noqa: E402
import lab_group as G  # noqa: E402
import lab_group2 as E  # noqa: E402
import lab_group2_scan as S  # noqa: E402

DAY = dt.date(2025, 3, 3)


def peer(cl):
    cl = list(cl) + [cl[-1]] * (G.SLOTS - len(cl))
    return 100, (cl[0], array("f", cl), array("f", [max(cl[:i + 1]) for i in range(G.SLOTS)]), array("f", [0.] * G.SLOTS))


class TestEvents(unittest.TestCase):
    def setUp(self):
        self.old = dict(G._D)

    def tearDown(self):
        G._D.clear()
        G._D.update(self.old)

    def ctx(self, mine, peers, i, y=None, chg=.04):
        me = peer(mine)[1]
        P = [peer(p) for p in peers]
        G._D["A"] = {"v": G.version(), "x": {(DAY, "X"): (G.table(me, 100, P), None)}, "m": {DAY: [(0., .5)] * G.SLOTS}, "y": {(DAY, "X"): y} if y else {}}
        c = L.Ctx()
        c.day, c.sym, c.pc, c.chg, c.i = DAY, "X", 100, chg, i
        c.bars = [(k, v, v, v, v, 10) for k, v in enumerate(mine[:i + 1])]
        c.d = [(100, 106, 100, 100, 1)] * 15
        return c

    def test_second_short_and_order(self):
        c = self.ctx([102, 103, 103], [[105] * 3, [101] * 3, [100] * 3, [99] * 3], 2)
        s, st, tp = E.idea("空第二強 09:15").entry(c)
        self.assertEqual((s, tp), (-1, None))
        self.assertAlmostEqual(st, 103 * 1.03)
        self.assertIsNone(E.idea("空第二強 09:30").entry(c))
        c = self.ctx([102, 103, 103], [[105] * 3, [104] * 3, [100] * 3, [99] * 3], 2)      # 兩檔比自己強
        self.assertIsNone(E.idea("空第二強 09:15").entry(c))
        c = self.ctx([99, 99, 99], [[105] * 3, [98] * 3, [97] * 3, [96] * 3], 2)           # 平盤下不空
        self.assertIsNone(E.idea("空第二強 09:15").entry(c))

    def test_leader_locked(self):
        P = [[110] * 9, [101] * 9, [100] * 9, [99] * 9]
        self.assertTrue(E.idea("龍頭鎖漲停，買第二強").hit(self.ctx([103, 104], P, 1)))
        self.assertFalse(E.idea("龍頭鎖漲停，買第二強").hit(self.ctx([109, 109], P, 1)))      # 離漲停太近
        self.assertTrue(E.idea("龍頭鎖漲停，第二強從高點掉 1.5% 就空").hit(self.ctx([106, 106, 104], P, 2)))
        self.assertFalse(E.idea("龍頭鎖漲停，第二強從高點掉 1.5% 就空").hit(self.ctx([106, 106, 105.5], P, 2)))

    def test_overtake_uses_previous_bar(self):
        P = [[104, 104, 104, 104], [101] * 4, [100] * 4, [99] * 4]
        self.assertTrue(E.idea("第二強超車變龍頭就買").hit(self.ctx([102, 103, 103, 105], P, 3)))
        self.assertFalse(E.idea("第二強超車變龍頭就買").hit(self.ctx([102, 103, 105, 105], P, 3)))

    def test_catch_up_needs_group_moving(self):
        P = [[100 + k * .5 for k in range(9)]] * 4
        x = self.ctx([101] * 9, P, 8)
        self.assertTrue(E.idea("補漲：族群 30 分漲 1%、自己還沒漲").hit(x))
        self.assertFalse(E.idea("補跌：族群 30 分跌 1%、自己還沒跌").hit(x))

    def test_daily_only_first_bar_and_hot(self):
        y = {"n": 8, "above": 1, "lock": 1}
        P = [[101]] * 4
        self.assertTrue(E.idea("昨天龍頭漲停、自己第二強 09:05 空").hit(self.ctx([101], P, 0, y)))
        self.assertFalse(E.idea("昨天第二強 09:05 空").hit(self.ctx([101], P, 0, y, chg=.01)))
        self.assertFalse(E.idea("昨天第二強、今天族群開低 09:05 空").hit(self.ctx([101], P, 0, y)))
        self.assertTrue(E.idea("昨天第二強、今天族群開低 09:05 空").hit(self.ctx([101], [[99]] * 4, 0, y)))

    def test_match_same_day_same_bar(self):
        X = [{"nm": "空第二強 09:15", "day": DAY, "i": 2, "side": -1, "hot": True, "sym": "X", "r": .02}]
        k = (DAY, 2, -1, False, True)
        C = [(k, "X", .02), (k, "A", .01), (k, "B", .0), (k, "C", -.01), ((DAY, 2, -1, False, False), "D", .5)]
        self.assertEqual(S.match(X, C), [(DAY, .02)])
        self.assertEqual(S.match(X, C[:3]), [])                                 # 對照不到 3 檔

    def test_names(self):
        self.assertEqual(len(E.EVENTS), 20)
        self.assertTrue(E.DAILY <= set(E.EVENTS))


if __name__ == "__main__":
    unittest.main()
