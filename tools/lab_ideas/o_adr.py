"""09:05 放空：平常日振幅 ≥6%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：平常日振幅 ≥6%", "why": "成本固定、波動大的往下一段賺得多", "from": "指標掃描（A 樣本找到，A 的成績不算數，看 B）"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if I.adr(c) >= .06 else None
