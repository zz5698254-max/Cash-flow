"""09:05 放空：昨天最後一盤的量占全天 8% 以上、沒收漲停。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "09:05 放空：昨天最後一盤爆量（占全天 ≥8%）",
        "why": "當沖空單收盤前一定要補，收盤價是被迫買進推上去的，不是有人想抱；隔天這種買盤不見了，價格應該吐回來。對照是昨天沒收漲停的 o_ynolock（A +0.33%），要明顯比它好",
        "from": "收盤集合競價買賣壓力隔天反轉的公開研究"}


def entry(c):
    if c.i != 0 or not I.safe(c) or c.chg >= .095 or c.y[-1][0] < 53:
        return None
    return I.short(c, c.pc * I.CAP) if c.y[-1][5] >= .08 * sum(q[5] for q in c.y) else None
