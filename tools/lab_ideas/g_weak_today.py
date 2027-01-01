"""09:05 空：週轉率 ≥10%、今天族群平均漲不到 1%"""
import lab_group as G
import lab_ind as I

I.need("d3a65e4e")
G.need("9e4d0d14")
META = {"name": "09:05 空：週轉率 ≥10%、今天族群平均漲不到 1%", "why": "昨天的熱門股今天族群沒有跟上，沒有新的買盤接", "from": "使用者 2027-01-02 說的族群強弱；A 樣本掃描（lab_group_scan）找到條件，A 的成績不算數，看 B"}


def entry(c):
    if c.i != 0 or not c.pc <= I.px(c) <= c.pc * I.NEAR or c.turn < .10:
        return None
    f = G.at(c)
    return I.short(c, 9e9) if f and f["mean"] < .01 else None
