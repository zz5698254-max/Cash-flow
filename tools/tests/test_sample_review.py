import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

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


if __name__ == "__main__":
    unittest.main()
