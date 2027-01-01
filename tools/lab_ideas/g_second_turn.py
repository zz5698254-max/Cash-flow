"""族群第二弱＋族群轉弱（離開盤、近 30 分都往下）才空"""
import lab_group as G
import lab_ind as I

I.need("d3a65e4e")
G.need("9e4d0d14")
META = {"name": "族群第二弱＋族群轉弱（離開盤、近 30 分都往下）才空", "why": "族群整體在退潮，挑還沒跌完的那檔", "from": "使用者 2027-01-02 聽到的打法，加上族群方向當主判斷"}


def entry(c):
    if not 2 <= c.i <= 17 or not c.pc <= I.px(c) <= c.pc * I.NEAR:
        return None
    f = G.at(c)
    p = I.px(c)
    return I.short(c, p * (1 + I.adr(c) / 2)) if f and f["n"] >= 4 and f["below"] <= 2 and f["fromopen"] < 0 and f["last6"] < 0 and p < I.vwap(c.bars) else None
