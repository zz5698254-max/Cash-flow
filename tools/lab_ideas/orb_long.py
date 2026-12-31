"""前 30 分鐘高點帶量突破做多。"""
META = {"name": "前 30 分高點帶量突破做多", "why": "現行策略只做空，多方強勢日沒有單；昨天強、今天開盤沒大跌、量又放大時突破，追價買盤可能推一段", "from": "常見的開盤區間突破"}


def entry(c):
    if c.chg < .03 or not 6 <= c.i <= 18:
        return None
    b = c.bars[-1]
    first = [q for q in c.bars if q[0] < 6]
    if len(first) < 5:
        return None
    hi, lo = max(q[2] for q in first), min(q[3] for q in first)
    if b[4] > hi and b[4] > b[1] and b[5] >= 1.5 * sum(q[5] for q in c.bars[-4:-1]) / 3 and first[0][1] >= c.pc * .99:
        return 1, (hi + lo) / 2, None
    return None
