"""09:05 放空：開高 1% 以上，第一根開盤就是最高、收在最低附近。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：開高後第一根開盤就是最高、一路往下",
        "why": "隔夜想買的單子全擠在開盤那一筆，之後沒有人接；開盤價以上完全沒成交，表示買盤已經用完。和 o_pop（衝上去才空）相反。對照是開高 ≥2.5% 就空的 o_gapup（A +0.37%），要明顯比它好",
        "from": "開盤集合競價買盤用完後回落的公開研究"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    _, o, h, lo, p, _ = c.bars[-1]
    return I.short(c, c.pc * I.CAP) if o >= c.pc * 1.01 and h <= o + 1e-9 and h > lo and (p - lo) / (h - lo) <= .25 else None
