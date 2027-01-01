"""10:00 空：昨天全市場不到一半上漲＋t_10cheap（一檔占比 ≤0.15%、跌破均價）"""
import lab_ind as I
import lab_mkt as K

I.need("d3a65e4e")
K.need("329c2bec")
META = {"name": "10:00 空：昨天全市場不到一半上漲＋t_10cheap（一檔占比 ≤0.15%、跌破均價）", "why": "大盤多數跌、它卻大漲，買的是短線資金；隔天沒有大盤撐，早盤先被倒；等到 10:00 跌破均價，鎖漲停的機會小", "from": "查族群效果時發現的（A 樣本）：昨天越冷清、隔天越好空；切點用最自然的一半，沒有挑"}


def entry(c):
    if c.i != 11 or not I.safe(c):
        return None
    k, p = K.yday(c), I.px(c)
    return I.short(c, p * (1 + I.adr(c) / 2)) if k and k["up"] < .5 and I.tickp(p) <= .0015 and p < I.vwap(c.bars) else None
