"""連三黑、每根收更低，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "連三黑、每根收更低，放空", "why": "賣壓連續", "from": "K 線型態"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if all(q[4] < q[1] for q in b[-3:]) and b[-1][4] < b[-2][4] < b[-3][4] else None
