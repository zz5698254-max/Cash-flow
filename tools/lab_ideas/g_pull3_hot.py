"""拉高出貨＋族群：昨天族群平均 ≥4%、跳空 <2%、盤中拉到 +3% 後吐 2% 就空"""
import lab_group as G
import lab_ind as I

I.need("d3a65e4e")
G.need("9e4d0d14")
META = {"name": "拉高出貨＋族群：昨天族群平均 ≥4%、跳空 <2%、盤中拉到 +3% 後吐 2% 就空", "why": "昨天族群整群噴過，今天再拉是給昨天的人下車", "from": "使用者 2027-01-02 說的已漲 3／5／7%、主力拉高出貨；A 樣本掃描，看 B"}


def entry(c):
    b = c.bars
    if c.i > 23 or not I.safe(c) or b[0][1] >= c.pc * 1.02 or not any(q[4] >= c.pc * 1.03 for q in b[:-1]) or I.px(c) > I.high(c) - .02 * c.pc:
        return None
    y = G.yday(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if y and y["mean"] >= .04 else None
