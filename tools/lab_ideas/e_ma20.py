"""收盤跌破 20 均、20 均還往上，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "收盤跌破 20 均、20 均還往上，放空", "why": "第一次跌破短期平均成本", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    x = I.closes(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if x[-2] >= I.mean(x[-21:-1]) and p < I.mean(x[-20:]) and I.mean(x[-20:]) > I.mean(x[-25:-5]) else None
