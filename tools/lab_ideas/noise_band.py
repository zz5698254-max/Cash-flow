"""離開盤價超出平常波動範圍就順勢做，掉回均價線出場（多空都做）。"""
META = {"name": "超出平常波動範圍順勢做，破均價出", "why": "Zarattini 等人的 SPY 論文：價格離開盤的距離超出前 14 天同時段的平均，代表買賣失衡，會延續到收盤；半小時才看一次可避開雜訊。這裡拿不到前 14 天的分 K，改用前 14 天 |收盤÷開盤−1| 的平均乘上時間開根號當範圍。出場照論文看均價線", "from": "論文 Beat the Market（Zarattini、Aziz、Barbon）"}


def vwap(bars):
    v = sum(q[5] for q in bars)
    return sum((q[2] + q[3] + q[4]) / 3 * q[5] for q in bars) / v if v else bars[-1][4]


def entry(c):
    if c.i < 5 or c.i % 6 != 5:
        return None
    o, cl = c.bars[0][1], c.bars[-1][4]
    w = sum(abs(x[3] / x[0] - 1) for x in c.d[-14:]) / len(c.d[-14:]) * ((c.i + 1) / 54) ** .5
    up, dn, vw = max(o, c.pc) * (1 + w), min(o, c.pc) * (1 - w), vwap(c.bars)
    if cl > up and cl > vw:
        return 1, max(up, vw) * .995, None
    if cl < o * (1 - w) and cl < vw and cl >= c.pc:
        return -1, min(o, vw) * 1.005 if min(o, vw) * 1.005 > cl else o, None
    return None


def manage(c, p):
    return c.i % 6 == 5 and p["side"] * (c.bars[-1][4] - vwap(c.bars)) < 0
