import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import review_batch2_study as Q  # noqa: E402
import review_batch3 as T3  # noqa: E402
import review_rules_study as R  # noqa: E402
import sample_review as S  # noqa: E402


def row(k, sym, ret=.01, prev=.05, trap=False):
    return {"day": dt.date(2026, 1, 1) + dt.timedelta(days=k), "sym": sym, "prev": prev, "trap": trap, "r": {"second": ret}}


class TestSampleReview(unittest.TestCase):
    def test_population(self):
        rs = [row(0, "1.TW"), row(1, "1.TW", prev=.02), row(2, "1.TW", trap=True), dict(row(3, "1.TW"), r={"blind": 0})]
        self.assertEqual(len(S.population(rs)), 1)

    def test_draw(self):
        rs = [row(k, f"{k % 9}.TW") for k in range(90)]
        a = S.draw(rs, 12, 7)
        self.assertEqual(a, S.draw(rs[::-1], 12, 7))                             # 同一個 seed 同一批，和輸入順序無關
        self.assertLessEqual(max(sum(x["sym"] == r["sym"] for x in a) for r in a), 2)
        used = {S.sid(r["day"], r["sym"]) for r in a}
        self.assertFalse(used & {S.sid(r["day"], r["sym"]) for r in S.draw(rs, 12, 8, used)})
        flip = [dict(r, r={"second": -1}) for r in rs]                           # 輸贏不影響抽到誰
        self.assertEqual([(r["day"], r["sym"]) for r in S.draw(flip, 12, 7)], [(r["day"], r["sym"]) for r in a])


class TestRules(unittest.TestCase):
    def v(self, close, z, ty="碰回區間"):
        return {"i": 2, "d": [[0, 100, 101, 99, 100, 1], [1, 100, 104, 100, 101, 1], [2, 101, 102, close - .5, close, 1], [3, 1, 999, 1, 1, 1]],
                "z": z, "pc": 100, "k": [[99, 100, 98, 100, 1]], "st": 104.5, "ty": ty, "chg": .05, "gap": 0}

    def test_feats(self):
        f = R.feats(self.v(100, [[99, 100.5, 5, 0], [100.8, 102, 5, 0]]))
        self.assertTrue(f["in"] and f["pair"])
        self.assertAlmostEqual(f["off"], .04)                                     # 訊號之後那根的 999 不能偷看
        self.assertAlmostEqual(f["ush"], .75)
        g = self.v(100, [[95, 97, 5, 0], [101, 102, 5, 0]])
        self.assertFalse(R.feats(g)["in"] or R.feats(g)["pair"])
        self.assertTrue(R.yours(g, R.feats(g)))

    def test_stat(self):
        n, m, t, w = R.stat([(1, .02), (1, .02), (2, -.01), (3, .01)])
        self.assertEqual((n, w), (4, .75))
        self.assertAlmostEqual(m, .01)
        self.assertAlmostEqual(R.diff_t([(1, .02), (2, .04)], [(1, .01), (2, .01)])[0], .02)


class TestBatch2(unittest.TestCase):
    def v(self, last, pre=None, day_hi=104):
        k = [[100, 101, 99, 100, 1]] * 69 + [[100, 106, 100, 105, 1]]            # 前一天突破 20 天高、漲 5%
        return {"i": 2, "d": [[0, 103, day_hi, 102, 103, 1], [1, 103, 103, 101, 102, 1], [2, 102, 102, last - .5, last, 1], [3, 1, 999, 1, 1, 1]],
                "z": [[102.5, 103, 5, 0], [101, 101.5, 5, 0]], "pc": 105, "k": k, "st": 104.5, "ty": "碰回區間", "chg": .05, "gap": -.02, "m0": .01,
                "pre": pre or [110 - i * .1 for i in range(45)]}

    def test_feats(self):
        f = Q.feats(self.v(100))
        self.assertTrue(f["below5"] and f["bear5"] and f["nbear"] == 3)           # 昨天一路往下，今天前 3 根都是空頭排列
        self.assertTrue(f["fake"] and f["high20"])                               # 昨天收過 101、現在跌回 100
        self.assertEqual(f["passed"], 2)                                          # 訊號之後那根的 999 不能偷看
        self.assertAlmostEqual(f["pull"], 104 / 103 - 1)
        self.assertAlmostEqual(f["vsm"], -.03)
        self.assertAlmostEqual(f["give"], (5 / 105) / .05)
        self.assertTrue(Q.yours(self.v(100), f))

    def test_above(self):
        v = self.v(103.9, [90 + i * .2 for i in range(45)])
        f = Q.feats(v)
        self.assertTrue(f["bull5"] and not f["below5"] and f["nbear"] == 0)
        self.assertFalse(Q.yours(v, f))

    def test_files(self):
        V = Q.reviews2()
        self.assertEqual(len(V), 60)
        self.assertFalse(set(V) & set(R.reviews()))
        self.assertEqual(sum(Q.first(r)["d"] == "go" for r in V.values()), 32)


class TestBatch3(unittest.TestCase):
    def v(self, last, sym="1.TW", chg=.04, why="time"):
        return {"i": 0, "d": [[0, 100, 101, 99, last, 1], [1, 100, 101, 98, 99, 1], [2, 99, 103, 90, 102, 1], [3, 1, 1, 1, 1, 1]], "k": [[100, 102.5, 97.5, 100, 1]] * 20,
                "pre": [100] * 45, "e": 1, "x": 2, "px": 100, "why": why, "sym": sym, "chg": chg}

    def test_place(self):
        self.assertAlmostEqual(T3.dist(self.v(102)), (102 / (39 * 100 + 102) * 40 - 1) / .05)
        self.assertEqual([T3.place(self.v(x)) for x in (97, 100, 103)], [0, 1, 2])

    def test_drop(self):
        self.assertAlmostEqual(T3.drop(self.v(100)), .10)                         # 出場之後那根的 1 不算
        self.assertAlmostEqual(T3.drop(self.v(100, why="stop")), .02)             # 停損那根不算

    def test_draw(self):
        D = {f"{i:03d}": self.v((97, 100, 103)[i % 3], f"{i // 2}.TW", (.04, .07, .1)[i // 3 % 3]) for i in range(180)}
        used = {f"{i:03d}" for i in range(20)}
        a = T3.draw(D, 7, used)
        self.assertEqual((len(a), len(set(a)), set(a) & used), (60, 60, set()))
        self.assertEqual([sum(T3.place(D[k]) == g for k in a) for g in range(3)], [20, 20, 20])
        self.assertEqual(a, T3.draw(D, 7, used))
        self.assertGreater(len({T3.place(D[k]) for k in a[:12]}), 1)              # 三種位置混著出


if __name__ == "__main__":
    unittest.main()
