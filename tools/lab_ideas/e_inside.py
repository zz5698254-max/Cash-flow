"""創今高後孕線，跌破母線低點，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "創今高後孕線，跌破母線低點，放空", "why": "停頓後選下", "from": "K 線型態"}


def entry(c):
    if not 2 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if b[-3][2] >= I.high(c) - 1e-9 and b[-2][2] <= b[-3][2] and b[-2][3] >= b[-3][3] and p < b[-3][3] else None
