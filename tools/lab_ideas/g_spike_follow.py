"""盤中漲到 +5% 後吐 1%、族群有更強的（≥5%）才空"""
import lab_group as G
import lab_ind as I

I.need("d3a65e4e")
G.need("9e4d0d14")
META = {"name": "盤中漲到 +5% 後吐 1%、族群有更強的（≥5%）才空", "why": "龍頭還在上面，跟漲的先拉不動，是被拿來出貨的那檔", "from": "使用者 2027-01-02 說的族群強弱；A 樣本掃描（lab_group_scan）找到條件，A 的成績不算數，看 B"}


def entry(c):
    b = c.bars
    if c.i > 23 or not c.pc <= I.px(c) <= c.pc * I.NEAR or not any(q[4] >= c.pc * 1.05 for q in b[:-1]) or I.px(c) > I.high(c) - .01 * c.pc:
        return None
    f = G.at(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if f and f["above"] >= 1 and f["top"] >= .05 else None
