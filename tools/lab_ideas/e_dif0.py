"""MACD 的 DIF 跌破 0，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "MACD 的 DIF 跌破 0，放空", "why": "中期動能翻空", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    x = I.closes(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if I.macd(x[:-1])[0] >= 0 > I.macd(x)[0] else None
