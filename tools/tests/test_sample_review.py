import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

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


if __name__ == "__main__":
    unittest.main()
