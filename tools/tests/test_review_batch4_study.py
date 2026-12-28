import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import review_batch4_study as W  # noqa: E402

K = [[100, 105, 95, 100, 1]] * 20                                                # 日振幅 10%：0.3 個＝3 元、0.05 個＝0.5 元


def case(hl: list, zone=(103, 104), **kw) -> dict:
    return {"d": [[i, h, h, lo, lo, 1] for i, (h, lo) in enumerate(hl)], "i": len(hl) - 1, "k": K, "pc": 100, "zone": zone, **kw}


class TestConditions(unittest.TestCase):
    def test_u_turn(self):
        self.assertTrue(W.u_turn(case([(103, 101), (101, 99), (100, 98), (101, 99), (103, 101)])))
        self.assertFalse(W.u_turn(case([(103, 101), (102, 101), (102, 100.5), (102, 101), (103, 101)])))      # 跌不夠深
        self.assertFalse(W.u_turn(case([(103, 101), (101, 98), (103, 100)])))                                  # 太快
        self.assertFalse(W.u_turn(case([(103, 101), (101, 98), (100, 98), (101, 99), (102.9, 101)])))          # 沒回到高點
        self.assertFalse(W.u_turn(case([(100, 99), (101, 98), (102, 99), (103, 100), (104, 101)])))            # 一路往上

    def test_twin_and_stick(self):
        self.assertTrue(W.twin(case([(103.4, 101), (103, 101)])))
        self.assertFalse(W.twin(case([(103.6, 101), (103, 101)])))
        self.assertFalse(W.twin(case([(102.9, 101), (103, 101)])))
        self.assertTrue(W.stick(case([(102.5, 101)] * 4 + [(100, 99)] * 2)))
        self.assertFalse(W.stick(case([(102.5, 101)] * 3 + [(100, 99)] * 3)))

    def test_play(self):
        v = {"d": [[0, 100, 101, 99, 100, 1], [1, 100, 101, 98, 99, 1], [2, 104, 105, 99, 100, 1]] + [[52, 95, 96, 94, 95, 1], [53, 90, 90, 90, 90, 1]]}
        self.assertEqual(W.play(v, 0, 103)[1], True)
        self.assertLess(W.play(v, 0, 103)[0], -.04)                              # 跳過停損：用開盤 104
        r, stopped = W.play(v, 0, 110)
        self.assertEqual((round(r, 3), stopped), (.048, False))                  # 13:20 那根收 95，之後的不看

    def test_answers_are_complete(self):
        with open(W.REV4, encoding="utf-8") as f:
            v = json.load(f)
        with open(W.S.OUT, encoding="utf-8") as f:
            ids = {r["id"] for r in json.load(f) if r["b"] == 4}
        self.assertEqual((len(v), {r["id"] for r in v}), (60, ids))


if __name__ == "__main__":
    unittest.main()
