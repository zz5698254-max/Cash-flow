import collections
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import review_batch3_study as Y  # noqa: E402
import review_batch4 as F  # noqa: E402
import sample_review as S  # noqa: E402


class TestBatch4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(S.OUT, encoding="utf-8") as f:
            cls.rows = json.load(f)
        with open(F.COACH, encoding="utf-8") as f:
            cls.coach = json.load(f)
        cls.new = [r for r in cls.rows if r["b"] == 4]

    def test_samples(self):
        self.assertEqual(collections.Counter(r["b"] for r in self.rows), {1: 60, 2: 60, 3: 60, 4: 60})
        self.assertEqual(len({r["id"] for r in self.rows}), 240)
        self.assertLessEqual(max(collections.Counter(r["code"] for r in self.new).values()), 2)
        with open(F.U.OUT, encoding="utf-8") as f:
            ex = {(r["day"], r["code"]) for r in json.load(f)["rows"]}
        self.assertFalse(ex & {(r["day"], r["code"]) for r in self.new})

    def test_all_from_the_best_group(self):
        for r in self.new:
            cl = (r["w"] + [b[4] for b in r["y"]] + [b[4] for b in r["d"][:r["i"] + 1]])[-40:]
            rng = sum((k[1] - k[2]) / k[3] for k in r["k"][-20:]) / 20
            self.assertGreater((cl[-1] / (sum(cl) / 40) - 1) / rng, .1 - 1e-3, r["id"])
            self.assertGreaterEqual(r["sz"][1], r["pc"], r["id"])
            self.assertLessEqual(r["st"], r["pc"] * 1.1 + 1e-6, r["id"])
            self.assertIn(r["sz"], [z[:2] for z in r["z"]])

    def test_coach(self):
        c = self.coach
        self.assertEqual([len(c["rules"]), [r["t"] for r in c["rules"]]], [len(F.RULES), [r["t"] for r in c["best"]["rules"]]])
        self.assertEqual(sum(k in c["hit"] for k in (r["id"] for r in self.new)), 60)
        for r in self.new:
            for i in c["hit"][r["id"]]:
                self.assertTrue(50 <= c["best"]["rules"][i]["n"] <= c["best"]["all"]["n"] - 50)

    def test_draw(self):
        D = {str(i): {"sym": f"{i // 5}"} for i in range(50)}
        a = F.draw(D, sorted(D), 12, 1)
        self.assertEqual(a, F.draw(D, sorted(D), 12, 1))
        self.assertLessEqual(max(collections.Counter(D[k]["sym"] for k in a).values()), 2)

    def test_page_keeps_reasons_used_twice(self):
        with open(os.path.join(os.path.dirname(S.OUT), "index.html"), encoding="utf-8") as f:
            t = f.read()
        self.assertIn("KEEP = 2;", t)
        self.assertEqual(t.count("c[1] >= KEEP"), 1)

    def test_last_six_are_apart(self):
        with open(Y.REV3, encoding="utf-8") as f:
            v = json.load(f)
        self.assertEqual([len(v), sum(r["at"] >= Y.LATE for r in v)], [60, 6])


if __name__ == "__main__":
    unittest.main()
