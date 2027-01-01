"""今高附近黑 K 吞噬前一根紅 K，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "今高附近黑 K 吞噬前一根紅 K，放空", "why": "追高的人被一根吃掉", "from": "K 線型態"}


def entry(c):
    if not 2 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if max(b[-1][2], b[-2][2]) >= I.high(c) - 1e-9 and b[-2][4] > b[-2][1] and b[-1][4] < b[-2][1] and b[-1][1] >= b[-2][4] else None
