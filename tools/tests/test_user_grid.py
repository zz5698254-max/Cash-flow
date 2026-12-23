import csv
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import user_grid_check as U  # noqa: E402


class TestUserGrid(unittest.TestCase):
    def test_csv_lines_on_grid(self):
        with open(f"{U.ROOT}/knowledge/user_grids.csv", encoding="utf-8") as f:
            for g in csv.DictReader(f):
                s, a = float(g["step"]), float(g["anchor"])
                for x in map(float, g["lines_shown"].split()):
                    self.assertLessEqual(abs((x - a) / s - round((x - a) / s)), .04, (g["symbol"], x))

    def test_ranks(self):
        r = random.Random(1)
        ps = [100 + 8 * r.randrange(10) + r.gauss(0, .3) for _ in range(300)]
        self.assertGreater(U.phase_rank(ps, 8, 100)[1], .9)
        self.assertLess(U.phase_rank(ps, 8, 104)[1], .6)
        self.assertGreater(U.step_rank(ps, 8), .8)


if __name__ == "__main__":
    unittest.main()
