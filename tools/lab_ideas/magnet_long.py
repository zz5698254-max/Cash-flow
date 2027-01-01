"""10 點以後漲到 6.5～8.5%、創今天新高又在均價上，做多等漲停。"""
META = {"name": "接近漲停的磁吸做多", "why": "漲停板的磁吸效應：價格接近漲停時，怕買不到的人提早追、空單提早補，會加速往漲停靠。過了 10 點還能創高的不是開盤衝動。停損 2.5%、停利放漲停前約 0.5%，每筆空間比成本大很多", "from": "漲跌停磁吸效應（magnet effect）文獻"}


def entry(c):
    if not 12 <= c.i <= 40:
        return None
    b, old = c.bars[-1], c.bars[:-1]
    g = b[4] / c.pc - 1
    hi = max(q[2] for q in old)
    if not .065 <= g <= .085 or b[4] <= hi or hi >= c.pc * 1.09:
        return None
    v = sum(q[5] for q in c.bars)
    if not v or b[4] < sum((q[2] + q[3] + q[4]) / 3 * q[5] for q in c.bars) / v:
        return None
    return 1, b[4] * .975, c.pc * 1.095
