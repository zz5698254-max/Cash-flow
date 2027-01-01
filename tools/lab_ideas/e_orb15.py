"""跌破前 15 分低點，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "跌破前 15 分低點，放空", "why": "開盤區間往下選", "from": "開盤區間"}


def entry(c):
    if not 3 <= c.i <= 17 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if b[0][0] == 0 and p < min(q[3] for q in b if q[0] < 3) and b[-2][4] >= min(q[3] for q in b if q[0] < 3) else None
