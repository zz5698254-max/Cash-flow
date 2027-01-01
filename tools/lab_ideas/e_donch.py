"""跌破最近 20 根低點，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "跌破最近 20 根低點，放空", "why": "通道突破（海龜）的空方版", "from": "通道突破"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if p < min(q[3] for q in I.tail(c, 21)[:-1]) else None
