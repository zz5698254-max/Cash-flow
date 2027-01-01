"""10:00 放空：MACD 柱 < −0.1%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "10:00 放空：MACD 柱 < −0.1%", "why": "動能轉負", "from": "指標掃描（A 樣本找到，A 的成績不算數，看 B）"}


def entry(c):
    if c.i != 11 or not I.safe(c):
        return None
    p, b, A = I.px(c), c.bars, I.adr(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if I.macd(I.closes(c))[1] < -.001 else None
