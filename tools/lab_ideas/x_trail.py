"""振幅 ≥6% 開盤空，從最低點反彈半個平常振幅就出。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "振幅 ≥6% 開盤空，從最低點反彈半個平常振幅就出", "why": "保住獲利", "from": "出場方式"}


def entry(c):
    if c.i != 0 or not I.safe(c) or I.adr(c) < .06:
        return None
    return I.short(c, 9e9)


def manage(c, p):
    lo = min(q[3] for q in c.bars if q[0] >= p['i'])
    return lo < p['px'] and c.bars[-1][4] > lo * (1 + I.adr(c) / 2)
