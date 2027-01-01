"""跌破均價後反彈碰均價收不過，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "跌破均價後反彈碰均價收不過，放空", "why": "均價從支撐變反壓", "from": "均價"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if len(b) > 4 and b[-1][2] >= I.vwap(b) > p and all(q[4] < I.vwap(b) for q in b[-3:-1]) and p < b[-1][1] else None
