"""10:00 放空：今天到過 +6%，現在退到 +4% 以下。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "10:00 放空：今天到過 +6%，現在退到 +4% 以下", "why": "衝漲停失敗，追高的人套在上面", "from": "避開鎖漲停：只做已經失敗的"}


def entry(c):
    if c.i != 11 or not I.safe(c):
        return None
    p, b, A = I.px(c), c.bars, I.adr(c)
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if I.high(c) >= c.pc * 1.06 and p < c.pc * 1.04 else None
