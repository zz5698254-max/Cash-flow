"""10:00 放空：振幅 ≥6%、在今天低檔 30%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "10:00 放空：振幅 ≥6%、在今天低檔 30%", "why": "波動大又弱勢，往低點走", "from": "指標掃描（A 樣本找到，A 的成績不算數，看 B）"}


def entry(c):
    if c.i != 11 or not I.safe(c):
        return None
    p, b, A = I.px(c), c.bars, I.adr(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if A >= .06 and p <= I.low(c) + .3 * (I.high(c) - I.low(c)) else None
