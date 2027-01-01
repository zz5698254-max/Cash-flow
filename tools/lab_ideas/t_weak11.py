"""11:00 放空：離今高 ≥3.5%、跌破均價、振幅 ≥5%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "11:00 放空：離今高 ≥3.5%、跌破均價、振幅 ≥5%", "why": "早上失敗後，中午前還站不回均價", "from": "指標掃描（A 樣本找到，A 的成績不算數，看 B）"}


def entry(c):
    if c.i != 23 or not I.safe(c):
        return None
    p, b, A = I.px(c), c.bars, I.adr(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if A >= .05 and p <= I.high(c) * .965 and p < I.vwap(b) else None
