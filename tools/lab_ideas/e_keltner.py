"""收在 20 均 + 2 倍 ATR 以上後第一根黑 K，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "收在 20 均 + 2 倍 ATR 以上後第一根黑 K，放空", "why": "離均線的距離用波動量", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    x = I.closes(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if b[-2][4] > I.mean(x[-21:-1]) + 2 * I.mean(q[2] - q[3] for q in I.tail(c, 15)[:-1]) and p < b[-1][1] else None
