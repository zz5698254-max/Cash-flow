"""09:15 空：今天族群最強、領先族群平均 ≥2%"""
import lab_group as G
import lab_ind as I

I.need("d3a65e4e")
G.need("9e4d0d14")
META = {"name": "09:15 空：今天族群最強、領先族群平均 ≥2%", "why": "一檔自己跑掉、族群沒有跟，容易被拉回來", "from": "使用者 2027-01-02 說的族群強弱；A 樣本掃描（lab_group_scan）找到條件，A 的成績不算數，看 B"}


def entry(c):
    if c.i != 2 or not c.pc <= I.px(c) <= c.pc * I.NEAR:
        return None
    f = G.at(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if f and f["above"] == 0 and f["rel"] >= .02 else None
