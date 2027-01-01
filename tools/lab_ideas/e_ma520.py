"""5 均跌破 20 均，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "5 均跌破 20 均，放空", "why": "短均線死亡交叉", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    x = I.closes(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if I.mean(x[-6:-1]) >= I.mean(x[-21:-1]) and I.mean(x[-5:]) < I.mean(x[-20:]) else None
