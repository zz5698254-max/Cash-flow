"""大盤跳空開高，個股 09:30 後跌破開盤價又在均價下、還在平盤上，放空。"""
META = {"name": "大盤開高、個股逆勢弱放空", "why": "strong_in_weak 的反面：大盤開高、買盤最多的時候它還跌破自己的開盤價和均價，代表有人趁好出貨；大盤只要回一點就沒人接。用破今天最低收盤當觸發，停損放最近 30 分高點", "from": "相對強弱、strong_in_weak 的反向"}


def entry(c):
    if c.m0 is None or c.m0 < .004 or c.chg < .03 or not 6 <= c.i <= 24:
        return None
    b, old = c.bars[-1], c.bars[:-1]
    v = sum(q[5] for q in c.bars)
    vw = sum((q[2] + q[3] + q[4]) / 3 * q[5] for q in c.bars) / v if v else 0
    if b[4] >= c.bars[0][1] or b[4] >= vw or b[4] >= min(q[3] for q in old):
        return None
    return -1, max(q[2] for q in c.bars[-6:]), None
