"""09:05 空：昨天全市場不到一半上漲、自己漲 ≥3%，一檔占比 ≤0.2%"""
import lab_ind as I
import lab_mkt as K

I.need("d3a65e4e")
K.need("329c2bec")
META = {"name": "09:05 空：昨天全市場不到一半上漲、自己漲 ≥3%，一檔占比 ≤0.2%", "why": "大盤多數跌、它卻大漲，買的是短線資金；隔天沒有大盤撐，早盤先被倒", "from": "查族群效果時發現的（A 樣本）：昨天越冷清、隔天越好空；切點用最自然的一半，沒有挑"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    k, p = K.yday(c), I.px(c)
    return I.short(c, 9e9) if k and k["up"] < .5 and I.tickp(p) <= .002 else None
