"""ADX ≥40 而且 −DI 明顯大於 +DI，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "ADX ≥40 而且 −DI 明顯大於 +DI，放空", "why": "下跌趨勢成形才跟", "from": "技術指標"}


def entry(c):
    if not 3 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if (lambda z: z[0] >= 40 and z[1] < -10)(I.adx(c)) else None
