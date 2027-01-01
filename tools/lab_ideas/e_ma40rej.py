"""從下面反彈到 40 均碰到收不過，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "從下面反彈到 40 均碰到收不過，放空", "why": "均線反壓", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    x = I.closes(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if b[-1][2] >= I.mean(x[-40:]) > p and max(x[-4:-1]) < I.mean(x[-41:-1]) else None
