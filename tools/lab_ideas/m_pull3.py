"""拉高出貨：昨天全市場不到一半上漲，今天拉到 +3% 後吐 2%、跌回均價以下就空（一檔占比 ≤0.2%）"""
import lab_ind as I
import lab_mkt as K

I.need("d3a65e4e")
K.need("329c2bec")
META = {"name": "拉高出貨：昨天全市場不到一半上漲，今天拉到 +3% 後吐 2%、跌回均價以下就空（一檔占比 ≤0.2%）", "why": "大盤沒有撐、熱門股早盤再拉一次，拉不住又跌回均價下面，是拿來倒貨的",
        "from": "使用者 2027-01-02 說的已漲 3／5／7%、主力拉高出貨；A 樣本掃描配昨天大盤冷熱，A 的成績不算數，看 B"}


def entry(c):
    b, p = c.bars, I.px(c)
    if c.i > 23 or not I.safe(c) or not any(q[4] >= c.pc * 1.03 for q in b[:-1]) or p > I.high(c) - .02 * c.pc or p >= I.vwap(b) or I.tickp(p) > .002:
        return None
    k = K.yday(c)
    return I.short(c, p * (1 + I.adr(c) / 2)) if k and k["up"] < .5 else None
