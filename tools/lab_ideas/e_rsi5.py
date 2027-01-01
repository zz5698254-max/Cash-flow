"""RSI5 從 85 以上掉破 60，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "RSI5 從 85 以上掉破 60，放空", "why": "短線衝過頭後第一個轉弱", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    x = I.closes(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if I.rsi(x[:-1], 5) >= 85 > 60 > I.rsi(x, 5) or max(I.rsi(x[:-1], 5), I.rsi(x[:-2], 5)) >= 85 and I.rsi(x, 5) < 60 else None
