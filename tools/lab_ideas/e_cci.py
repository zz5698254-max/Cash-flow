"""CCI 從 +100 以上掉到 0 以下，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "CCI 從 +100 以上掉到 0 以下，放空", "why": "順勢指標轉弱", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    x = I.closes(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if I.cci(c) < 0 and p < b[-2][4] and max(q[4] for q in b[-7:]) > I.mean(x[-20:]) * 1.01 else None
