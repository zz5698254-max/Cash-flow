import calendar
import datetime as dt
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import fut_sweep_study as F  # noqa: E402


def ts(*a):
    return calendar.timegm(dt.datetime(*a).timetuple())


def fake(days=40, seed=1):
    R, p, out, d = random.Random(seed), 20000., [], dt.date(2022, 1, 3)
    while days:
        if d.weekday() < 5:
            days -= 1
            for s, n in (((8, 45), 300), ((15, 0), 840)):
                t0 = ts(d.year, d.month, d.day, *s)
                for k in range(n):
                    o = p
                    p += R.gauss(0, 4)
                    out.append([t0 + 60 * k, o, max(o, p) + 1, min(o, p) - 1, p, 5.])
        d += dt.timedelta(1)
    return out


class TestFutSweep(unittest.TestCase):
    def test_slot(self):
        self.assertEqual(F.slot(ts(2026, 5, 18, 8, 45)), (dt.date(2026, 5, 18), "日盤", 0))
        self.assertEqual(F.slot(ts(2026, 5, 18, 13, 44)), (dt.date(2026, 5, 18), "日盤", 59))
        self.assertEqual(F.slot(ts(2026, 5, 18, 15, 0)), (dt.date(2026, 5, 18), "夜盤", 0))
        self.assertEqual(F.slot(ts(2026, 5, 23, 4, 59)), (dt.date(2026, 5, 22), "夜盤", 167))      # 週六凌晨算週五夜盤
        self.assertIsNone(F.slot(ts(2026, 5, 18, 14, 0)))

    def test_settle(self):
        D = [dt.date(2026, 5, 1) + dt.timedelta(k) for k in range(31)]
        D = [d for d in D if d.weekday() < 5]
        self.assertEqual(F.settle(D), {dt.date(2026, 5, 20)})
        self.assertEqual(F.settle([d for d in D if d != dt.date(2026, 5, 20)]), {dt.date(2026, 5, 21)})

    def test_play(self):
        b = [(0, 100, 101, 99, 100, 1), (1, 100, 102, 99.5, 101, 1), (2, 101, 105, 98, 104, 1), (3, 97, 98, 96, 97, 1)]
        self.assertEqual(F.play(b, 0, 1, 98.5, 104, 58), ((98.5 - 100) / 100, "停損", 100))          # 同一根碰到兩邊算停損
        self.assertEqual(F.play(b, 0, 1, 97.5, 104, 58)[:2], (.04, "目標"))
        self.assertEqual(F.play(b, 0, 1, 97.5, None, 58)[:2], ((97 - 100) / 100, "停損"))             # 跳空開在停損外，照開盤價
        self.assertEqual(F.play(b, 0, -1, 106, None, 2)[:2], (-.04, "收盤"))
        self.assertIsNone(F.play(b, 0, 1, 100.5, None, 58))

    def test_sessions_jobs_and_mirror(self):
        rows = fake()
        S = F.sessions(rows)
        self.assertEqual([k for _, k, _ in S[:4]], ["日盤", "夜盤", "日盤", "夜盤"])
        self.assertEqual([len(b) for _, _, b in S[:2]], [60, 168])
        J = F.jobs(S)
        st = F.settle([d for d, k, _ in S if k == "日盤"])
        self.assertTrue(all(d not in st for d, _, _, _ in J))
        D = sorted({d for d, _, _ in S})
        nxt = {a: b for a, b in zip(D, D[1:])}
        self.assertFalse({(nxt[d], "日盤") for d in st if d in nxt} & {(d, k) for d, k, _, _ in J})
        flip = [[t, 40000 - o, 40000 - lo, 40000 - h, 40000 - c, v] for t, o, h, lo, c, v in rows]
        a = [v for j in J for v in F.one(j)]
        b = [v for j in F.jobs(F.sessions(flip)) for v in F.one(j)]
        key = lambda v, s: (v["day"], v["ses"], v["side"] * s, v["kind"], v["step"], v["i"])          # noqa: E731
        self.assertEqual(sorted(key(v, 1) for v in a), sorted(key(v, -1) for v in b))                # 上下顛倒，多空互換
        self.assertTrue(a)

    def test_random_walk_has_no_edge(self):
        J = F.jobs(F.sessions(fake(70, 5)))
        X = [v for j in J for v in F.one(j)]
        C = F.cells(F.control(X, J))
        for k, x in F.cells(X).items():
            self.assertFalse(F.passed(x.get("A", []), C.get(k, {}).get("A", []), "A")[0])

    def test_passed_can_pass(self):
        R, D = random.Random(2), [dt.date(2021, 1, 1) + dt.timedelta(k) for k in range(400)]
        good, bad = ([(d, R.gauss(m, .004), m, "收盤") for d in D] for m in (.0015, -.0002))
        self.assertTrue(F.passed(good, bad, "A")[0])
        self.assertFalse(F.passed(bad, good, "A")[0])
        self.assertFalse(F.passed(good[:150], bad, "A")[0])                      # A 不到 200 筆


if __name__ == "__main__":
    unittest.main()
