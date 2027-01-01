"""RSI14 從 70 以上掉破 50，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "RSI14 從 70 以上掉破 50，放空", "why": "過熱後動能消失", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    x = I.closes(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if max(I.rsi(x[:-k]) for k in range(1, 9)) >= 70 and I.rsi(x) < 50 else None
