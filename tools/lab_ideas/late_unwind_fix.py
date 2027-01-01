"""12:00 還比開盤高 3% 以上、沒鎖漲停，放空到 13:20。只做一檔占股價 0.15% 以下。"""
META = {"name": "（只留昨漲 ≥3%）中午還大漲的，等當沖多單出場放空", "why": "修正版：舊資料裡昨漲不到 3% 的是因為後來大漲才被抓進來，放空被低估，所以只留昨漲 3% 以上。原本的理由：這群高週轉股當沖比例高，早上做多賺到的人收盤前一定要賣掉；漲越多、要了結的越多，12 點以後應該有固定的賣壓。時間和現行（早盤）錯開。只做一檔占比小的，因為後段行情小、成本要低", "from": "當沖平倉壓力、和現行互補（11 點以後）"}


def entry(c):
    if c.chg < .03:
        return None
    if c.i != 35:
        return None
    px = c.bars[-1][4]
    t = .1 if px < 100 else .5 if px < 500 else 1 if px < 1000 else 5
    top = max(q[2] for q in c.bars)
    return (-1, top + t, None) if t / px <= .0015 and px >= c.bars[0][1] * 1.03 and px < c.pc * 1.09 else None
