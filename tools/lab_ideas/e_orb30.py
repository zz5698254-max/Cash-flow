"""跌破前 30 分低點，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "跌破前 30 分低點，放空", "why": "開盤區間往下選", "from": "開盤區間"}


def entry(c):
    if not 6 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if p < min(q[3] for q in b if q[0] < 6) and b[-2][4] >= min(q[3] for q in b if q[0] < 6) else None
