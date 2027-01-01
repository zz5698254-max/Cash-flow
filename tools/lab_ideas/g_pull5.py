"""拉高出貨：開盤跳空 <2%、盤中拉到 +5% 後吐 1% 就空"""
import lab_group as G
import lab_ind as I

I.need("d3a65e4e")
G.need("9e4d0d14")
META = {"name": "拉高出貨：開盤跳空 <2%、盤中拉到 +5% 後吐 1% 就空", "why": "沒有跳空、盤中才硬拉的量多半是主力自己做的，拉不上去就倒給追價的", "from": "使用者 2027-01-02 說的已漲 3／5／7%、主力拉高出貨；A 樣本掃描，看 B"}


def entry(c):
    b = c.bars
    if c.i > 23 or not I.safe(c) or b[0][1] >= c.pc * 1.02 or not any(q[4] >= c.pc * 1.05 for q in b[:-1]) or I.px(c) > I.high(c) - .01 * c.pc:
        return None
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2))
