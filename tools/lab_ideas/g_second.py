"""族群第二弱：09:15～10:30 跌破均價就空"""
import lab_group as G
import lab_ind as I

I.need("d3a65e4e")
G.need("9e4d0d14")
META = {"name": "族群第二弱：09:15～10:30 跌破均價就空", "why": "同族群漲的時候跟不上，是資金不要的；最弱的已經跌掉，第二弱還有空間", "from": "使用者 2027-01-02 聽到的打法，照字面做"}


def entry(c):
    if not 2 <= c.i <= 17 or not c.pc <= I.px(c) <= c.pc * I.NEAR:
        return None
    f = G.at(c)
    p = I.px(c)
    return I.short(c, p * (1 + I.adr(c) / 2)) if f and f["n"] >= 4 and f["below"] == 1 and p < I.vwap(c.bars) else None
