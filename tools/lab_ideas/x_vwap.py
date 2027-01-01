"""振幅 ≥6% 開盤空，11 點以後收上均價就出。"""
import lab_ind as I

I.need("d3a65e4e")
META = {"name": "振幅 ≥6% 開盤空，11 點以後收上均價就出", "why": "轉強就不抱", "from": "出場方式"}


def entry(c):
    if c.i != 0 or not I.safe(c) or I.adr(c) < .06:
        return None
    return I.short(c, 9e9)


def manage(c, p):
    return c.i >= 23 and c.bars[-1][4] > I.vwap(c.bars)
