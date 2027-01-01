"""開高 ≥3%、回補一半缺口，放空。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "開高 ≥3%、回補一半缺口，放空", "why": "缺口守不住一半，通常會繼續補", "from": "開盤跳空回補"}


def entry(c):
    if not 1 <= c.i <= 30 or len(c.bars) < 3 or not I.safe(c) or I.adr(c) < .05:
        return None
    p, b = I.px(c), c.bars
    return I.short(c, I.px(c) * (1 + I.adr(c) / 2)) if b[0][1] >= c.pc * 1.03 and p <= (b[0][1] + c.pc) / 2 else None
