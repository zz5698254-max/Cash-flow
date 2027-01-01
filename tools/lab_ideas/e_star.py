"""創今高留長上影、下一根收更低，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "創今高留長上影、下一根收更低，放空", "why": "流星", "from": "K 線型態"}


def entry(c):
    if not 2 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if len(b) > 3 and b[-2][2] >= I.high(c) - 1e-9 and I.wick(b[-2]) >= .6 and p < min(b[-2][4], b[-2][1]) else None
