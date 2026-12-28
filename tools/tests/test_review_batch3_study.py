import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import list_age_study as A  # noqa: E402
import review_batch3_study as Y  # noqa: E402
import sample_review as S  # noqa: E402


class TestBatch3Study(unittest.TestCase):
    def test_answers_are_batch3(self):
        with open(Y.REV3, encoding="utf-8") as f:
            v = json.load(f)
        with open(S.OUT, encoding="utf-8") as f:
            b = {r["id"]: r["b"] for r in json.load(f)}
        self.assertTrue(all(b[r["id"]] == 3 and r["d"] in ("go", "maybe", "skip") and r["room"] in (1, 2, 3) for r in v))

    def test_within(self):
        c, _ = Y.within([1, 2, 3, 4, 1, 2, 3, 4], [1, 2, 4, 3, 11, 12, 13, 14], [0] * 4 + [1] * 4)
        self.assertTrue(.8 < c < 1)

    def test_cover(self):
        """100 空，均線在 98：碰到就補在 98；停損那根先算停損；沒碰到維持原本的結果。"""
        bar = lambda o, h, l, c: (0, o, h, l, c, 1)                              # noqa: E731
        v = {"pre": [98.] * 45, "d": [bar(100, 100, 100, 100), bar(100, 100, 97, 99), bar(99, 99, 96, 96)], "e": 1, "x": 2, "why": "time", "px": 100., "ex": 96., "ret": .04 - .00435}
        self.assertAlmostEqual(Y.cover(v, 40), A.cheap(v["ret"] - (98.05 - 96) / 100), 4)
        self.assertAlmostEqual(Y.cover({**v, "pre": [90.] * 45}, 40), A.cheap(v["ret"]))
        s = {**v, "e": 1, "x": 1, "why": "stop", "ex": 101., "ret": -.01 - .00435}
        self.assertAlmostEqual(Y.cover(s, 40), A.cheap(s["ret"]))


if __name__ == "__main__":
    unittest.main()
