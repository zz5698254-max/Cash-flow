"""昨漲不到 3% 的熱門股，09:30 低於均價、振幅 ≥5%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "昨漲不到 3% 的熱門股，09:30 低於均價、振幅 ≥5%", "why": "早盤轉弱", "from": "換一群股票（現行不做的）"}


def entry(c):
    if not 5 <= c.i <= 5 or c.chg >= .03 or not c.pc <= I.px(c) <= c.pc * I.NEAR:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if I.adr(c) >= .05 and p < I.vwap(b) else None
