"""反彈到昨天均價收不過、黑 K，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "反彈到昨天均價收不過、黑 K，放空", "why": "昨天買的人平均成本", "from": "昨均價反壓"}


def entry(c):
    if not 1 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if (lambda v: b[0][1] < v and b[-1][2] >= v * .998 and p < v and p < b[-1][1])(I.vwap(c.y)) else None
