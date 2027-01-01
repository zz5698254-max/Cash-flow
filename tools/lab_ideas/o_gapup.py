"""09:05 放空：開高 ≥2.5%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：開高 ≥2.5%", "why": "隔夜買的人開盤獲利了結", "from": "開盤跳空回補"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    return I.short(c, 9e9) if c.bars[0][1] / c.pc - 1 >= .025 else None
