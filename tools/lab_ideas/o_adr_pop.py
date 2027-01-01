"""09:05 放空：振幅 ≥6%、第一根漲 ≥1%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：振幅 ≥6%、第一根漲 ≥1%", "why": "波動大又先衝一段，回的空間最大", "from": "指標掃描（A 樣本找到，A 的成績不算數，看 B）"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if I.adr(c) >= .06 and c.bars[0][4] / c.bars[0][1] - 1 >= .01 else None
