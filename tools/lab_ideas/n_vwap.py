"""昨漲不到 3% 的熱門股，收破均價空、振幅 ≥5%。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "昨漲不到 3% 的熱門股，收破均價空、振幅 ≥5%", "why": "反彈失敗", "from": "換一群股票（現行不做的）"}


def entry(c):
    if not 3 <= c.i <= 24 or c.chg >= .03 or not c.pc <= I.px(c) <= c.pc * I.NEAR:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if I.adr(c) >= .05 and len(b) > 2 and b[-2][4] >= I.vwap(b[:-1]) and p < I.vwap(b) else None
