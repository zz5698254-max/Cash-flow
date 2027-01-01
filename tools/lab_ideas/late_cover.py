"""12:00 比開盤低 4% 以上、沒鎖跌停，做多到 13:20。只做一檔占股價 0.15% 以下。"""
META = {"name": "中午還大跌的，等當沖空單回補做多", "why": "早上放空賺到的當沖客收盤前一定要買回；跌越多、要回補的越多，12 點以後應該有固定的買盤。之前四種做多都是早盤追強或接急殺，這個是等固定時間的回補，理由不同。做多在平盤以下也能做，和現行不重疊", "from": "當沖平倉壓力、和現行互補（11 點以後、做多）"}


def entry(c):
    if c.i != 35:
        return None
    px = c.bars[-1][4]
    t = .1 if px < 100 else .5 if px < 500 else 1 if px < 1000 else 5
    low = min(q[3] for q in c.bars)
    return (1, low - t, None) if t / px <= .0015 and px <= c.bars[0][1] * .96 and px > c.pc * .91 else None
