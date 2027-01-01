"""昨天跌 5% 以上、今天開低，09:30～11:00 站回開盤後前 30 分高點做多，停損今天低點。"""
META = {"name": "昨天大跌又開低，站回前 30 分高做多", "why": "之前四種做多都是昨天大漲的股票，那群開盤後本來就往下掉。昨天大跌、今天又開低的是另一群：停損和融資賣壓集中在早盤，賣完之後站回早盤高點代表賣壓結束。只有 2024-12 以後的資料", "from": "短線反轉、換一群股票"}


def entry(c):
    if c.chg > -.05 or not 6 <= c.i <= 23 or c.bars[0][1] >= c.pc:
        return None
    f = [q[2] for q in c.bars if q[0] < 6]
    return (1, min(q[3] for q in c.bars), None) if f and c.bars[-1][4] > max(f) else None
