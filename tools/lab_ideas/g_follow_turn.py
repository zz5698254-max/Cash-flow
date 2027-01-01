"""09:05 空：昨天族群有漲停、自己只是跟漲，週轉率 ≥10%"""
import lab_group as G
import lab_ind as I

I.need("d3a65e4e")
G.need("9e4d0d14")
META = {"name": "09:05 空：昨天族群有漲停、自己只是跟漲，週轉率 ≥10%", "why": "跟風買盤是衝著龍頭來的，隔天龍頭不接力，跟漲的先被倒", "from": "使用者 2027-01-02 說的族群強弱；A 樣本掃描（lab_group_scan）找到條件，A 的成績不算數，看 B"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    y = G.yday(c)
    return I.short(c, 9e9) if y and y["lock"] >= 1 and c.chg < .095 and c.turn >= .10 else None
