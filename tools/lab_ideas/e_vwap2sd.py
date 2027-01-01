"""高過均價 2 個標準差後第一根黑 K，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "高過均價 2 個標準差後第一根黑 K，放空", "why": "偏離平均成本太遠", "from": "均價"}


def entry(c):
    if not 5 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if (lambda v: b[-2][4] > v + 2 * I.sd([(q[2] + q[3] + q[4]) / 3 for q in b]) and p < b[-1][1])(I.vwap(b)) else None
