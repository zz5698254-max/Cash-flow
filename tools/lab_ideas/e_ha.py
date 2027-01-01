"""平均 K 線連紅 5 根以上後第一根翻黑，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "平均 K 線連紅 5 根以上後第一根翻黑，放空", "why": "趨勢轉折", "from": "平均 K 線"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if (lambda h: h[-1] < 0 and all(v > 0 for v in h[-6:-1]))([(q[1] + q[2] + q[3] + q[4]) / 4 - (z[1] + z[4]) / 2 for z, q in zip(I.tail(c, 7), I.tail(c, 7)[1:])]) else None
