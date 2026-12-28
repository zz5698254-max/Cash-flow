import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import short_ban_study as S  # noqa: E402


def bars(*r):
    return [[i, *x, 1] for i, x in enumerate(r)]


class TestShortBan(unittest.TestCase):
    def test_periods(self):
        self.assertIsNone(S.which(dt.date(2022, 9, 30)))
        self.assertEqual(S.which(dt.date(2023, 2, 23)), 1)
        self.assertIsNone(S.which(dt.date(2023, 2, 24)))
        self.assertEqual(S.which(dt.date(2026, 11, 20)), 3)
        self.assertEqual(S.which(dt.date(2026, 12, 29)), 4)

    def test_short(self):
        b = bars((100, 101, 99, 100), (100, 100, 98, 98), (98, 99, 97, 97))
        r, stop, ex = S.short(b, 1, 100, 102)
        self.assertEqual((stop, ex), (False, 97))
        self.assertAlmostEqual(r, .03 - .000285 * 1.97 - .0015)
        self.assertEqual(S.short(b, 0, 100, 101)[1:], (True, 101))           # 進場那根也會停損
        self.assertEqual(S.short(bars((100, 100, 99, 99), (103, 104, 102, 102)), 0, 100, 102)[1:], (True, 103))   # 跳空用開盤價

    def test_rest_at_par(self):
        b = bars((99, 99.5, 98, 99), (99, 100, 98, 99), (99, 100.5, 98, 99), (99, 99, 95, 95))
        self.assertEqual(S.rest_at_par(b, 0, 100, 103)[2:], (95, 100))        # 剛好碰平盤不算成交，超過 1 檔才算
        self.assertIsNone(S.rest_at_par(b[:2], 0, 100, 103))
        self.assertEqual(S.rest_at_par(bars((101, 102, 98, 99)), 0, 100, 103)[3], 101)   # 開在平盤以上：用開盤價
        self.assertIsNone(S.rest_at_par(b, 0, 100, 100))                      # 平盤已經在停損以上：不掛
        late = [[i + 24, *x[1:]] for i, x in enumerate(b)]
        self.assertIsNone(S.rest_at_par(late, 0, 100, 103))                   # 11:00 以後不等


if __name__ == "__main__":
    unittest.main()
