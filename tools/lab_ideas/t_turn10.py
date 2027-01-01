"""10:00 放空：週轉率 ≥20%、離今高 ≥2%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "10:00 放空：週轉率 ≥20%、離今高 ≥2%", "why": "熱門股衝高後退潮", "from": "指標掃描（A 樣本找到，A 的成績不算數，看 B）"}


def entry(c):
    if c.i != 11 or not I.safe(c):
        return None
    p, b, A = I.px(c), c.bars, I.adr(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if c.turn >= .2 and p <= I.high(c) * .98 else None
