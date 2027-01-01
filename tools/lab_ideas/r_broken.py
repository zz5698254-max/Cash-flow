"""09:05 放空：前天收漲停、昨天還漲 3% 以上但沒收漲停（連板斷掉）。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：前天漲停、昨天續漲但沒鎖住（斷板）",
        "why": "連續漲停斷掉那天換手最大，追漲停的人發現不會再鎖，隔天早上反彈就是出場的機會。對照是隨便空 o_blind（A +0.35%）和昨天沒收漲停的 o_ynolock（+0.33%），要明顯比它們好",
        "from": "漲停板的公開說法（斷板）"}


def entry(c):
    if c.i != 0 or not I.safe(c) or len(c.d) < 4:
        return None
    a, b = c.d[-3][3], c.d[-2]
    hit = b[3] / a - 1 >= .095 and b[3] >= b[1] * .9995
    yhi = max(q[2] for q in c.y)
    return I.short(c, c.pc * I.CAP) if hit and c.chg < .095 and c.pc < yhi * .995 else None
