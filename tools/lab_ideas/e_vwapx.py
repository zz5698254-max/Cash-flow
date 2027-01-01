"""第一次收破均價（10:30 以前），放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "第一次收破均價（10:30 以前），放空", "why": "早上買的人平均開始賠", "from": "均價"}


def entry(c):
    if not 3 <= c.i <= 17 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if b[-2][4] >= I.vwap(b[:-1]) and p < I.vwap(b) else None
