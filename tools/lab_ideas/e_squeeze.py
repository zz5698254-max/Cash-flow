"""布林帶寬縮到 2% 以下後往下破，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "布林帶寬縮到 2% 以下後往下破，放空", "why": "盤整後選方向，這群股票偏下", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    x = I.closes(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if I.boll(x[:-1])[1] <= .02 and p < min(x[-21:-1]) else None
