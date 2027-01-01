"""09:05 放空：15 天漲 ≥35%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：15 天漲 ≥35%", "why": "漲多的獲利盤多，開高就賣", "from": "指標掃描（A 樣本找到，A 的成績不算數，看 B）"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if c.pc / c.d[0][3] - 1 >= .35 else None
