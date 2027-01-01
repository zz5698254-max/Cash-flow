"""跌破今天高點 − 3 倍 ATR，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "跌破今天高點 − 3 倍 ATR，放空", "why": "移動停利線被打到，多單出場", "from": "SuperTrend 類"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if p < I.high(c) - 3 * I.mean(q[2] - q[3] for q in I.tail(c, 14)) and b[-2][4] >= I.high(c) - 3 * I.mean(q[2] - q[3] for q in I.tail(c, 15)[:-1]) else None
