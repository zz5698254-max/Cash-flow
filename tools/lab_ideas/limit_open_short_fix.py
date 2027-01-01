"""碰過漲停又打開，收盤離漲停 2% 以上時放空，停損放漲停前。"""
META = {"name": "（只留昨漲 ≥3%）漲停打開放空", "why": "修正版：舊資料裡昨漲不到 3% 的是因為後來大漲才被抓進來，放空被低估，所以只留昨漲 3% 以上。原本的理由：漲停打開代表排隊買盤被吃完，鎖漲停時買到的人和等著看的人會一起賣；離漲停 2% 以上才做，避開只開一下又鎖回去的。停損放漲停前 0.5%，還沒鎖死、買得回來", "from": "漲停板開板、和現行互補"}


def entry(c):
    if c.chg < .03:
        return None
    if not 1 <= c.i <= 40:
        return None
    if max(q[2] for q in c.bars) < c.pc * 1.095 or c.bars[-1][4] > c.pc * 1.078:
        return None
    b, k = c.bars[-1], c.bars[-2]
    if k[4] <= c.pc * 1.078 and max(q[2] for q in c.bars[-7:]) < c.pc * 1.095:
        return None
    return (-1, c.pc * 1.095, None) if b[4] < b[1] else None
