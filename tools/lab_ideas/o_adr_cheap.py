"""09:05 放空：振幅 ≥6% 而且一檔占比 ≤0.2%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：振幅 ≥6% 而且一檔占比 ≤0.2%", "why": "兩個降低成本比重的條件一起用", "from": "指標掃描（A 樣本找到，A 的成績不算數，看 B）"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if I.adr(c) >= .06 and I.tickp(I.px(c)) <= .002 else None
