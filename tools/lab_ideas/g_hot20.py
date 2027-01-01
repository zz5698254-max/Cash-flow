"""09:05 空：族群 20 日已漲 ≥15%、昨天自己不是族群最強，週轉率 ≥10%"""
import lab_group as G
import lab_ind as I

I.need("d3a65e4e")
G.need("9e4d0d14")
META = {"name": "09:05 空：族群 20 日已漲 ≥15%、昨天自己不是族群最強，週轉率 ≥10%", "why": "族群漲了一段，落後補漲的通常是最後一棒", "from": "使用者 2027-01-02 說的族群強弱；A 樣本掃描（lab_group_scan）找到條件，A 的成績不算數，看 B"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    y = G.yday(c)
    return I.short(c, 9e9) if y and y["mean20"] >= .15 and y["above"] >= 1 and c.turn >= .10 else None
