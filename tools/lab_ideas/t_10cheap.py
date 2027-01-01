"""10:00 放空：一檔占比 ≤0.15%、跌破均價。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "10:00 放空：一檔占比 ≤0.15%、跌破均價", "why": "成本低、方向已轉弱", "from": "指標掃描（A 樣本找到，A 的成績不算數，看 B）"}


def entry(c):
    if c.i != 11 or not I.safe(c):
        return None
    p, b, A = I.px(c), c.bars, I.adr(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if I.tickp(p) <= .0015 and p < I.vwap(b) else None
