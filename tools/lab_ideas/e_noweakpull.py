"""衝高 ≥3% 後 30 分鐘沒再創高、收破最近 6 根低，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "衝高 ≥3% 後 30 分鐘沒再創高、收破最近 6 根低，放空", "why": "追價斷掉", "from": "動能耗盡"}


def entry(c):
    if not 7 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if I.high(c) >= b[0][1] * 1.03 and max(q[2] for q in b[-6:]) < I.high(c) and p < min(q[3] for q in b[-7:-1]) else None
