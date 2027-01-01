"""開盤後急殺超過一個日振幅、爆量後第一次站回前一根高點做多，賺到跌幅一半就出。"""
META = {"name": "急殺爆量後站回做多", "why": "高週轉股當沖多單多，急殺時會被迫同時停損、跌過頭；賣完之後第一根站回前一根高點，常有反彈。不賭反轉，只拿回跌幅的一半就出。現行只做空，這是它沒有單的情況", "from": "短線過度反應反彈、做多互補"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 4:
        return None
    amp = sum((x[1] - x[2]) / x[3] for x in c.d[-10:]) / len(c.d[-10:])
    hi, lo = max(q[2] for q in c.bars), min(q[3] for q in c.bars)
    low = next(q for q in c.bars if q[3] == lo)
    top = max(q[2] for q in c.bars if q[0] <= low[0])
    if top / lo - 1 < amp or c.i - low[0] > 3 or low[5] < 1.5 * sum(q[5] for q in c.bars) / len(c.bars):
        return None
    near = [q for q in c.bars if low[0] - 6 <= q[0] <= low[0]]
    if max(q[2] for q in near) / lo - 1 < .7 * amp:
        return None
    b = c.bars[-1]
    tp = (top + lo) / 2
    return (1, lo, tp) if b[4] > c.bars[-2][2] and b[4] < tp * .99 else None
