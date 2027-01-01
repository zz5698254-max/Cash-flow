"""價格創今高、RSI 比前一個高點低，黑 K，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "價格創今高、RSI 比前一個高點低，黑 K，放空", "why": "頂背離", "from": "技術指標"}


def entry(c):
    if not 8 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    x = I.closes(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if len(b) > 8 and max(q[2] for q in b[-2:]) >= I.high(c) - 1e-9 and I.rsi(x[:-1]) < max(I.rsi(x[:-k]) for k in range(4, len(b))) - 5 and p < b[-1][1] else None
