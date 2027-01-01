"""昨天 10:00～13:20 是跌的，今天 10:00 放空（同一時段的方向會重複）。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "昨天 10 點後跌 ≥1% 的，今天 10:00 放空",
        "why": "文獻發現同一檔股票、每天同一時段的報酬方向會重複，因為大戶把單子拆好幾天、每天差不多時間下。昨天大漲 3% 以上、10 點以後卻一路在賣的，今天同一時段可能還在賣。對照是 10:00 什麼都不看就空、以及昨天收在下半部的 o_weakclose（A +0.24%），要明顯比 +0.35% 好",
        "from": "論文 Heston, Korajczyk & Sadka (2010) Intraday Patterns in the Cross-section of Stock Returns"}


def entry(c):
    if c.i != 11 or not I.safe(c):
        return None
    a = [q[4] for q in c.y if q[0] <= 11]
    p = I.px(c)
    return I.short(c, p * (1 + I.adr(c) / 2)) if a and c.pc / a[-1] - 1 <= -.01 else None
