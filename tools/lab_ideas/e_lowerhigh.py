"""高點一次比一次低（三段各 4 根）又破前段低，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "高點一次比一次低（三段各 4 根）又破前段低，放空", "why": "下降結構成形", "from": "型態"}


def entry(c):
    if not 11 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if len(b) >= 12 and max(q[2] for q in b[-4:]) < max(q[2] for q in b[-8:-4]) < max(q[2] for q in b[-12:-8]) and p < min(q[3] for q in b[-8:-4]) else None
