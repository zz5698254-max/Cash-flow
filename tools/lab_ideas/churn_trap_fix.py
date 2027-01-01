"""昨天週轉率很高、盤中大漲卻收在當天下半部，今天反彈到昨天均價附近收黑放空。"""
META = {"name": "（只留昨漲 ≥3%）昨天爆量收弱，反彈到昨天均價放空", "why": "修正版：舊資料裡昨漲不到 3% 的是因為後來大漲才被抓進來，放空被低估，所以只留昨漲 3% 以上。原本的理由：昨天量很大又收在下半部，平均買進的人都套著；今天反彈到他們的成本（昨天均價）附近，解套賣壓最重。不用等密集區，可以補現行沒畫到區間的日子", "from": "套牢量、和現行互補"}


def entry(c):
    if c.chg < .03:
        return None
    if c.turn < .10 or not 1 <= c.i <= 24:
        return None
    hi, lo = max(q[2] for q in c.y), min(q[3] for q in c.y)
    v = sum(q[5] for q in c.y)
    if hi <= lo or not v or (c.pc - lo) / (hi - lo) > .5 or hi / lo < 1.05:
        return None
    cost = sum((q[2] + q[3] + q[4]) / 3 * q[5] for q in c.y) / v
    top = max(q[2] for q in c.bars)
    b = c.bars[-1]
    if c.bars[0][1] >= cost or top < cost * .997:
        return None
    return (-1, max(top, cost * 1.005), None) if b[4] < b[1] and b[4] < c.bars[-2][3] and b[4] < cost else None
