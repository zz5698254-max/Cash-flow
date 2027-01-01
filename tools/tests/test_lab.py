import datetime as dt
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import lab  # noqa: E402


def row(bars, **k):
    return {"day": dt.date(2025, 1, 2), "sym": "9999.TW", "pc": 100., "chg": .05, "rank": 1, "turn": .1, "m0": 0., "y": [], "d": [], "pre": [], "halt": False, "no": None,
            "bars": [(i, *b, 10) for i, b in enumerate(bars)], **k}


def idea(at, out, manage=None):
    seen = []

    def entry(c):
        seen.append((c.i, len(c.bars), c.base))
        return out if c.i == at else None
    m = types.SimpleNamespace(entry=entry, seen=seen)
    if manage:
        m.manage = manage
    return m


FLAT = [(102, 102.5, 101.5, 102)] * 53


class TestLab(unittest.TestCase):
    def test_no_peek(self):
        m = idea(5, (-1, 104., None))
        t = lab.play(row(FLAT), m, (3, 104., 0))
        self.assertTrue(all(n == i + 1 for i, n, _ in m.seen))                 # 只看得到當下以前
        self.assertEqual([b is None for _, _, b in m.seen], [True] * 3 + [False] * 3)
        self.assertEqual((t["why"], t["g"]), ("time", 0))
        self.assertLess(t["r"], -.002)                                         # 有扣成本和滑價

    def test_picked_later(self):
        old, new = "x/data/raw/sj5m_old/1.TW_5m_sj.json", "x/data/raw/sj5m/1.TW_5m_sj.json"
        u, v = dt.date(2022, 1, 3), dt.date(2022, 1, 4)
        self.assertEqual([lab.picked_later(old, c, u, {u}) for c in ("-0.06", "0.02", "", "0.0295", "0.05")], [True] * 3 + [False] * 2)
        self.assertTrue(lab.picked_later(old, "0.05", v, {u}))                 # 套牢的也是附帶抓的
        self.assertFalse(lab.picked_later(new, "-0.06", u, set()))             # 2024-12 以後的整份名單都有抓

    def test_wanted(self):
        t0 = int(dt.datetime(2022, 1, 3, 1, tzinfo=dt.timezone.utc).timestamp())
        b = [lab.MD.Bar(t0 + i * 86400, 100., 101., 99., 100., 1000) for i in range(125)]
        orig = lab.ZT.trapped
        try:
            lab.ZT.trapped = lambda _: False
            self.assertEqual(len(lab.wanted(b)), 5)                            # 前 120 天不算
            lab.ZT.trapped = lambda _: True
            self.assertEqual(lab.wanted(b), set())
        finally:
            lab.ZT.trapped = orig

    def test_stop_target(self):
        B = FLAT[:8] + [(102, 105, 99, 104)] + FLAT[9:]
        self.assertEqual(lab.play(row(B), idea(5, (-1, 104., 100.)))["why"], "stop")   # 同一根都碰到，算停損
        self.assertEqual(lab.play(row(B), idea(5, (-1, 106., 100.)))["why"], "target")
        self.assertEqual(lab.play(row(B), idea(5, (1, 101., 104.)))["why"], "stop")
        gap = FLAT[:8] + [(105, 105, 104, 104)] + FLAT[9:]
        self.assertAlmostEqual(lab.play(row(gap), idea(5, (-1, 104., None)))["g"], -3 / 102)     # 跳過停損，算開盤價

    def test_cannot_trade(self):
        self.assertIsNone(lab.play(row([(99, 99.5, 98.5, 99)] * 53), idea(5, (-1, 101., None))))   # 平盤下
        self.assertIsNone(lab.play(row(FLAT, halt=True), idea(5, (-1, 104., None))))
        self.assertIsNone(lab.play(row([(110, 110, 110, 110)] * 53), idea(5, (1, 100., None))))    # 鎖漲停買不到
        self.assertIsNone(lab.play(row(FLAT), idea(45, (-1, 104., None))))                        # 太晚

    def test_stuck(self):
        B = FLAT[:20] + [(110, 110, 110, 110)] * 33
        t = lab.play(row(B, no=115.), idea(5, (-1, 104., None)))
        self.assertEqual(t["why"], "stuck")
        self.assertAlmostEqual(t["g"], -13 / 102)

    def test_manage(self):
        t = lab.play(row(FLAT), idea(5, (-1, 104., None), lambda c, p: c.i >= 10))
        self.assertEqual(t["why"], "manage")

    def test_gates(self):
        self.assertEqual([lab.gate_of(dt.date(*d)) for d in ((2020, 3, 31), (2021, 5, 3), (2023, 7, 3), (2025, 1, 2), (2025, 7, 1), (2026, 1, 2), (2027, 1, 4))], [None, "A", "B", "A", "B", "C", None])
        L = [{"hash": "x", "gate": "A", "ok": "1"}, {"hash": "y", "gate": "A", "ok": "0"}]
        self.assertIsNone(lab.allowed(L, "x", "B"))
        self.assertTrue(lab.allowed(L, "x", "A") and lab.allowed(L, "y", "B") and lab.allowed(L, "x", "C") and lab.allowed(L, "z", "B"))
        self.assertEqual(lab.need("B", 1), 2)
        self.assertGreater(lab.need("B", 50), 3)                               # 看越多次，門檻越高


if __name__ == "__main__":
    unittest.main()
