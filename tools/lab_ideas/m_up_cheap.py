"""09:05 空（對照）：昨天全市場一半以上上漲、自己漲 ≥3%，一檔占比 ≤0.2%"""
import lab_ind as I
import lab_mkt as K

I.need("d3a65e4e")
K.need("329c2bec")
META = {"name": "09:05 空（對照）：昨天全市場一半以上上漲、自己漲 ≥3%，一檔占比 ≤0.2%", "why": "對照組：應該明顯比 m_down_cheap 差", "from": "查族群效果時發現的（A 樣本）：昨天越冷清、隔天越好空；切點用最自然的一半，沒有挑"}


def entry(c):
    if c.i != 0 or not I.safe(c):
        return None
    k, p = K.yday(c), I.px(c)
    return I.short(c, 9e9) if k and k["up"] >= .5 and I.tickp(p) <= .002 else None
